"""
bot.py -- Telegram бот управления (русский интерфейс + кнопки) + APScheduler.

Кнопки/команды:
  ▶️ Запустить сбор  -> один прогон сейчас
  📊 Статус          -> состояние и статистика
  ⏹ Остановить       -> стоп (выключает расписание)
  📄 Excel           -> выгрузка последних 1000 объектов
  /start             -> меню; включает авто-сбор по расписанию
"""
import asyncio
import logging

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import config
import exporter
from engine import ParserEngine

log = logging.getLogger("bot")

JOB_ID = "scheduled_scrape"


def main_keyboard() -> InlineKeyboardMarkup:
    """Главное меню с кнопками."""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Запустить сбор", callback_data="run")],
        [InlineKeyboardButton("📊 Статус", callback_data="status"),
         InlineKeyboardButton("⏹ Остановить", callback_data="stop")],
        [InlineKeyboardButton("📄 Excel выгрузка", callback_data="excel")],
    ])


class TelegramBot:
    def __init__(self, engine: ParserEngine):
        self.engine = engine
        self.scheduler = AsyncIOScheduler()
        self._current_task: asyncio.Task | None = None

    # ---- Доступ: если TELEGRAM_CHAT_ID задан — отвечаем только ему ----
    def _allowed(self, chat_id) -> bool:
        if not config.TELEGRAM_CHAT_ID:
            return True
        return str(chat_id) == config.TELEGRAM_CHAT_ID

    # ---- Фоновый прогон сбора + уведомление по завершении ----
    async def _run_engine_bg(self, chat_id=None, app=None):
        if self.engine.is_running:
            return
        stats = await self.engine.run_once()
        if chat_id and app:
            msg = (
                "✅ Сбор завершён\n\n"
                f"Найдено: {stats['found']}\n"
                f"Добавлено в базу: {stats['inserted']}\n"
                f"Дубликаты: {stats['duplicates']}\n"
                f"Отсеяно стоп-словами: {stats['skipped_stopword']}\n"
                f"Ошибки: {stats['errors']}"
            )
            try:
                await app.bot.send_message(chat_id=chat_id, text=msg, reply_markup=main_keyboard())
            except Exception as e:
                log.warning("Не удалось отправить уведомление: %s", e)

    # ---- Общая логика действий (используется и кнопками, и командами) ----
    def _ensure_schedule(self, chat_id, app) -> str:
        interval = config.SCHEDULE_INTERVAL_MINUTES
        if interval > 0 and not self.scheduler.get_job(JOB_ID):
            self.scheduler.add_job(
                self._run_engine_bg, "interval", minutes=interval,
                id=JOB_ID, kwargs={"chat_id": chat_id, "app": app},
                replace_existing=True,
            )
            return f"Авто-сбор включён: каждые {interval} мин."
        if interval <= 0:
            return "Авто-сбор по расписанию выключен (в настройках интервал = 0)."
        return "Авто-сбор уже включён."

    def _do_run(self, chat_id, app) -> str:
        if self.engine.is_running:
            return "ℹ️ Сбор уже идёт, дождитесь завершения."
        self._current_task = asyncio.create_task(
            self._run_engine_bg(chat_id=chat_id, app=app)
        )
        return "▶️ Сбор запущен. По завершении пришлю результат (обычно меньше минуты)."

    def _do_stop(self) -> str:
        if self.scheduler.get_job(JOB_ID):
            self.scheduler.remove_job(JOB_ID)
        self.engine.request_stop()
        return "⏹ Остановка запрошена. Расписание выключено, текущий прогон завершит начатое."

    def _do_status(self) -> str:
        s = self.engine.status()
        lr = s["last_run"]
        sched = "включено" if self.scheduler.get_job(JOB_ID) else "выключено"
        return (
            "📊 Статус\n\n"
            f"Сейчас работает: {'да 🟢' if s['is_running'] else 'нет ⚪'}\n"
            f"Режим: {s['mode']}\n"
            f"Прокси: {s['proxies']}\n"
            f"Авто-сбор: {sched}\n"
            f"Всего в базе: {s['db_total']}\n"
            f"Последняя запись: {s['last_added'] or '—'}\n\n"
            "Последний прогон:\n"
            f"  найдено {lr['found']}, добавлено {lr['inserted']}, "
            f"дубликаты {lr['duplicates']}, стоп-слова {lr['skipped_stopword']}\n"
            f"  завершён: {lr['finished_at'] or '—'}"
        )

    # ---- Команды ----
    async def cmd_start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        if not self._allowed(chat_id):
            return
        sched_txt = self._ensure_schedule(chat_id, ctx.application)
        await update.message.reply_text(
            "🏠 Парсер недвижимости Facebook Marketplace\n\n"
            f"{sched_txt}\n\n"
            "Управление — кнопками ниже.",
            reply_markup=main_keyboard(),
        )

    async def cmd_help(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._allowed(update.effective_chat.id):
            return
        await update.message.reply_text(
            "Доступные действия:\n"
            "▶️ Запустить сбор — собрать объявления сейчас\n"
            "📊 Статус — состояние и статистика\n"
            "⏹ Остановить — стоп и выключить расписание\n"
            "📄 Excel — выгрузка последних 1000 объектов\n\n"
            "Команды: /start /status /run /stop /excel",
            reply_markup=main_keyboard(),
        )

    async def cmd_status(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._allowed(update.effective_chat.id):
            return
        await update.message.reply_text(self._do_status(), reply_markup=main_keyboard())

    async def cmd_run(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        if not self._allowed(chat_id):
            return
        await update.message.reply_text(self._do_run(chat_id, ctx.application))

    async def cmd_stop(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._allowed(update.effective_chat.id):
            return
        await update.message.reply_text(self._do_stop(), reply_markup=main_keyboard())

    async def cmd_excel(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._allowed(update.effective_chat.id):
            return
        await self._send_excel(update.effective_chat.id, ctx.application)

    # ---- Обработка нажатий на кнопки ----
    async def on_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        chat_id = query.message.chat.id
        if not self._allowed(chat_id):
            await query.answer("Нет доступа")
            return
        await query.answer()  # убрать "часики" на кнопке

        data = query.data
        if data == "run":
            await query.message.reply_text(self._do_run(chat_id, ctx.application))
        elif data == "status":
            await query.message.reply_text(self._do_status(), reply_markup=main_keyboard())
        elif data == "stop":
            await query.message.reply_text(self._do_stop(), reply_markup=main_keyboard())
        elif data == "excel":
            await self._send_excel(chat_id, ctx.application)

    async def _send_excel(self, chat_id, app):
        records = self.engine.db.latest(1000)
        if not records:
            await app.bot.send_message(chat_id, "В базе пока нет данных. Сначала запустите сбор.",
                                       reply_markup=main_keyboard())
            return
        await app.bot.send_chat_action(chat_id, ChatAction.UPLOAD_DOCUMENT)
        path = await asyncio.to_thread(exporter.export_excel, records)
        fname = path.replace("\\", "/").split("/")[-1]
        with open(path, "rb") as f:
            await app.bot.send_document(
                chat_id, document=f, filename=fname,
                caption=f"📄 Последние {len(records)} объектов",
            )

    # ---- Запуск ----
    async def _post_init(self, app: Application):
        self.scheduler.start()
        log.info("Scheduler запущен.")
        # Кнопка меню команд в Telegram
        try:
            from telegram import BotCommand
            await app.bot.set_my_commands([
                BotCommand("start", "Меню / запуск"),
                BotCommand("status", "Статус"),
                BotCommand("run", "Собрать сейчас"),
                BotCommand("stop", "Остановить"),
                BotCommand("excel", "Excel выгрузка"),
            ])
        except Exception as e:
            log.warning("set_my_commands: %s", e)

    def build_application(self) -> Application:
        app = Application.builder().token(config.BOT_TOKEN).post_init(self._post_init).build()
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_help))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("run", self.cmd_run))
        app.add_handler(CommandHandler("stop", self.cmd_stop))
        app.add_handler(CommandHandler("excel", self.cmd_excel))
        app.add_handler(CallbackQueryHandler(self.on_callback))
        return app

    def run(self):
        app = self.build_application()
        log.info("Бот запущен (polling)...")
        app.run_polling(allowed_updates=Update.ALL_TYPES)
