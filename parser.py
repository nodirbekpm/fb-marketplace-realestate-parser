"""
parser.py -- Facebook Marketplace'dan ma'lumot yig'ish yadrosi.

MUHIM TOPILMA (jonli test bilan tasdiqlangan):
  - Loginsiz, to'liq brauzer sarlavhalari bilan sahifa HTTP 200 qaytaradi.
  - E'lon ma'lumotlari sahifa HTML ichidagi JSON (Relay prefetch) ichida bor.
  - JavaScript render (Playwright) KERAK EMAS -- httpx yetadi.

Ro'yxat sahifasidan (har item'ga kirmasdan) olinadi:
  Price, Type, Beds, Baths, City, State, URL (item id orqali).
Item (detal) sahifasidan olinadi:
  Square Feet, Description.
"""
import re
import json
import logging

log = logging.getLogger("parser")

# Haqiqiy brauzerga o'xshash sarlavhalar. Bularsiz Facebook 400 (yumshoq blok) qaytaradi.
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Ch-Ua": '"Chromium";v="126", "Not(A:Brand";v="24"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

# Ro'yxatdagi har bir e'lon JSON obyekti shu marker bilan boshlanadi
LISTING_ANCHOR = '{"__typename":"GroupCommerceProductItem"'


def _extract_balanced_json(text: str, start: int) -> str | None:
    """
    `text` ichida `start` indeksidagi '{' dan boshlab muvozanatli (balanced)
    JSON obyektini ajratib oladi. Qo'shtirnoq ichidagi qavslarni va
    escape (\\) belgilarni hisobga oladi.
    """
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _find_listing_objects(html: str) -> list[dict]:
    """HTML ichidagi barcha e'lon (GroupCommerceProductItem) JSON obyektlarini topadi."""
    objects = []
    seen_ids = set()
    pos = 0
    while True:
        idx = html.find(LISTING_ANCHOR, pos)
        if idx == -1:
            break
        raw = _extract_balanced_json(html, idx)
        pos = idx + len(LISTING_ANCHOR)
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        # Faqat haqiqiy e'lon (listing_price bor) va takrorlanmagan id
        lid = obj.get("id")
        if lid and lid not in seen_ids and "listing_price" in obj:
            seen_ids.add(lid)
            objects.append(obj)
    return objects


def _num(s: str):
    """'3' -> 3, '3.5' -> 3.5 (butun bo'lsa int, kasrli bo'lsa float)."""
    f = float(s)
    return int(f) if f.is_integer() else f


def _parse_beds_baths(*sources: str):
    """Matnlardan bedrooms va bathrooms sonini ajratadi.
    Kasrli vannani ham qo'llab-quvvatlaydi: "4 beds . 3.5 baths" -> (4, 3.5)."""
    beds = baths = None
    for s in sources:
        if not s:
            continue
        low = s.lower()
        if beds is None:
            m = re.search(r"(\d+(?:\.\d+)?)\s*beds?\b", low)
            if m:
                beds = _num(m.group(1))
        if baths is None:
            m = re.search(r"(\d+(?:\.\d+)?)\s*baths?\b", low)
            if m:
                baths = _num(m.group(1))
    return beds, baths


def _parse_type(title: str) -> str | None:
    """E'lon turini aniqlaydi. Masalan "3 Beds 3 Baths - House" -> "House"."""
    if not title:
        return None
    # Odatda " - " dan keyin tur keladi: "3 Beds 3 Baths - House"
    if " - " in title:
        candidate = title.split(" - ")[-1].strip()
        if candidate:
            return candidate
    # Tanish turlardan birini qidiramiz
    known = ["House", "Apartment", "Condo", "Townhouse", "Land", "Multi-family",
             "Mobile", "Duplex", "Villa", "Studio"]
    for k in known:
        if k.lower() in title.lower():
            return k
    return None


def parse_listing_card(obj: dict) -> dict:
    """Bitta e'lon JSON obyektidan kerakli maydonlarni chiqaradi (ro'yxat sahifasi)."""
    lid = obj.get("id")

    # Narx (faqat raqam)
    price = None
    lp = obj.get("listing_price") or {}
    amount = lp.get("amount")
    if amount is not None:
        try:
            price = int(float(amount))
        except (ValueError, TypeError):
            price = None

    # Sarlavhalar
    title = obj.get("marketplace_listing_title") or ""
    custom_title = obj.get("custom_title") or ""

    beds, baths = _parse_beds_baths(custom_title, title)
    ptype = _parse_type(title)

    # Joylashuv
    city = state = None
    loc = (obj.get("location") or {}).get("reverse_geocode") or {}
    city = loc.get("city")
    state = loc.get("state")

    url = f"https://www.facebook.com/marketplace/item/{lid}/" if lid else None

    return {
        "item_id": lid,
        "price": price,
        "type": ptype,
        "beds": beds,
        "baths": baths,
        "city": city,
        "state": state,
        "square_feet": None,   # detal sahifadan to'ldiriladi
        "description": "",      # detal sahifadan to'ldiriladi
        "url": url,
        "title": title,
    }


def parse_listing_page(html: str) -> list[dict]:
    """Ro'yxat sahifasi HTML'idan barcha e'lonlarni ajratadi."""
    objs = _find_listing_objects(html)
    cards = [parse_listing_card(o) for o in objs if o.get("id")]
    log.info("Ro'yxat sahifasidan %d ta e'lon topildi", len(cards))
    return cards


# --- Item (detal) sahifasi: Square Feet va Description ---

_DESC_RE = re.compile(r'"redacted_description"\s*:\s*\{\s*"text"\s*:\s*"(.*?)"\s*\}', re.S)
_SQFT_RE = re.compile(
    r'"display_label"\s*:\s*"([\d,]+)\s*(?:sq\s*\.?\s*ft|sqft|square\s*feet)"',
    re.I,
)


def _json_unescape(s: str) -> str:
    """JSON string ichidagi \\n, \\u00b7 kabi escape'larni odam o'qiydigan matnga aylantiradi."""
    try:
        return json.loads(f'"{s}"')
    except json.JSONDecodeError:
        return s.encode("utf-8").decode("unicode_escape", errors="ignore")


def parse_item_detail(html: str) -> tuple[int | None, str]:
    """Item sahifasidan (square_feet, description) ni qaytaradi."""
    description = ""
    m = _DESC_RE.search(html)
    if m:
        description = _json_unescape(m.group(1)).strip()

    square_feet = None
    m = _SQFT_RE.search(html)
    if m:
        try:
            square_feet = int(m.group(1).replace(",", ""))
        except ValueError:
            square_feet = None

    return square_feet, description


# --- MOCK rejim: internet/proksi shart emas, pipeline'ni isbotlash uchun ---

def mock_listing_page() -> list[dict]:
    """Sun'iy test ma'lumoti -- real FB bloklaganda yoki offline testda ishlatiladi.
    Ataylab 2 ta to'liq bir xil (Type/Beds/Baths/City/State/SqFt) e'lon bor -> dedup sinovi.
    Bittasi stop-so'z ('scam') bilan -> stop-word filtri sinovi."""
    base = [
        {"item_id": "1000001", "price": 250000, "type": "House", "beds": 3, "baths": 2,
         "city": "Cincinnati", "state": "OH", "square_feet": 1500,
         "description": "Beautiful family home with garden.",
         "url": "https://www.facebook.com/marketplace/item/1000001/", "title": "3 Beds 2 Baths - House"},
        {"item_id": "1000002", "price": 180000, "type": "Condo", "beds": 2, "baths": 1,
         "city": "Columbus", "state": "OH", "square_feet": 900,
         "description": "Cozy downtown condo, walk to everything.",
         "url": "https://www.facebook.com/marketplace/item/1000002/", "title": "2 Beds 1 Bath - Condo"},
        # Quyidagi 1000003 -- 1000001 bilan Type/Beds/Baths/City/State/SqFt bo'yicha BIR XIL -> dedup tashlaydi
        {"item_id": "1000003", "price": 255000, "type": "House", "beds": 3, "baths": 2,
         "city": "Cincinnati", "state": "OH", "square_feet": 1500,
         "description": "Another nice house, same specs.",
         "url": "https://www.facebook.com/marketplace/item/1000003/", "title": "3 Beds 2 Baths - House"},
        # Stop-so'z 'scam' bor -> o'tkazib yuboriladi
        {"item_id": "1000004", "price": 99000, "type": "House", "beds": 4, "baths": 3,
         "city": "Cleveland", "state": "OH", "square_feet": 2000,
         "description": "This is a scam, do not buy.",
         "url": "https://www.facebook.com/marketplace/item/1000004/", "title": "4 Beds 3 Baths - House"},
        {"item_id": "1000005", "price": 320000, "type": "Townhouse", "beds": 3, "baths": 3,
         "city": "Dayton", "state": "OH", "square_feet": 1800,
         "description": "Spacious townhouse near the park.",
         "url": "https://www.facebook.com/marketplace/item/1000005/", "title": "3 Beds 3 Baths - Townhouse"},
    ]
    return base
