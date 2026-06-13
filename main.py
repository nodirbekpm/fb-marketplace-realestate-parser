"""
main.py -- loyihaning kirish nuqtasi.

Ishlatish:
  python main.py            -> Telegram bot rejimi (BOT_TOKEN kerak)
  python main.py --once     -> bir marta yig'ib, natijani konsolga chiqaradi (bot kerak emas)
  python main.py --once --mock -> bir marta MOCK ma'lumot bilan (internet/proksi kerak emas)
"""
import sys
import asyncio
import logging

# Windows konsolida unicode (aksentli shahar nomlari, emoji) yiqilmasligi uchun
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("main")


async def run_once_cli():
    """Bir martalik yig'ish (CLI test uchun)."""
    from engine import ParserEngine
    eng = ParserEngine()
    stats = await eng.run_once()
    print("\n========== YIG'ISH NATIJASI ==========")
    print(f"Rejim:            {config.MODE}")
    print(f"Topildi:          {stats['found']}")
    print(f"Bazaga qo'shildi: {stats['inserted']}")
    print(f"Takror (dedup):   {stats['duplicates']}")
    print(f"Stop-so'z filtr:  {stats['skipped_stopword']}")
    print(f"Xatolar:          {stats['errors']}")
    print(f"Bazadagi jami:    {eng.db.count()}")

    # Namuna: oxirgi 5 yozuv
    rows = eng.db.latest(5)
    if rows:
        print("\n--- Oxirgi 5 yozuv ---")
        for r in rows:
            print(f"  ${r['price']:<8} {str(r['type']):10} "
                  f"{r['beds']}bd/{r['baths']}ba  {r['city']}, {r['state']}  "
                  f"{r['square_feet']}sqft")
    eng.db.close()


def main():
    args = sys.argv[1:]
    if "--mock" in args:
        config.MODE = "mock"

    if "--once" in args:
        asyncio.run(run_once_cli())
        return

    # Bot rejimi
    if not config.BOT_TOKEN:
        print("⚠️  BOT_TOKEN o'rnatilmagan (.env). Bot ishga tushmaydi.")
        print("    Test uchun:  python main.py --once        (real Facebook)")
        print("                 python main.py --once --mock  (sun'iy ma'lumot)")
        return

    from bot import TelegramBot
    from engine import ParserEngine
    eng = ParserEngine()
    bot = TelegramBot(eng)
    bot.run()


if __name__ == "__main__":
    main()
