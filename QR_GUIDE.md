# QR untuk Setiap Gambar yang Diupload

## Cara paling gampang — dua perintah saja

```bash
python3 buat.py foto.jpg              # pic jadi QR (foto.qr.png + foto.qr.txt)
python3 cek.py foto.jpg foto.qr.png   # ASLI / PALSU / MERAGUKAN
```

`buat.py` bikin QR V2 yang ditandatangani (kunci dibuat otomatis
kalau belum ada). `cek.py` nerima gambar file atau URL, QR file PNG,
URL, file .txt, atau teks mentah — V1/V2 dikenali otomatis, kunci
publik dicari sendiri. Tambah `--detail` kalau mau lihat pemeriksaan
lengkapnya. Detail tiap langkah ada di bawah; file-file lama
(`make_qr.py`, `sign_qr.py`, `verify_image.py`, `verify_signed.py`)
tetap bisa dipakai.

## Idenya, singkat

Gambar dan latarnya beda-beda, hasilnya juga beda. QR menyimpan
metadata gambar itu — device, 3 warna dominan, jalan ada/tidak,
cuaca, tanggal, jam — dalam format V1:

```
<device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
```

Contoh, gambar panen padi:
```
RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030
```
Artinya: device RMX750, warna emas (O), biru (B), coklat gelap (R),
tidak ada jalan (R0), cuaca cerah (CLR), 07-12-2026 jam 10:30.

## Analisis foto otomatis (baru)

Sejak update ini, cuaca, cahaya, jalan, lingkungan, device, dan jam
tidak perlu lagi diketik manual — ditebak otomatis dari gambarnya
(`photo_analysis.py`, Pillow + numpy, tanpa model ML):

```bash
# Tanpa flag manual sama sekali:
python3 make_qr.py --image foto.jpg --output foto.qr.png
python3 verify_image.py --image foto.jpg --qr "..."
python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt --public-key public.pem
```

Yang ditebak: lighting (BRIGHT/DIM/DARK dari luminansi), weather
(CLR/CLD/DRK dari langit), road (piksel abu-abu di bawah), environment
(OUTDOOR kalau langit terdeteksi), device + jam (hanya dari EXIF).
Nilai yang diketik manual menang atas tebakan otomatis.

Aturan jujur: kalau tidak yakin, hasilnya `None` dan cek itu
dilewati — bukan ditebak asal. Jam AM vs PM tidak bisa dibedakan
dari gambar tanpa EXIF, jadi cek jam dilewati kalau tidak ada EXIF.
Test-nya ada di `test_photo_analysis.py` (5 test).

## Alur upload — pic jadi QR, dari QR ketahuan asli/palsu

Alurnya tiga langkah, tanpa mengetik isi QR manual:

1. **Buat QR dari gambar**
   ```bash
   python3 make_qr.py --image foto.jpg --output foto.qr.png
   # atau yang ditandatangani (V2):
   python3 sign_qr.py --image foto.jpg --output foto.qr.png --public-key public.pem
   ```
   Simpan QR itu bersama gambarnya. Isi QR-nya juga bisa disimpan
   sebagai `foto.qr.txt` supaya gampang dibaca mesin.

2. **Scan QR-nya, cek gambarnya**
   ```bash
   # V1 — scan file QR, cek gambar lokal:
   python3 verify_image.py --image foto.jpg --qr-image foto.qr.png

   # V2 — scan file QR, cek tanda tangan + hash + logis:
   python3 verify_signed.py --image foto.jpg --qr-image foto.qr.png \
       --public-key public.pem

   # Langsung dari URL tujuan (gambar + QR di-download, lalu dicek):
   python3 verify_signed.py --url https://contoh.com/foto.jpg \
       --qr-image https://contoh.com/foto.qr.png --public-key public.pem
   ```
   `--qr-image` menerima file lokal atau URL gambar QR; isinya
   dibaca pakai OpenCV (`qr_scan.py`), jadi tidak ada lagi ketik
   manual isi QR yang panjang. `--qr` / `--qr-file` tetap bisa
   dipakai kalau isi QR-nya sudah ada sebagai teks.

3. **Baca hasilnya**

   | Label | Arti | Kesimpulan |
   |---|---|---|
   | `CONSISTENT` | Semua field QR cocok dengan gambar | **ASLI / COCOK** |
   | `DATA_ANOMALY` | Ada field yang `null` / tidak cocok | **MERAGUKAN** — cek field yang tercantum |
   | `MALFORMED_FORMAT` | Jumlah field QR salah | **FORMAT QR SALAH** |

   `verify_image.py` keluar dengan kode 0 kalau cocok, 1 kalau tidak,
   jadi bisa dipakai sebagai gate di proses upload / CI.

   Untuk V2 (`verify_signed.py`), hasilnya lebih tegas:
   **ASLI / TERVERIFIKASI** (tanda tangan valid, isi cocok),
   **DIPALSUKAN** (gambar diubah atau QR diubah),
   **MERAGUKAN** (tanda tangan valid tapi metadata tidak cocok).

## Contoh palsu / tidak cocok

Ubah satu field saja, misalnya cuaca di QR jadi `DRK` (gelap) padahal
fotonya siang terang, atau warnanya diganti — hasilnya jadi
`DATA_ANOMALY`, dan field yang gagal tercantum sebagai `null`.

```bash
# Contoh: QR yang sama, tapi cuaca dipalsukan jadi DRK
python3 verify_image.py --image foto.jpg \
    --qr "RMX750|#947421|#AADEE0|#423B15|R0|DRK|07122026|1030" \
    --weather CLR --lighting BRIGHT --road false --tod DAY_AM
# -> MERAGUKAN / TIDAK COCOK, weather: null
```

## Batasan — baca ini dulu

Yang dicek di sini adalah **kecocokan logis** antara QR dan kondisi
foto, bukan bukti forensik bahwa foto itu asli:

- QR di format ini adalah teks biasa, tanpa tanda tangan digital.
  Orang yang tahu formatnya bisa membuat QR yang cocok dengan foto
  yang sudah diedit.
- Validator tidak mendeteksi manipulasi gambar, gambar sintetis,
  atau metadata yang dipalsukan.
- Gambar lukisan / gambar tanpa EXIF tidak punya device, tanggal,
  atau jam asli — nilai itu harus diisi manual sebagai contoh,
  dan hasilnya hanya sebatas kecocokan contoh tersebut.

Untuk bukti yang lebih kuat di versi berikutnya, yang dibutuhkan
adalah tanda tangan kriptografi atas payload QR + hash gambar,
bukan hanya kecocokan field.
