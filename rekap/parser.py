"""Parser teks chat pesanan WhatsApp untuk UMKM.

Mendukung format berlabel seperti::

    Nama: Budi
    Order: 2x Kebab Jumbo 35000, 1x Es Teh 5000
    Alamat: Gresik
    Status: Lunas

maupun baris bebas, beberapa pesanan sekaligus (dipisah baris kosong atau label
nama baru), format ekspor chat WhatsApp (``[10.15, 1/1/2027] Budi: ...``), serta
berbagai penulisan harga (``35000``, ``35.000``, ``Rp35rb``, ``35k``, ``1,5jt``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STATUS_BELUM = "Belum Bayar"
STATUS_LUNAS = "Lunas"
STATUS_DIKIRIM = "Dikirim"
STATUSES = (STATUS_BELUM, STATUS_LUNAS, STATUS_DIKIRIM)

_LABELS = {
    "nama": "nama", "nama pemesan": "nama", "nama pelanggan": "nama", "pemesan": "nama",
    "customer": "nama", "atas nama": "nama", "an": "nama",
    "no hp": "telepon", "no. hp": "telepon", "nohp": "telepon", "hp": "telepon", "telepon": "telepon",
    "telp": "telepon", "no telp": "telepon", "no. telp": "telepon", "wa": "telepon", "no wa": "telepon",
    "no. wa": "telepon", "whatsapp": "telepon", "nomor": "telepon", "nomor hp": "telepon", "kontak": "telepon",
    "order": "item", "orderan": "item", "pesanan": "item", "pesan": "item", "menu": "item", "item": "item",
    "items": "item", "beli": "item",
    "alamat": "alamat", "alamat kirim": "alamat", "alamat pengiriman": "alamat", "kirim ke": "alamat",
    "address": "alamat", "lokasi": "alamat",
    "status": "status", "pembayaran": "status", "bayar": "status", "ket bayar": "status",
    "catatan": "catatan", "note": "catatan", "notes": "catatan", "keterangan": "catatan", "request": "catatan",
    "tanggal": "tanggal", "tgl": "tanggal", "date": "tanggal",
    "total": "total", "total harga": "total", "grand total": "total", "jumlah bayar": "total",
    "ongkir": "ongkir", "ongkos kirim": "ongkir", "biaya kirim": "ongkir",
}
_LABEL_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?P<label>" + "|".join(sorted((re.escape(k) for k in _LABELS), key=len, reverse=True))
    + r")\s*[:=\-]\s*(?P<value>.*)$",
    re.IGNORECASE,
)
_WA_EXPORT_RE = re.compile(
    r"^\s*\[?(?P<time>\d{1,2}[.:]\d{2}(?:[.:]\d{2})?)\s*,?\s*(?P<date>\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})\]?"
    r"\s*(?:-|\])?\s*(?:(?P<sender>[^:]{1,40}):\s?)?(?P<body>.*)$"
)
_PHONE_RE = re.compile(r"(?:\+?62|0)[\s\-.]?8(?:[\s\-.]*\d){7,12}")
_SEPARATOR_RE = re.compile(r"^\s*(?:[-=_*#]{3,}|pesanan\s*(?:baru|berikutnya)?\s*#?\d*)\s*$", re.IGNORECASE)

_PRICE = r"(?:rp\.?\s*)?(?P<price>\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(?P<mult>rb|ribu|k|jt|juta)?(?![\w])"
_QTY_UNIT = r"(?:pcs|pc|porsi|buah|bks|bungkus|box|pack|paket|cup|gelas|botol|x)?"

# 2x Kebab Jumbo 35000 | 2 x kebab @35.000 | 2pcs kebab 35rb
_ITEM_QTY_FIRST = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])?\s*(?P<qty>\d+)\s*" + _QTY_UNIT + r"\s+(?P<name>.+?)"
    r"(?:\s*(?:@|x|=|:)?\s*" + _PRICE + r")?\s*$",
    re.IGNORECASE,
)
# Kebab Jumbo x2 35000 | Kebab Jumbo (2) 35000 | Kebab Jumbo 2pcs 35000
_ITEM_NAME_FIRST = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])?\s*(?P<name>.+?)\s*(?:\(\s*(?P<qty1>\d+)\s*(?:pcs|x)?\s*\)|[x×]\s*(?P<qty2>\d+)"
    r"|(?P<qty3>\d+)\s*(?:pcs|pc|porsi|buah|bks|bungkus|box|pack|cup|gelas|botol))"
    r"(?:\s*(?:@|x|=|:)?\s*" + _PRICE + r")?\s*$",
    re.IGNORECASE,
)
# Kebab Jumbo 35000 (tanpa jumlah -> 1)
_ITEM_NO_QTY = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])?\s*(?P<name>[^\d@]+?)\s*(?:@|=|:)?\s*" + _PRICE + r"\s*$",
    re.IGNORECASE,
)


@dataclass
class Item:
    nama: str
    qty: int
    harga: int
    catatan: str = ""

    @property
    def subtotal(self) -> int:
        return self.qty * self.harga

    def to_dict(self) -> dict:
        return {"nama": self.nama, "qty": self.qty, "harga": self.harga,
                "subtotal": self.subtotal, "catatan": self.catatan}


@dataclass
class ParsedOrder:
    nama: str = ""
    telepon: str = ""
    alamat: str = ""
    status: str = STATUS_BELUM
    catatan: str = ""
    tanggal: str = ""  # YYYY-MM-DD jika ditemukan
    ongkir: int = 0
    items: list[Item] = field(default_factory=list)
    total_tertulis: int | None = None
    peringatan: list[str] = field(default_factory=list)
    teks_asli: str = ""

    @property
    def subtotal(self) -> int:
        return sum(i.subtotal for i in self.items)

    @property
    def total(self) -> int:
        return self.subtotal + self.ongkir

    def to_dict(self) -> dict:
        return {
            "nama": self.nama, "telepon": self.telepon, "alamat": self.alamat, "status": self.status,
            "catatan": self.catatan, "tanggal": self.tanggal, "ongkir": self.ongkir,
            "items": [i.to_dict() for i in self.items], "subtotal": self.subtotal, "total": self.total,
            "total_tertulis": self.total_tertulis, "peringatan": list(self.peringatan),
        }


def parse_price(text: str, multiplier: str | None = None) -> int:
    """Ubah teks harga Indonesia menjadi integer rupiah."""
    text = (text or "").strip().lower().replace("rp", "").strip()
    if not multiplier:
        suffix = re.search(r"(rb|ribu|k|jt|juta)\s*$", text)
        if suffix:
            multiplier = suffix.group(1)
            text = text[:suffix.start()].strip()
    mult = (multiplier or "").lower()
    factor = 1
    if mult in ("rb", "ribu", "k"):
        factor = 1000
    elif mult in ("jt", "juta"):
        factor = 1_000_000
    if factor != 1:
        number = float(text.replace(".", "").replace(",", ".")) if not re.fullmatch(r"\d{1,3}(\.\d{3})+", text) \
            else float(text.replace(".", ""))
        return int(round(number * factor))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", text):
        return int(re.sub(r"[.,]", "", text))
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else 0


def normalize_phone(text: str) -> str:
    digits = re.sub(r"\D", "", text or "")
    if digits.startswith("62"):
        digits = "0" + digits[2:]
    elif digits.startswith("8"):
        digits = "0" + digits
    return digits


def normalize_status(text: str) -> str | None:
    value = (text or "").strip().lower()
    if not value:
        return None
    if re.search(r"\b(dikirim|dikirimkan|terkirim|sudah kirim|sdh kirim|otw|dikirim ya|shipped|selesai|delivered)\b", value):
        return STATUS_DIKIRIM
    if re.search(r"\b(belum|blm|belum bayar|blm bayar|pending|cod|hutang|dp)\b", value):
        return STATUS_BELUM
    if re.search(r"\b(lunas|sudah bayar|sdh bayar|udah bayar|paid|sudah dibayar|dibayar|transfer|tf)\b", value):
        return STATUS_LUNAS
    return None


def _parse_date(text: str) -> str:
    match = re.search(r"(\d{1,4})[/.\-](\d{1,2})[/.\-](\d{2,4})", text or "")
    if not match:
        return ""
    a, b, c = match.groups()
    if len(a) == 4:  # ISO
        year, month, day = int(a), int(b), int(c)
    else:  # format Indonesia d/m/y
        day, month, year = int(a), int(b), int(c)
        if year < 100:
            year += 2000
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name or "").strip(" -:,.=@")
    return name


def parse_item(line: str) -> Item | None:
    """Coba baca satu baris/segmen sebagai item pesanan."""
    text = line.strip()
    if not text:
        return None
    for pattern, kind in ((_ITEM_NAME_FIRST, "name_first"), (_ITEM_QTY_FIRST, "qty_first"), (_ITEM_NO_QTY, "no_qty")):
        match = pattern.match(text)
        if not match:
            continue
        groups = match.groupdict()
        name = _clean_name(groups.get("name", ""))
        if not name or not re.search(r"[A-Za-z]", name):
            continue
        if kind == "name_first":
            qty = int(groups.get("qty1") or groups.get("qty2") or groups.get("qty3") or 1)
        elif kind == "qty_first":
            qty = int(groups["qty"])
        else:
            qty = 1
        price_text = groups.get("price")
        price = parse_price(price_text, groups.get("mult")) if price_text else 0
        # Angka kecil tanpa pemisah ribuan/awalan Rp biasanya bukan harga (mis. "Paket 2").
        if price_text and price < 100 and not groups.get("mult") and "rp" not in text.lower():
            continue
        if qty <= 0 or qty > 10000:
            continue
        return Item(nama=name, qty=qty, harga=price)
    return None


def _split_items(value: str) -> list[str]:
    # Pisahkan dengan koma/titik koma/"+"/"&"/"dan" hanya jika bagian berikutnya tampak item baru.
    parts = re.split(r"\s*(?:;|\+|&|\bdan\b)\s*|\s*,\s*(?=\d+\s*(?:x|pcs|pc|porsi)?\s*[A-Za-z])|\s*,\s*(?=[A-Za-z][^,]*(?:[x×]\s*\d|\d+\s*(?:pcs|pc|porsi)|\(\s*\d+))", value, flags=re.IGNORECASE)
    return [p for p in (part.strip() for part in parts) if p]


def _strip_export_prefix(line: str) -> tuple[str, str]:
    match = _WA_EXPORT_RE.match(line)
    if match and match.group("date"):
        return match.group("body"), _parse_date(match.group("date"))
    return line, ""


def split_orders(text: str) -> list[list[tuple[str, str]]]:
    """Pisahkan teks menjadi blok pesanan. Tiap baris: (isi, tanggal_dari_ekspor)."""
    blocks: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    current_has_items = False

    def flush():
        nonlocal current, current_has_items
        if current:
            blocks.append(current)
        current = []
        current_has_items = False

    for raw in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        body, date = _strip_export_prefix(raw)
        stripped = body.strip()
        if not stripped or _SEPARATOR_RE.match(stripped):
            # Baris kosong hanya memisahkan jika blok saat ini sudah berisi item.
            if current_has_items or _SEPARATOR_RE.match(stripped or "-"):
                flush()
            continue
        label_match = _LABEL_RE.match(stripped)
        label = _LABELS.get(label_match.group("label").lower()) if label_match else None
        if label == "nama" and current and (current_has_items or any(
                _LABELS.get(m.group("label").lower()) == "nama" for m in
                (_LABEL_RE.match(c[0].strip()) for c in current) if m)):
            flush()
        current.append((stripped, date))
        if label == "item":
            current_has_items = True
        elif label is None and parse_item(stripped) is not None:
            current_has_items = True
    flush()
    return blocks


def _parse_block(lines: list[tuple[str, str]]) -> ParsedOrder:
    order = ParsedOrder(teks_asli="\n".join(line for line, _ in lines))
    unlabeled: list[str] = []
    in_items = False

    def add_items(value: str) -> None:
        for segment in _split_items(value):
            item = parse_item(segment)
            if item is None:
                if segment:
                    order.peringatan.append(f"Baris tidak dikenali sebagai item: {segment}")
                continue
            if item.harga == 0:
                order.peringatan.append(f"Harga belum ada untuk '{item.nama}', dihitung 0.")
            order.items.append(item)

    for line, export_date in lines:
        if export_date and not order.tanggal:
            order.tanggal = export_date
        label_match = _LABEL_RE.match(line)
        if label_match:
            label = _LABELS[label_match.group("label").lower()]
            value = label_match.group("value").strip()
            in_items = label == "item"
            if label == "nama":
                order.nama = _clean_name(value)
            elif label == "telepon":
                order.telepon = normalize_phone(value)
            elif label == "alamat":
                order.alamat = value
            elif label == "status":
                status = normalize_status(value)
                if status:
                    order.status = status
                elif value:
                    order.peringatan.append(f"Status '{value}' tidak dikenali, dipakai '{STATUS_BELUM}'.")
            elif label == "catatan":
                order.catatan = (order.catatan + "; " + value).strip("; ") if order.catatan else value
            elif label == "tanggal":
                order.tanggal = _parse_date(value) or order.tanggal
            elif label == "total":
                item = parse_item(value)
                order.total_tertulis = parse_price(value) if item is None or item.harga == 0 else item.harga
            elif label == "ongkir":
                order.ongkir = parse_price(value)
            elif label == "item":
                if value:
                    add_items(value)
            continue
        # Baris tanpa label
        if in_items and parse_item(line) is not None:
            add_items(line)
            continue
        in_items = False
        unlabeled.append(line)

    for line in unlabeled:
        phone_match = _PHONE_RE.search(line)
        if phone_match and not order.telepon:
            order.telepon = normalize_phone(phone_match.group(0))
            rest = (line[:phone_match.start()] + line[phone_match.end():]).strip(" -:,()")
            if rest and not order.nama and parse_item(rest) is None:
                order.nama = _clean_name(rest)
            continue
        item = parse_item(line)
        if item is not None:
            add_items(line)
            continue
        status = normalize_status(line)
        if status and len(line.split()) <= 4:
            order.status = status
            continue
        if not order.nama and len(line.split()) <= 4 and not re.search(r"\d", line):
            order.nama = _clean_name(line)
            continue
        if re.match(r"^(alamat|kirim|antar)\b", line, re.IGNORECASE):
            order.alamat = re.sub(r"^(alamat|kirim ke|kirim|antar ke|antar)\s*", "", line, flags=re.IGNORECASE)
            continue
        if not order.alamat and re.search(r"\b(jl\.?|jalan|perum|perumahan|gg\.?|gang|blok|no\.?\s*\d|rt\b|rw\b|kel\.?|kec\.?|desa|kota|gresik|surabaya)\b", line, re.IGNORECASE):
            order.alamat = line
            continue
        order.peringatan.append(f"Baris tidak dikenali: {line}")

    if not order.nama:
        order.nama = "Tanpa Nama"
        order.peringatan.append("Nama pelanggan tidak ditemukan.")
    if not order.items:
        order.peringatan.append("Tidak ada item pesanan yang terbaca.")
    if order.total_tertulis is not None and order.items and order.total_tertulis != order.total:
        order.peringatan.append(
            f"Total tertulis Rp{order.total_tertulis:,} berbeda dengan hasil hitung Rp{order.total:,}.".replace(",", ".")
        )
    return order


def parse_chat(text: str) -> list[ParsedOrder]:
    """Parse teks chat WhatsApp menjadi satu atau beberapa pesanan."""
    return [_parse_block(block) for block in split_orders(text) if block]
