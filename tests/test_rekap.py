from datetime import date
from pathlib import Path

import pytest

from rekap.db import Database, export_csv, export_ringkasan_csv, rupiah
from rekap.parser import (
    Item, ParsedOrder, normalize_phone, normalize_status, parse_chat, parse_item, parse_price,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


# ------------------------------------------------------------------ harga & item
@pytest.mark.parametrize("text,expected", [
    ("35000", 35000), ("35.000", 35000), ("35,000", 35000), ("Rp 12.500", 12500),
    ("Rp35rb", 35000), ("35k", 35000), ("1,5jt", 1500000), ("2jt", 2000000), ("", 0),
])
def test_parse_price(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize("line,nama,qty,harga", [
    ("2x Kebab Jumbo 35000", "Kebab Jumbo", 2, 35000),
    ("1x Es Teh 5000", "Es Teh", 1, 5000),
    ("- 2 x Kebab @35.000", "Kebab", 2, 35000),
    ("• 2pcs Brownies 25k", "Brownies", 2, 25000),
    ("Kebab Jumbo x2 35000", "Kebab Jumbo", 2, 35000),
    ("Kebab Jumbo (2) 35rb", "Kebab Jumbo", 2, 35000),
    ("Es Teh 3 gelas 5000", "Es Teh", 3, 5000),
    ("Es Teh Rp5.000", "Es Teh", 1, 5000),
    ("1. 2x Kebab Jumbo Rp35.000", "Kebab Jumbo", 2, 35000),
    ("2x Kebab Jumbo", "Kebab Jumbo", 2, 0),
])
def test_parse_item_formats(line, nama, qty, harga):
    item = parse_item(line)
    assert item is not None, line
    assert (item.nama, item.qty, item.harga) == (nama, qty, harga)
    assert item.subtotal == qty * harga


@pytest.mark.parametrize("line", ["Paket 2", "Budi", "Status: Lunas", "081234567890", ""])
def test_parse_item_rejects_non_items(line):
    assert parse_item(line) is None


def test_phone_and_status_normalization():
    assert normalize_phone("+62 812-3456-7890") == "081234567890"
    assert normalize_phone("0812 3456 7890") == "081234567890"
    assert normalize_phone("81234567890") == "081234567890"
    assert normalize_status("Lunas") == "Lunas"
    assert normalize_status("sudah bayar ya") == "Lunas"
    assert normalize_status("blm bayar") == "Belum Bayar"
    assert normalize_status("COD") == "Belum Bayar"
    assert normalize_status("sudah dikirim") == "Dikirim"
    assert normalize_status("entah") is None


# ------------------------------------------------------------------ chat
def test_labeled_format_from_brief():
    orders = parse_chat("Nama: Budi\nOrder: 2x Kebab Jumbo 35000, 1x Es Teh 5000\nAlamat: Gresik\nStatus: Lunas")
    assert len(orders) == 1
    o = orders[0]
    assert o.nama == "Budi" and o.alamat == "Gresik" and o.status == "Lunas"
    assert [(i.nama, i.qty, i.harga) for i in o.items] == [("Kebab Jumbo", 2, 35000), ("Es Teh", 1, 5000)]
    assert o.total == 75000
    assert o.peringatan == []


def test_free_form_lines():
    o = parse_chat((EXAMPLES / "format-bebas.txt").read_text(encoding="utf-8"))[0]
    assert o.nama == "Siti Rahma"
    assert o.telepon == "081234567890"
    assert o.alamat == "Perumahan Griya Asri blok B2 Gresik"
    assert o.status == "Belum Bayar"
    assert len(o.items) == 2 and o.total == 75000


def test_multiple_orders_multiline_items_and_export_format():
    orders = parse_chat((EXAMPLES / "beberapa-pesanan.txt").read_text(encoding="utf-8"))
    assert [o.nama for o in orders] == ["Budi", "Ani", "Dewi"]
    budi, ani, dewi = orders
    assert budi.telepon == "081322221111"
    assert budi.ongkir == 8000 and budi.total == 83000
    assert [(i.nama, i.qty, i.harga) for i in ani.items] == [("Kebab Jumbo", 3, 35000), ("Brownies", 2, 25000)]
    assert ani.total == 155000 and ani.catatan == "pedas sedang"
    assert dewi.status == "Dikirim" and dewi.tanggal == "2027-01-01" and dewi.total == 24000


def test_orders_separated_by_new_name_without_blank_line():
    text = "Nama: A\nOrder: 1x Teh 5000\nNama: B\nOrder: 2x Kopi 10000"
    orders = parse_chat(text)
    assert [o.nama for o in orders] == ["A", "B"]
    assert orders[1].total == 20000


def test_total_mismatch_and_missing_price_warnings():
    o = parse_chat("Nama: Ani\nOrder: 2x Kebab 35000\nTotal: 80000")[0]
    assert any("berbeda" in w for w in o.peringatan)
    o = parse_chat("Nama: Ani\nOrder: 2x Kebab")[0]
    assert o.items[0].harga == 0
    assert any("Harga belum ada" in w for w in o.peringatan)


def test_missing_name_and_no_items():
    o = parse_chat("Order: 2x Kebab 35000")[0]
    assert o.nama == "Tanpa Nama"
    assert any("Nama pelanggan" in w for w in o.peringatan)
    o = parse_chat("Nama: Budi\nAlamat: Gresik")[0]
    assert o.items == []
    assert any("Tidak ada item" in w for w in o.peringatan)
    assert parse_chat("") == []
    assert parse_chat("   \n\n") == []


def test_unknown_status_defaults_to_unpaid():
    o = parse_chat("Nama: Budi\nOrder: 1x Teh 5000\nStatus: mungkin")[0]
    assert o.status == "Belum Bayar"
    assert any("tidak dikenali" in w for w in o.peringatan)


def test_explicit_date_label():
    o = parse_chat("Tanggal: 31/12/2026\nNama: Budi\nOrder: 1x Teh 5000")[0]
    assert o.tanggal == "2026-12-31"


def test_windows_line_endings_and_item_with_comma_in_name():
    o = parse_chat("Nama: Budi\r\nOrder: 2x Kebab, Jumbo 35000\r\nStatus: Lunas\r\n")[0]
    assert len(o.items) == 1
    assert o.items[0].nama == "Kebab, Jumbo"


# ------------------------------------------------------------------ SQLite
@pytest.fixture
def db():
    return Database(":memory:")


def make_order(nama="Budi", status="Belum Bayar", items=(("Kebab Jumbo", 2, 35000), ("Es Teh", 1, 5000)), ongkir=0):
    return ParsedOrder(nama=nama, status=status, ongkir=ongkir, items=[Item(*i) for i in items], telepon="08123")


def test_crud_and_totals(db):
    pid = db.tambah_pesanan(make_order(ongkir=8000), tanggal="2027-01-01")
    p = db.ambil_pesanan(pid)
    assert p["nama"] == "Budi" and p["total"] == 83000
    assert [i["subtotal"] for i in p["items"]] == [70000, 5000]

    assert db.ubah_status(pid, "Lunas") is True
    assert db.ambil_pesanan(pid)["status"] == "Lunas"
    with pytest.raises(ValueError):
        db.ubah_status(pid, "Hilang")
    assert db.ubah_status(999, "Lunas") is False

    assert db.status_berikutnya(pid) == "Dikirim"
    assert db.status_berikutnya(pid) == "Belum Bayar"

    assert db.perbarui_pesanan(pid, nama="Budi S", telepon="0812", alamat="Gresik", catatan="", tanggal="2027-01-02",
                               ongkir=0, items=[{"nama": "Kebab", "qty": 1, "harga": 30000}]) is True
    p = db.ambil_pesanan(pid)
    assert p["nama"] == "Budi S" and p["total"] == 30000 and len(p["items"]) == 1 and p["tanggal"] == "2027-01-02"

    assert db.hapus_pesanan(pid) is True
    assert db.ambil_pesanan(pid) is None
    assert db.hapus_pesanan(pid) is False


def test_order_requires_items(db):
    with pytest.raises(ValueError):
        db.tambah_pesanan(ParsedOrder(nama="Kosong"))


def test_filters_and_daily_summary(db):
    db.tambah_pesanan(make_order("Budi", "Lunas"), tanggal="2027-01-01")
    db.tambah_pesanan(make_order("Ani", "Belum Bayar", items=(("Brownies", 2, 25000),)), tanggal="2027-01-01")
    db.tambah_pesanan(make_order("Dewi", "Dikirim", items=(("Risoles", 4, 3000),)), tanggal="2027-01-02")

    assert len(db.daftar_pesanan()) == 3
    assert len(db.daftar_pesanan(tanggal="2027-01-01")) == 2
    assert [p["nama"] for p in db.daftar_pesanan(status="Lunas")] == ["Budi"]
    assert [p["nama"] for p in db.daftar_pesanan(cari="ani")] == ["Ani"]
    assert len(db.daftar_pesanan(dari="2027-01-02")) == 1

    r = db.ringkasan(tanggal="2027-01-01")
    assert r["jumlah_pesanan"] == 2
    assert r["total_penjualan"] == 125000
    assert r["omzet_dibayar"] == 75000
    assert r["belum_dibayar"] == 50000
    assert r["per_status"]["Lunas"]["jumlah"] == 1
    assert r["produk_terlaris"][0]["nama"] in ("Kebab Jumbo", "Brownies")

    harian = db.ringkasan_harian()
    assert [h["tanggal"] for h in harian] == ["2027-01-02", "2027-01-01"]
    assert harian[1]["total_penjualan"] == 125000
    assert db.tanggal_tersedia() == ["2027-01-02", "2027-01-01"]


def test_default_date_is_today(db):
    pid = db.tambah_pesanan(make_order())
    assert db.ambil_pesanan(pid)["tanggal"] == date.today().isoformat()


def test_persistence_on_disk(tmp_path):
    path = tmp_path / "sub" / "rekap.db"
    db = Database(path)
    pid = db.tambah_pesanan(make_order(), tanggal="2027-01-01")
    again = Database(path)
    assert again.ambil_pesanan(pid)["total"] == 75000


def test_csv_export_has_bom_and_total(db):
    db.tambah_pesanan(make_order("Budi", "Lunas"), tanggal="2027-01-01")
    db.tambah_pesanan(make_order("Ani", items=(("Brownies", 2, 25000),)), tanggal="2027-01-01")
    data = export_csv(db.daftar_pesanan())
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("ID,Tanggal,Nama")
    assert "2x Kebab Jumbo @35000; 1x Es Teh @5000" in text
    assert "TOTAL,125000" in text
    summary = export_ringkasan_csv(db.ringkasan_harian()).decode("utf-8-sig")
    assert "2027-01-01,2,125000,75000,50000" in summary
    assert rupiah(1250000) == "Rp1.250.000"


# ------------------------------------------------------------------ Flask
@pytest.fixture
def client(tmp_path):
    from app import create_app
    app = create_app(tmp_path / "test.db")
    app.config["TESTING"] = True
    return app.test_client()


def save_via_preview(client, text, **overrides):
    page = client.post("/pratinjau", data={"teks": text, "tanggal": "2027-01-01"})
    assert page.status_code == 200
    orders = parse_chat(text)
    form = {"jumlah": str(len(orders))}
    for idx, o in enumerate(orders):
        prefix = f"p{idx}-"
        form[prefix + "ikutkan"] = "on"
        form[prefix + "nama"] = o.nama
        form[prefix + "telepon"] = o.telepon
        form[prefix + "alamat"] = o.alamat
        form[prefix + "status"] = o.status
        form[prefix + "tanggal"] = o.tanggal or "2027-01-01"
        form[prefix + "ongkir"] = str(o.ongkir)
        form[prefix + "catatan"] = o.catatan
        form[prefix + "teks_asli"] = o.teks_asli
        form[prefix + "item_nama"] = [i.nama for i in o.items]
        form[prefix + "item_qty"] = [str(i.qty) for i in o.items]
        form[prefix + "item_harga"] = [str(i.harga) for i in o.items]
    form.update(overrides)
    return page, client.post("/simpan", data=form)


def test_pages_render(client):
    for path in ("/", "/ringkasan"):
        response = client.get(path)
        assert response.status_code == 200
    assert "Rekap Order WA UMKM" in client.get("/").get_data(as_text=True)
    assert client.get("/kesehatan").json == {"status": "ok"}
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/pesanan/123").status_code == 404
    assert "cdn" not in client.get("/").get_data(as_text=True).lower()


def test_preview_save_status_filter_export_flow(client):
    text = (EXAMPLES / "beberapa-pesanan.txt").read_text(encoding="utf-8")
    page, saved = save_via_preview(client, text)
    html = page.get_data(as_text=True)
    assert "Pratinjau" in html and "Dewi" in html
    assert saved.status_code == 302
    listing = client.get("/").get_data(as_text=True)
    for name in ("Budi", "Ani", "Dewi"):
        assert name in listing
    assert "Rp83.000" in listing

    # filter status
    lunas = client.get("/?status=Lunas").get_data(as_text=True)
    assert "Budi" in lunas and "Ani" not in lunas
    # filter tanggal
    day = client.get("/?tanggal=2027-01-01").get_data(as_text=True)
    assert "Dewi" in day
    other_day = client.get("/?tanggal=2027-01-05").get_data(as_text=True)
    assert "Belum ada pesanan untuk filter ini." in other_day and "Rp83.000" not in other_day

    db = client.application.extensions["db"]
    ani = [p for p in db.daftar_pesanan() if p["nama"] == "Ani"][0]
    response = client.post(f"/pesanan/{ani['id']}/status", data={"status": "berikutnya"})
    assert response.status_code == 302
    assert db.ambil_pesanan(ani["id"])["status"] == "Lunas"
    client.post(f"/pesanan/{ani['id']}/status", data={"status": "Dikirim"})
    assert db.ambil_pesanan(ani["id"])["status"] == "Dikirim"
    client.post(f"/pesanan/{ani['id']}/status", data={"status": "ngawur"})
    assert db.ambil_pesanan(ani["id"])["status"] == "Dikirim"

    detail = client.get(f"/pesanan/{ani['id']}")
    assert detail.status_code == 200 and "Brownies" in detail.get_data(as_text=True)

    csv_response = client.get("/ekspor.csv?tanggal=2027-01-01")
    assert csv_response.status_code == 200
    assert csv_response.data.startswith(b"\xef\xbb\xbf")
    assert "rekap-order-2027-01-01.csv" in csv_response.headers["Content-Disposition"]
    assert b"Dewi" in csv_response.data

    summary_page = client.get("/ringkasan").get_data(as_text=True)
    assert "Kebab Jumbo" in summary_page
    summary_csv = client.get("/ekspor-ringkasan.csv")
    assert summary_csv.data.startswith(b"\xef\xbb\xbf")
    assert b"2027-01-01,3" in summary_csv.data


def test_preview_edit_before_save_and_skip(client):
    text = "Nama: Budi\nOrder: 2x Kebab Jumbo\nStatus: Lunas"
    page = client.post("/pratinjau", data={"teks": text})
    assert "Harga belum ada" in page.get_data(as_text=True)
    client.post("/simpan", data={
        "jumlah": "1", "p0-ikutkan": "on", "p0-nama": "Budi", "p0-status": "Lunas", "p0-tanggal": "2027-01-01",
        "p0-item_nama": ["Kebab Jumbo"], "p0-item_qty": ["2"], "p0-item_harga": ["35000"],
    })
    db = client.application.extensions["db"]
    assert db.daftar_pesanan()[0]["total"] == 70000

    client.post("/simpan", data={"jumlah": "1", "p0-nama": "Lewat", "p0-item_nama": ["X"], "p0-item_qty": ["1"],
                                 "p0-item_harga": ["1000"]})
    assert len(db.daftar_pesanan()) == 1
    empty = client.post("/pratinjau", data={"teks": "  "})
    assert empty.status_code == 302


def test_edit_and_delete_routes(client):
    save_via_preview(client, "Nama: Budi\nOrder: 2x Kebab Jumbo 35000\nAlamat: Gresik")
    db = client.application.extensions["db"]
    pid = db.daftar_pesanan()[0]["id"]
    assert client.get(f"/pesanan/{pid}/edit").status_code == 200
    response = client.post(f"/pesanan/{pid}/edit", data={
        "nama": "Budi Santoso", "telepon": "+62 812 0000 1111", "alamat": "Gresik", "tanggal": "2027-01-03",
        "status": "Lunas", "ongkir": "5000", "catatan": "tanpa saus",
        "item_nama": ["Kebab Jumbo", "Es Teh"], "item_qty": ["3", "2"], "item_harga": ["35000", "5000"],
    })
    assert response.status_code == 302
    p = db.ambil_pesanan(pid)
    assert p["nama"] == "Budi Santoso" and p["telepon"] == "081200001111"
    assert p["total"] == 3 * 35000 + 2 * 5000 + 5000
    assert p["status"] == "Lunas" and p["tanggal"] == "2027-01-03"

    bad = client.post(f"/pesanan/{pid}/edit", data={"nama": "X", "item_nama": [""], "item_qty": ["1"], "item_harga": ["1"]})
    assert bad.status_code == 302
    assert db.ambil_pesanan(pid)["nama"] == "Budi Santoso"

    assert client.post(f"/pesanan/{pid}/hapus").status_code == 302
    assert db.ambil_pesanan(pid) is None
    assert client.post(f"/pesanan/{pid}/hapus").status_code == 404
    assert client.get("/pesanan/999/edit").status_code == 404
