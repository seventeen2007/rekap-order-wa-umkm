"""Penyimpanan SQLite untuk pesanan UMKM."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from .parser import STATUSES, ParsedOrder

SCHEMA = """
CREATE TABLE IF NOT EXISTS pesanan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT NOT NULL,
    nama TEXT NOT NULL,
    telepon TEXT NOT NULL DEFAULT '',
    alamat TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Belum Bayar',
    catatan TEXT NOT NULL DEFAULT '',
    ongkir INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    teks_asli TEXT NOT NULL DEFAULT '',
    dibuat_pada TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_pesanan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pesanan_id INTEGER NOT NULL REFERENCES pesanan(id) ON DELETE CASCADE,
    nama TEXT NOT NULL,
    qty INTEGER NOT NULL,
    harga INTEGER NOT NULL,
    subtotal INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pesanan_tanggal ON pesanan(tanggal);
CREATE INDEX IF NOT EXISTS idx_pesanan_status ON pesanan(status);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        if self.path == ":memory:":
            self._memory_conn = self._new_connection()
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def _new_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def connect(self):
        conn = self._memory_conn or self._new_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if self._memory_conn is None:
                conn.close()

    # ---------------------------------------------------------------- create
    def tambah_pesanan(self, order: ParsedOrder, tanggal: str | None = None) -> int:
        if not order.items:
            raise ValueError("Pesanan harus memiliki minimal satu item.")
        tanggal_final = tanggal or order.tanggal or date.today().isoformat()
        status = order.status if order.status in STATUSES else STATUSES[0]
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO pesanan (tanggal, nama, telepon, alamat, status, catatan, ongkir, total, teks_asli, dibuat_pada)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tanggal_final, order.nama or "Tanpa Nama", order.telepon, order.alamat, status, order.catatan,
                 int(order.ongkir), int(order.total), order.teks_asli,
                 datetime.now().isoformat(timespec="seconds")),
            )
            pesanan_id = int(cursor.lastrowid)
            conn.executemany(
                "INSERT INTO item_pesanan (pesanan_id, nama, qty, harga, subtotal) VALUES (?, ?, ?, ?, ?)",
                [(pesanan_id, i.nama, int(i.qty), int(i.harga), int(i.subtotal)) for i in order.items],
            )
        return pesanan_id

    # ---------------------------------------------------------------- read
    def _lengkapi(self, conn: sqlite3.Connection, rows) -> list[dict]:
        hasil = []
        for row in rows:
            data = dict(row)
            items = conn.execute(
                "SELECT id, nama, qty, harga, subtotal FROM item_pesanan WHERE pesanan_id = ? ORDER BY id",
                (row["id"],),
            ).fetchall()
            data["items"] = [dict(i) for i in items]
            hasil.append(data)
        return hasil

    def daftar_pesanan(self, tanggal: str | None = None, status: str | None = None,
                       dari: str | None = None, sampai: str | None = None, cari: str | None = None) -> list[dict]:
        query = "SELECT * FROM pesanan WHERE 1=1"
        params: list = []
        if tanggal:
            query += " AND tanggal = ?"
            params.append(tanggal)
        if dari:
            query += " AND tanggal >= ?"
            params.append(dari)
        if sampai:
            query += " AND tanggal <= ?"
            params.append(sampai)
        if status:
            query += " AND status = ?"
            params.append(status)
        if cari:
            query += " AND (nama LIKE ? OR telepon LIKE ? OR alamat LIKE ?)"
            like = f"%{cari}%"
            params.extend([like, like, like])
        query += " ORDER BY tanggal DESC, id DESC"
        with self.connect() as conn:
            return self._lengkapi(conn, conn.execute(query, params).fetchall())

    def ambil_pesanan(self, pesanan_id: int) -> dict | None:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM pesanan WHERE id = ?", (pesanan_id,)).fetchall()
            hasil = self._lengkapi(conn, rows)
        return hasil[0] if hasil else None

    def tanggal_tersedia(self) -> list[str]:
        with self.connect() as conn:
            return [r[0] for r in conn.execute("SELECT DISTINCT tanggal FROM pesanan ORDER BY tanggal DESC")]

    # ---------------------------------------------------------------- update
    def ubah_status(self, pesanan_id: int, status: str) -> bool:
        if status not in STATUSES:
            raise ValueError(f"Status tidak valid: {status}")
        with self.connect() as conn:
            cursor = conn.execute("UPDATE pesanan SET status = ? WHERE id = ?", (status, pesanan_id))
            return cursor.rowcount > 0

    def status_berikutnya(self, pesanan_id: int) -> str | None:
        pesanan = self.ambil_pesanan(pesanan_id)
        if pesanan is None:
            return None
        urutan = list(STATUSES)
        baru = urutan[(urutan.index(pesanan["status"]) + 1) % len(urutan)]
        self.ubah_status(pesanan_id, baru)
        return baru

    def perbarui_pesanan(self, pesanan_id: int, *, nama: str, telepon: str, alamat: str, catatan: str,
                         tanggal: str, ongkir: int, items: list[dict]) -> bool:
        if not items:
            raise ValueError("Pesanan harus memiliki minimal satu item.")
        total = sum(int(i["qty"]) * int(i["harga"]) for i in items) + int(ongkir)
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE pesanan SET nama = ?, telepon = ?, alamat = ?, catatan = ?, tanggal = ?, ongkir = ?, total = ?"
                " WHERE id = ?",
                (nama or "Tanpa Nama", telepon, alamat, catatan, tanggal, int(ongkir), total, pesanan_id),
            )
            if cursor.rowcount == 0:
                return False
            conn.execute("DELETE FROM item_pesanan WHERE pesanan_id = ?", (pesanan_id,))
            conn.executemany(
                "INSERT INTO item_pesanan (pesanan_id, nama, qty, harga, subtotal) VALUES (?, ?, ?, ?, ?)",
                [(pesanan_id, i["nama"], int(i["qty"]), int(i["harga"]), int(i["qty"]) * int(i["harga"])) for i in items],
            )
        return True

    # ---------------------------------------------------------------- delete
    def hapus_pesanan(self, pesanan_id: int) -> bool:
        with self.connect() as conn:
            conn.execute("DELETE FROM item_pesanan WHERE pesanan_id = ?", (pesanan_id,))
            cursor = conn.execute("DELETE FROM pesanan WHERE id = ?", (pesanan_id,))
            return cursor.rowcount > 0

    # ---------------------------------------------------------------- reports
    def ringkasan(self, tanggal: str | None = None, dari: str | None = None, sampai: str | None = None) -> dict:
        pesanan = self.daftar_pesanan(tanggal=tanggal, dari=dari, sampai=sampai)
        per_status = {s: {"jumlah": 0, "total": 0} for s in STATUSES}
        produk: dict[str, dict] = {}
        for p in pesanan:
            per_status[p["status"]]["jumlah"] += 1
            per_status[p["status"]]["total"] += p["total"]
            for item in p["items"]:
                key = item["nama"].strip().lower()
                entry = produk.setdefault(key, {"nama": item["nama"].strip(), "qty": 0, "omzet": 0})
                entry["qty"] += item["qty"]
                entry["omzet"] += item["subtotal"]
        total = sum(p["total"] for p in pesanan)
        omzet_masuk = sum(p["total"] for p in pesanan if p["status"] in ("Lunas", "Dikirim"))
        return {
            "jumlah_pesanan": len(pesanan),
            "total_penjualan": total,
            "omzet_dibayar": omzet_masuk,
            "belum_dibayar": per_status["Belum Bayar"]["total"],
            "rata_rata": round(total / len(pesanan)) if pesanan else 0,
            "per_status": per_status,
            "produk_terlaris": sorted(produk.values(), key=lambda e: (-e["qty"], e["nama"].lower())),
        }

    def ringkasan_harian(self, dari: str | None = None, sampai: str | None = None) -> list[dict]:
        hasil = []
        for tanggal in self.tanggal_tersedia():
            if (dari and tanggal < dari) or (sampai and tanggal > sampai):
                continue
            r = self.ringkasan(tanggal=tanggal)
            hasil.append({"tanggal": tanggal, **{k: v for k, v in r.items() if k != "produk_terlaris"}})
        return hasil


