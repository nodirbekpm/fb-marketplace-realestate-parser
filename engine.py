"""
engine.py -- yig'ish jarayonining orkestratori.

Ish oqimi:
  start_urls -> ro'yxat sahifalari -> e'lonlar QUEUE'ga -> CONCURRENCY ta worker:
    (detal sahifa -> sqft+description) -> stop-so'z filtri -> dedup -> SQLite -> JSON eksport.

Har so'rovga proksi rotatsiya qilinadi (ProxyManager). Proksisiz ham ishlaydi.
"""
import asyncio
import logging
import random

import httpx

import config
import parser
from proxy_manager import ProxyManager
from database import Database
import exporter

log = logging.getLogger("engine")


def matches_stop_word(description: str, stop_words: list[str]) -> str | None:
    """Description'da stop-so'z bo'lsa, o'sha so'zni qaytaradi, aks holda None."""
    if not description:
        return None
    low = description.lower()
    for w in stop_words:
        if w in low:
            return w
    return None


class ParserEngine:
    def __init__(self, db: Database | None = None):
        self.db = db or Database()
        self.proxies = ProxyManager()
        self._stop = False
        self.is_running = False
        # Oxirgi yurish statistikasi (status uchun)
        self.last_run = {
            "found": 0, "inserted": 0, "duplicates": 0,
            "skipped_stopword": 0, "errors": 0, "finished_at": None,
        }

    # ---- HTTP: har so'rovga proksi rotatsiyasi ----
    async def _fetch(self, url: str) -> str | None:
        """Bitta sahifani yuklaydi. Proksi rotatsiya + qayta urinish (retry)."""
        for attempt in range(2):
            proxy = await self.proxies.next_proxy()  # None bo'lishi mumkin (lokal IP)
            try:
                async with httpx.AsyncClient(
                    headers=parser.DEFAULT_HEADERS,
                    follow_redirects=True,
                    timeout=config.REQUEST_TIMEOUT,
                    proxy=proxy,
                ) as client:
                    r = await client.get(url)
                if r.status_code == 200 and "something went wrong" not in r.text.lower():
                    return r.text
                log.warning("So'rov muvaffaqiyatsiz (status=%s) %s", r.status_code, url)
            except Exception as e:
                log.warning("So'rov xatosi (%s): %s", url, e)
            await asyncio.sleep(config.REQUEST_DELAY * (attempt + 1))
        return None

    # ---- Bitta e'lonni qayta ishlash (worker ichida) ----
    async def _process_card(self, card: dict, stop_words: list[str], stats: dict):
        # Detal sahifa: sqft + description (agar yoqilgan bo'lsa).
        # Mock rejimda ma'lumot allaqachon to'liq -> detal yuklanmaydi.
        if config.MODE != "mock" and config.FETCH_DETAILS and card.get("url"):
            await asyncio.sleep(config.REQUEST_DELAY + random.uniform(0, 0.5))
            html = await self._fetch(card["url"])
            if html:
                sqft, desc = parser.parse_item_detail(html)
                card["square_feet"] = sqft
                if desc:
                    card["description"] = desc

        # Stop-so'z filtri
        hit = matches_stop_word(card.get("description", ""), stop_words)
        if hit:
            stats["skipped_stopword"] += 1
            log.info("Stop-so'z ('%s') -> o'tkazib yuborildi: %s", hit, card.get("url"))
            return

        # Dedup + baza (bloklab qo'ymaslik uchun alohida threadda)
        is_new = await asyncio.to_thread(self.db.insert, card)
        if is_new:
            stats["inserted"] += 1
        else:
            stats["duplicates"] += 1

    async def _worker(self, queue: asyncio.Queue, stop_words: list[str], stats: dict):
        while True:
            card = await queue.get()
            try:
                if not self._stop:
                    await self._process_card(card, stop_words, stats)
            except Exception as e:
                stats["errors"] += 1
                log.exception("Worker xatosi: %s", e)
            finally:
                queue.task_done()

    # ---- Bitta to'liq yig'ish sikli ----
    async def run_once(self) -> dict:
        if self.is_running:
            log.info("Avvalgi yurish hali tugamagan, o'tkazib yuborildi.")
            return self.last_run

        self.is_running = True
        self._stop = False
        stats = {"found": 0, "inserted": 0, "duplicates": 0,
                 "skipped_stopword": 0, "errors": 0, "finished_at": None}
        try:
            stop_words = config.get_stop_words()

            # 1) E'lonlarni yig'ish (real yoki mock)
            cards: list[dict] = []
            if config.MODE == "mock":
                log.info("MOCK rejim: sun'iy test ma'lumoti ishlatilmoqda.")
                cards = parser.mock_listing_page()
            else:
                start_urls = config.get_start_urls()
                log.info("REAL rejim: %d ta start havola.", len(start_urls))
                for url in start_urls:
                    if self._stop:
                        break
                    html = await self._fetch(url)
                    if not html:
                        log.warning("Ro'yxat sahifasi yuklanmadi: %s", url)
                        continue
                    cards.extend(parser.parse_listing_page(html))
                    await asyncio.sleep(config.REQUEST_DELAY)

            stats["found"] = len(cards)
            log.info("Jami %d ta e'lon topildi. Qayta ishlanmoqda...", len(cards))

            # 2) Queue + workers
            queue: asyncio.Queue = asyncio.Queue()
            for c in cards:
                queue.put_nowait(c)

            workers = [
                asyncio.create_task(self._worker(queue, stop_words, stats))
                for _ in range(max(1, config.CONCURRENCY))
            ]
            await queue.join()
            for w in workers:
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

            # 3) Avtomatik JSON eksport (oxirgi 1000)
            if stats["inserted"] > 0:
                exporter.export_json(self.db.latest(1000))

            from datetime import datetime
            stats["finished_at"] = datetime.now().isoformat(timespec="seconds")
            self.last_run = stats
            log.info("Yurish tugadi: %s", stats)
        finally:
            self.is_running = False
        return stats

    def request_stop(self):
        """Joriy yurishni to'xtatishni so'raydi (workerlar yangi item olmaydi)."""
        self._stop = True

    def status(self) -> dict:
        st = self.db.stats()
        return {
            "is_running": self.is_running,
            "mode": config.MODE,
            "proxies": self.proxies.count if self.proxies.enabled else 0,
            "db_total": st["total"],
            "last_added": st["last_added"],
            "last_run": self.last_run,
        }
