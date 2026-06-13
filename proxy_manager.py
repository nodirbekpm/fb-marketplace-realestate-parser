"""
proxy_manager.py -- proksilarni fayldan o'qiydi va HAR SO'ROVGA navbat bilan
(round-robin) rotatsiya qiladi. Thread/async-xavfsiz (lock bilan).

Proksi bo'lmasa yoki USE_PROXY=false bo'lsa -> None qaytaradi (lokal IP).
"""
import asyncio
import logging

import config

log = logging.getLogger("proxy")


class ProxyManager:
    def __init__(self):
        self._proxies: list[str] = []
        self._idx = 0
        self._lock = asyncio.Lock()
        self.enabled = config.USE_PROXY
        self.reload()

    def reload(self):
        """Proksilarni fayldan qayta o'qiydi."""
        if self.enabled:
            self._proxies = config.get_proxies()
            if not self._proxies:
                log.warning("USE_PROXY=true, lekin proksi topilmadi (%s bo'sh). "
                            "Lokal IP ishlatiladi.", config.PROXY_FILE)
                self.enabled = False
            else:
                log.info("%d ta proksi yuklandi.", len(self._proxies))
        else:
            self._proxies = []
            log.info("Proksisiz rejim (lokal IP).")

    async def next_proxy(self) -> str | None:
        """Navbatdagi proksini qaytaradi (round-robin). Proksi yo'q bo'lsa None."""
        if not self.enabled or not self._proxies:
            return None
        async with self._lock:
            proxy = self._proxies[self._idx % len(self._proxies)]
            self._idx += 1
        return proxy

    @property
    def count(self) -> int:
        return len(self._proxies)
