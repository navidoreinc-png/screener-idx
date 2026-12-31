# Screener IDX dua layer

Jalankan setelah bursa tutup (16.30 WIB):

    pip install -r requirements.txt
    python screener.py

Hasil: `output/hasil_screener.xlsx` dan data situs di `situs/`. Tanpa Python, buka `IDX_Screener_Colab.ipynb` di Google Colab.

## Alur
1. **Arah IHSG**: checklist 0-5 (MA50, MA200, breadth, rupiah, EIDO vs EEM). 0-1 Defensif, 2-3 Netral, 4-5 Ofensif.
2. **Beta**: Ofensif mencari beta tinggi, Defensif mencari beta rendah; alpha positif selalu dihargai.
3. **Skor**: beta 35%, teknikal 35%, volume 20%, katalis 10%. Layer 2 ditambah skor potensi (pertumbuhan laba, pendapatan, ROE, PER) 15%.
4. **Prediksi 20 hari** = beta x ekspektasi IHSG + keunggulan kuantitatif + katalis, dengan rentang 80%.

## Rekomendasi 1, 3, dan 6 bulan (`horizon.py`)
- Bobot 15 faktor dipelajari terpisah per jangka waktu dari data sejak 2016, lalu diuji tahun demi tahun mulai 2019 dengan model yang hanya melihat masa lalu.
- Target dan stop = kelipatan ATR harian x akar(jumlah hari), diatur di `JARAK`. Hasil simulasinya ada di lembar Akurasi 10 tahun dan di situs.
- Urutan akhir: 90% model, 10% katalis. Saringan: laba dan ROE positif, transaksi minimal Rp3 M/hari, maksimal 2 saham per sektor, tidak sedang kena kejutan negatif yang belum tercermin di harga.

## Situs
Folder `situs/` adalah situs statis. Untuk melihatnya di komputer: `cd situs && python -m http.server`, lalu buka http://localhost:8000.

## Katalis (`catalysts.csv`), bagian yang paling perlu kamu rawat
| Kolom | Isi |
|---|---|
| saham | kode dipisah spasi |
| arah | 1 positif, -1 negatif |
| peluang | 0-1, peluang terjadi |
| dampak_pct | perkiraan dampak harga bila terjadi penuh, di luar gerak IHSG |
| mulai | tanggal rumor mulai beredar; dasar menghitung berapa yang sudah di-price in |
| tanggal_event | tanggal kepastian; kosong untuk tema atau kejutan |
| tipe | `jadwal`, `tema`, atau `kejutan` |

Setiap saham di screener sebaiknya punya minimal 2 katalis; log `screener.py` menyebut saham yang kurang. Katalis hilang sendiri setelah kedaluwarsa: jadwal 20 hari bursa sesudah tanggalnya, kejutan 60, tema 120 sejak `mulai`.

**Kabar otomatis** (`katalis_auto` di `news.py`): setiap hari judul berita 45 hari terakhir dibaca untuk mencari buyback, dividen, kontrak, akuisisi, laba, ekspansi, rights issue, dan sanksi. Hasilnya tampil di halaman saham dan mengisi kekosongan di kartu rekomendasi, tetapi tidak ikut skor.

Bobot jadwal naik saat rumor (3-20 hari sebelum), turun menjelang hari H, lalu berbalik setelah berita keluar.

## Data asing dan antrean bid/offer
Yahoo tidak menyediakannya. Unduh Ringkasan Saham harian dari situs BEI (xlsx) dan taruh di `idx_summary/`. Kalau ada, data itu mengisi separuh pilar volume.

## Yang perlu diperbarui
- `universe.py`: anggota LQ45 (daftar sekarang berlaku sampai 29 Januari 2027) dan kandidat layer 2.
- `EXPOSURE` di `screener.py`: porsi modal per regime.

## Batasan
- Sentimen tidak ikut di-backtest; arsip katalis historis tidak tersedia.
- Universe memakai saham yang ada hari ini (survivorship bias), jadi hasil historis cenderung terlalu bagus.
- Alat bantu riset, bukan nasihat investasi.

## Flashback (`flashback.py`)
`run()` memutar waktu ke satu tanggal dan mencocokkan rekomendasi dengan hasil nyata; `banyak()` mengulangnya di setiap akhir bulan. Contoh katalis masa lalu: `katalis_2026-06-30.csv`.

## Otomatis lewat GitHub (`.github/workflows/harian.yml`)
Berjalan Senin-Jumat sekitar 17.23 WIB, dengan cadangan 20.23 WIB, lalu menerbitkan situs ke GitHub Pages.
1. Buat repositori **publik** dan naikkan semua file ini ke branch `main`.
2. Settings > Pages > Source: pilih **GitHub Actions**.
3. Actions > Perbarui screener harian > **Run workflow** untuk menjalankan pertama kali.

Kalau data Yahoo tidak lengkap, proses berhenti dan situs lama dibiarkan. Lewat 4 hari tanpa pembaruan, situs menampilkan peringatan.

`catatan/rekomendasi.csv` diisi otomatis. Jangan diubah manual, karena itulah bukti rekam jejaknya.

Yang tetap dirawat manual: `catalysts.csv` dan daftar LQ45 beserta `LQ45_SAMPAI` di `universe.py`. Mengubah file itu di GitHub langsung memicu hitung ulang.

Sebelum menaikkan perubahan, jalankan `python cek_katalis.py` untuk memeriksa formatnya.