def rupiah(value: int) -> str:
    return "Rp" + f"{int(value):,}".replace(",", ".")


def export_csv(pesanan: list[dict]) -> bytes:
    """CSV UTF-8 dengan BOM agar langsung terbaca rapi di Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["ID", "Tanggal", "Nama", "Telepon", "Alamat", "Item", "Jumlah Item", "Ongkir",
                     "Total", "Status", "Catatan"])
    for p in pesanan:
        items = "; ".join(f"{i['qty']}x {i['nama']} @{i['harga']}" for i in p["items"])
        writer.writerow([p["id"], p["tanggal"], p["nama"], p["telepon"], p["alamat"], items,
                         sum(i["qty"] for i in p["items"]), p["ongkir"], p["total"], p["status"], p["catatan"]])
    if pesanan:
        writer.writerow([])
        writer.writerow(["", "", "", "", "", "", "", "TOTAL", sum(p["total"] for p in pesanan), "", ""])
    return buffer.getvalue().encode("utf-8-sig")


def export_ringkasan_csv(ringkasan: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["Tanggal", "Jumlah Pesanan", "Total Penjualan", "Sudah Dibayar (Lunas+Dikirim)", "Belum Bayar"])
    for r in ringkasan:
        writer.writerow([r["tanggal"], r["jumlah_pesanan"], r["total_penjualan"], r["omzet_dibayar"], r["belum_dibayar"]])
    return buffer.getvalue().encode("utf-8-sig")
