"""
config.py -- barcha sozlamalarni .env dan o'qiydi va bitta joyda saqlaydi.
Maxfiy ma'lumotlar (token, proksi) shu yerda muhitdan olinadi, kodga yozilmaydi.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# .env faylini yuklash (loyiha papkasidan)
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get_bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).strip().lower() in ("1", "true", "yes", "ha")


def _get_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, default))
    except (ValueError, TypeError):
        return default


def _get_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, default))
    except (ValueError, TypeError):
        return default


# --- Telegram ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# --- Proksi ---
USE_PROXY = _get_bool("USE_PROXY", False)
PROXY_FILE = os.getenv("PROXY_FILE", "proxies.txt").strip()

# --- Parser ---
CONCURRENCY = _get_int("CONCURRENCY", 4)
REQUEST_DELAY = _get_float("REQUEST_DELAY", 1.5)
REQUEST_TIMEOUT = _get_int("REQUEST_TIMEOUT", 30)
FETCH_DETAILS = _get_bool("FETCH_DETAILS", True)

# --- Scheduler ---
SCHEDULE_INTERVAL_MINUTES = _get_int("SCHEDULE_INTERVAL_MINUTES", 60)

# --- Fayllar ---
DB_PATH = BASE_DIR / os.getenv("DB_PATH", "data/listings.db")
START_URLS_FILE = BASE_DIR / os.getenv("START_URLS_FILE", "start_urls.txt")
STOP_WORDS_FILE = BASE_DIR / os.getenv("STOP_WORDS_FILE", "stop_words.txt")
EXPORT_DIR = BASE_DIR / os.getenv("EXPORT_DIR", "data/exports")

# --- Rejim ---
MODE = os.getenv("MODE", "real").strip().lower()  # "real" yoki "mock"

# Papkalar mavjudligini ta'minlash
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_lines(path: Path) -> list[str]:
    """Fayldan qatorlarni o'qiydi, izoh (#) va bo'sh qatorlarni tashlab yuboradi."""
    if not Path(path).exists():
        return []
    result = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            result.append(line)
    return result


def get_start_urls() -> list[str]:
    return load_lines(START_URLS_FILE)


def get_stop_words() -> list[str]:
    # Stop-so'zlar kichik harfga keltiriladi (case-insensitive solishtirish uchun)
    return [w.lower() for w in load_lines(STOP_WORDS_FILE)]


def get_proxies() -> list[str]:
    return load_lines(BASE_DIR / PROXY_FILE)
