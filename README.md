# Rekap Order WA UMKM

Aplikasi web sederhana untuk pemilik UMKM dan online shop yang menerima pesanan lewat chat WhatsApp. Tempel teks chat pesanan yang berantakan, aplikasi membaca nama pelanggan, nomor telepon, item, jumlah, harga satuan, ongkir, dan total, lalu menyimpannya ke database SQLite. Setelah itu Anda bisa mengubah status pembayaran, memfilter pesanan per tanggal/status, melihat ringkasan omzet harian, dan mengekspor rekap ke CSV yang langsung rapi dibuka di Excel.

Dibuat dengan Python, Flask, dan SQLite. Tampilan ramah HP dan **tanpa CDN atau pustaka eksternal**, jadi tetap berjalan secara offline.

## Fitur

- **Baca chat WhatsApp otomatis**: format berlabel (`Nama:`, `Order:`, `Alamat:`, `Status:`), format bebas per baris, daftar item multi-baris, beberapa pesanan sekaligus (dipisah baris kosong, garis `---`, atau label `Nama:` baru), serta hasil ekspor chat WhatsApp (`[18.42, 1/1/2027] Dewi: ...`).
- **Format item fleksibel**: `2x Kebab Jumbo 35000`, `2 x Kebab @35.000`, `Kebab Jumbo x3 35000`, `Brownies (2) 25k`, `4 pcs Risoles 3000`, `Es Teh Rp5.000`, dan beberapa item dalam satu baris dipisah koma, `+`, atau `dan`.
- **Harga gaya Indonesia**: `35000`, `35.000`, `35,000`, `Rp35rb`, `25k`, `1,5jt`.
- **Nomor telepon dinormalkan**: `+62 812-...`, `0812 ...` menjadi `0812...`.
- **Pratinjau sebelum simpan**: hasil pembacaan bisa dicek dan diperbaiki (nama, item, jumlah, harga, ongkir, tanggal, status) sebelum masuk database. Peringatan muncul bila harga belum ada atau total yang tertulis di chat berbeda dari hasil hitung.
- **Kelola pesanan**: ubah status `Belum Bayar` → `Lunas` → `Dikirim` dengan satu tombol, edit pesanan, hapus pesanan.
- **Filter**: per tanggal, per status, dan pencarian nama/telepon/alamat.
- **Ringkasan harian**: jumlah pesanan, total penjualan, sudah dibayar (Lunas + Dikirim), belum dibayar, rata-rata per pesanan, dan produk terlaris.
- **Ekspor CSV UTF-8 dengan BOM**: kompatibel dengan Excel, termasuk baris total. Ada juga ekspor ringkasan harian.

## Contoh format chat WA

Format berlabel (`examples/format-berlabel.txt`):

```text
Nama: Budi
Order: 2x Kebab Jumbo 35000, 1x Es Teh 5000
Alamat: Gresik
Status: Lunas
```

Format bebas (`examples/format-bebas.txt`):

```text
Siti Rahma
0812-3456-7890
2x Kebab Jumbo 35000
1 Es Teh 5000
Perumahan Griya Asri blok B2 Gresik
belum bayar
```

Beberapa pesanan sekaligus (`examples/beberapa-pesanan.txt`):

```text
Nama: Budi
No HP: 0813-2222-1111
Order:
- 2x Kebab Jumbo @35.000
- 1x Es Teh 5rb
Alamat: Gresik
Ongkir: 8000
Status: Lunas

Nama: Ani
Pesanan: Kebab Jumbo x3 35000, Brownies (2) 25k
Alamat: Jl. Veteran no 12 Surabaya
Catatan: pedas sedang
Total: Rp155.000
Status: belum bayar
---
[18.42, 1/1/2027] Dewi: Nama: Dewi
[18.42, 1/1/2027] Dewi: Order: 4 pcs Risoles 3000 + 2 Es Jeruk 6000
[18.43, 1/1/2027] Dewi: Status: dikirim
```

Label yang dikenali antara lain: `Nama`/`Pemesan`, `No HP`/`WA`/`Telepon`, `Order`/`Pesanan`/`Menu`, `Alamat`/`Kirim ke`, `Status`/`Pembayaran`, `Catatan`, `Tanggal`, `Ongkir`, dan `Total`. Status seperti `sudah bayar`, `paid`, atau `transfer` dibaca sebagai **Lunas**; `belum`, `blm bayar`, atau `COD` sebagai **Belum Bayar**; `dikirim`, `terkirim`, atau `selesai` sebagai **Dikirim**.

## Cara install & jalankan

Butuh Python 3.10 atau lebih baru.

```bash
git clone https://github.com/seventeen2007/rekap-order-wa-umkm.git
cd rekap-order-wa-umkm
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Buka [http://127.0.0.1:5001](http://127.0.0.1:5001) di browser HP atau laptop.

1. Tempel chat pesanan WhatsApp ke kotak teks, pilih tanggal bila perlu, lalu klik **Baca Pesanan**.
2. Periksa pratinjau, perbaiki bila ada yang kurang tepat, lalu klik **Simpan Pesanan**.
3. Di daftar pesanan, klik **Ganti** untuk mengubah status, **Edit** untuk memperbaiki, atau **Hapus**.
4. Gunakan filter tanggal/status, lalu klik **Ekspor CSV (Excel)** untuk mengunduh rekap.
5. Buka menu **Ringkasan Harian** untuk melihat omzet per hari dan produk terlaris.

Database disimpan di `data/rekap.db` (dibuat otomatis). Lokasi bisa diganti dengan variabel lingkungan `REKAP_DB`, dan port dengan `PORT`.

```bash
REKAP_DB=/lokasi/lain/rekap.db PORT=8080 python app.py
```

Agar bisa dibuka dari HP lain di WiFi yang sama: `HOST=0.0.0.0 python app.py`, lalu buka `http://<ip-laptop>:5001`.

## Struktur proyek

```text
rekap/
  parser.py     pembaca teks chat WA: label, item, harga, telepon, status, pemisah pesanan
  db.py         SQLite: simpan, ubah, hapus, filter, ringkasan, ekspor CSV
app.py          aplikasi Flask dan semua halaman
templates/      halaman HTML (Bahasa Indonesia)
static/         CSS tanpa dependensi eksternal
examples/       contoh chat WA dan hasil ekspor CSV
tests/          pengujian pytest
```

## Pengujian

```bash
pip install -r requirements.txt
python -m pytest -q
```

Pengujian mencakup berbagai format item dan harga, format bebas dan berlabel, beberapa pesanan sekaligus, format ekspor WhatsApp, peringatan, operasi SQLite (tambah, baca, ubah status, edit, hapus), filter, total dan ringkasan harian, ekspor CSV dengan BOM, serta semua halaman Flask.

## Contoh hasil ekspor

Lihat `examples/rekap-2027-01-01.csv` dan `examples/ringkasan-harian.csv`.

## Lisensi

Lisensi MIT. Lihat [LICENSE](LICENSE).

## Penulis

**Alfin Nafiis Nasrullah**, lulusan Rekayasa Perangkat Lunak dari Gresik, Jawa Timur.
GitHub: [@seventeen2007](https://github.com/seventeen2007) · Portofolio: [https://katalog-digital.apps.grok.bot](https://katalog-digital.apps.grok.bot)

Menerima pembuatan aplikasi kasir/rekap pesanan, otomatisasi data, dan website sederhana untuk UMKM, baik untuk perbaikan cepat maupun kerja sama jangka panjang.
