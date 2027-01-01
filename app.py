"""Aplikasi web Rekap Order WA UMKM (Flask + SQLite)."""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import date
from pathlib import Path

from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for

from rekap.db import Database, export_csv, export_ringkasan_csv, rupiah
from rekap.parser import STATUSES, Item, ParsedOrder, normalize_phone, parse_chat

ROOT = Path(__file__).resolve().parent
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _valid_date(value: str | None) -> str:
    value = (value or "").strip()
    if DATE_RE.match(value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            return ""
    return ""


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value).strip() or default)
    except (TypeError, ValueError):
        return default


def create_app(db_path: str | Path | None = None) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
    app.secret_key = os.environ.get("REKAP_SECRET", secrets.token_hex(16))
    db = Database(db_path or os.environ.get("REKAP_DB", ROOT / "data" / "rekap.db"))
    app.extensions["db"] = db
    app.jinja_env.filters["rupiah"] = rupiah

    def filters_from_request():
        tanggal = _valid_date(request.args.get("tanggal"))
        status = request.args.get("status", "").strip()
        if status not in STATUSES:
            status = ""
        cari = request.args.get("cari", "").strip()
        return tanggal, status, cari

    @app.context_processor
    def inject_globals():
        return {"statuses": STATUSES, "hari_ini": date.today().isoformat()}

    @app.get("/")
    def index():
        tanggal, status, cari = filters_from_request()
        pesanan = db.daftar_pesanan(tanggal=tanggal or None, status=status or None, cari=cari or None)
        ringkasan = db.ringkasan(tanggal=tanggal or None)
        return render_template("index.html", pesanan=pesanan, ringkasan=ringkasan, tanggal=tanggal,
                               status=status, cari=cari, teks="", pratinjau=None)

    @app.post("/pratinjau")
    def pratinjau():
        teks = request.form.get("teks", "")
        tanggal_default = _valid_date(request.form.get("tanggal")) or date.today().isoformat()
        hasil = parse_chat(teks)
        if not hasil:
            flash("Tempel dulu teks chat pesanan WhatsApp.")
            return redirect(url_for("index"))
        for order in hasil:
            if not order.tanggal:
                order.tanggal = tanggal_default
        tanggal, status, cari = "", "", ""
        pesanan = db.daftar_pesanan()
        return render_template("index.html", pesanan=pesanan, ringkasan=db.ringkasan(), tanggal=tanggal,
                               status=status, cari=cari, teks=teks, pratinjau=hasil,
                               pratinjau_json=[json.dumps(o.to_dict(), ensure_ascii=False) for o in hasil])

    @app.post("/simpan")
    def simpan():
        jumlah = _int(request.form.get("jumlah"), 0)
        tersimpan = 0
        dilewati = 0
        for idx in range(jumlah):
            prefix = f"p{idx}-"
            if request.form.get(prefix + "ikutkan") != "on":
                dilewati += 1
                continue
            names = request.form.getlist(prefix + "item_nama")
            qtys = request.form.getlist(prefix + "item_qty")
            hargas = request.form.getlist(prefix + "item_harga")
            items = []
            for nama, qty, harga in zip(names, qtys, hargas):
                nama = nama.strip()
                if not nama:
                    continue
                items.append(Item(nama=nama, qty=max(1, _int(qty, 1)), harga=max(0, _int(harga, 0))))
            if not items:
                dilewati += 1
                continue
            status = request.form.get(prefix + "status", STATUSES[0])
            order = ParsedOrder(
                nama=request.form.get(prefix + "nama", "").strip() or "Tanpa Nama",
                telepon=normalize_phone(request.form.get(prefix + "telepon", "")),
                alamat=request.form.get(prefix + "alamat", "").strip(),
                status=status if status in STATUSES else STATUSES[0],
                catatan=request.form.get(prefix + "catatan", "").strip(),
                ongkir=max(0, _int(request.form.get(prefix + "ongkir"), 0)),
                items=items,
                teks_asli=request.form.get(prefix + "teks_asli", ""),
            )
            tanggal = _valid_date(request.form.get(prefix + "tanggal")) or date.today().isoformat()
            db.tambah_pesanan(order, tanggal=tanggal)
            tersimpan += 1
        if tersimpan:
            flash(f"{tersimpan} pesanan berhasil disimpan." + (f" {dilewati} dilewati." if dilewati else ""))
        else:
            flash("Tidak ada pesanan yang disimpan. Pastikan minimal satu item terisi.")
        return redirect(url_for("index"))

    @app.post("/pesanan/<int:pesanan_id>/status")
    def ubah_status(pesanan_id: int):
        status = request.form.get("status", "")
        try:
            if status == "berikutnya":
                baru = db.status_berikutnya(pesanan_id)
                if baru is None:
                    abort(404)
            else:
                if not db.ubah_status(pesanan_id, status):
                    abort(404)
                baru = status
        except ValueError:
            flash("Status tidak valid.")
            return redirect(request.referrer or url_for("index"))
        flash(f"Status pesanan #{pesanan_id} diubah menjadi {baru}.")
        return redirect(request.referrer or url_for("index"))

    @app.post("/pesanan/<int:pesanan_id>/hapus")
    def hapus(pesanan_id: int):
        if not db.hapus_pesanan(pesanan_id):
            abort(404)
        flash(f"Pesanan #{pesanan_id} dihapus.")
        return redirect(url_for("index"))

    @app.route("/pesanan/<int:pesanan_id>/edit", methods=["GET", "POST"])
    def edit(pesanan_id: int):
        pesanan = db.ambil_pesanan(pesanan_id)
        if pesanan is None:
            abort(404)
        if request.method == "POST":
            items = []
            for nama, qty, harga in zip(request.form.getlist("item_nama"), request.form.getlist("item_qty"),
                                        request.form.getlist("item_harga")):
                if nama.strip():
                    items.append({"nama": nama.strip(), "qty": max(1, _int(qty, 1)), "harga": max(0, _int(harga, 0))})
            if not items:
                flash("Pesanan harus memiliki minimal satu item.")
                return redirect(url_for("edit", pesanan_id=pesanan_id))
            db.perbarui_pesanan(
                pesanan_id,
                nama=request.form.get("nama", "").strip(),
                telepon=normalize_phone(request.form.get("telepon", "")),
                alamat=request.form.get("alamat", "").strip(),
                catatan=request.form.get("catatan", "").strip(),
                tanggal=_valid_date(request.form.get("tanggal")) or pesanan["tanggal"],
                ongkir=max(0, _int(request.form.get("ongkir"), 0)),
                items=items,
            )
            status = request.form.get("status", "")
            if status in STATUSES:
                db.ubah_status(pesanan_id, status)
            flash(f"Pesanan #{pesanan_id} diperbarui.")
            return redirect(url_for("index", tanggal=pesanan["tanggal"]))
        return render_template("edit.html", p=pesanan)

    @app.get("/pesanan/<int:pesanan_id>")
    def detail(pesanan_id: int):
        pesanan = db.ambil_pesanan(pesanan_id)
        if pesanan is None:
            abort(404)
        return render_template("detail.html", p=pesanan)

    @app.get("/ringkasan")
    def ringkasan():
        dari = _valid_date(request.args.get("dari"))
        sampai = _valid_date(request.args.get("sampai"))
        harian = db.ringkasan_harian(dari or None, sampai or None)
        total = db.ringkasan(dari=dari or None, sampai=sampai or None)
        return render_template("ringkasan.html", harian=harian, total=total, dari=dari, sampai=sampai)

    @app.get("/ekspor.csv")
    def ekspor():
        tanggal, status, cari = filters_from_request()
        pesanan = db.daftar_pesanan(tanggal=tanggal or None, status=status or None, cari=cari or None)
        nama = f"rekap-order-{tanggal or 'semua'}.csv"
        return Response(export_csv(list(reversed(pesanan))), mimetype="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="{nama}"'})

    @app.get("/ekspor-ringkasan.csv")
    def ekspor_ringkasan():
        dari = _valid_date(request.args.get("dari"))
        sampai = _valid_date(request.args.get("sampai"))
        data = export_ringkasan_csv(db.ringkasan_harian(dari or None, sampai or None))
        return Response(data, mimetype="text/csv; charset=utf-8", headers={
            "Content-Disposition": 'attachment; filename="ringkasan-harian.csv"'})

    @app.get("/kesehatan")
    def kesehatan():
        return {"status": "ok"}

    @app.errorhandler(404)
    def tidak_ditemukan(_e):
        return render_template("404.html"), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5001")), debug=False)
