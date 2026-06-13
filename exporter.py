"""
exporter.py -- ma'lumotni JSON va Excel formatiga eksport qiladi.
  - JSON: har yig'ishdan keyin avtomatik (export_json).
  - Excel: talab bo'yicha, oxirgi 1000 obyekt (export_excel) -- Telegram /excel buyrug'i.
"""
import json
import logging
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font

import config

log = logging.getLogger("export")

# Eksportda ko'rsatiladigan ustunlar tartibi
FIELDS = ["price", "type", "beds", "baths", "city", "state",
          "square_feet", "url", "description"]


def export_json(records: list[dict], path=None) -> str:
    """Yozuvlarni JSON faylga yozadi. Yo'lni qaytaradi."""
    if path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = config.EXPORT_DIR / f"listings_{ts}.json"
    data = [{k: r.get(k) for k in FIELDS} for r in records]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log.info("JSON eksport: %s (%d ta yozuv)", path, len(data))
    return str(path)


def export_excel(records: list[dict], path=None) -> str:
    """Oxirgi yozuvlarni Excel (.xlsx) faylga yozadi. Yo'lni qaytaradi."""
    if path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = config.EXPORT_DIR / f"listings_{ts}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Listings"

    # Sarlavha qatori (qalin)
    headers = ["Price", "Type", "Beds", "Baths", "City", "State",
               "Square Feet", "URL", "Description"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for r in records:
        ws.append([r.get(k) for k in FIELDS])

    # Ustun kengligini biroz sozlash
    widths = [12, 14, 6, 6, 16, 8, 12, 50, 60]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    wb.save(path)
    log.info("Excel eksport: %s (%d ta yozuv)", path, len(records))
    return str(path)
