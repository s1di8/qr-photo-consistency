# QR V2 — Ditandatangani (Ed25519)

V1 hanya teks biasa: siapa pun yang tahu formatnya bisa membuat QR
yang cocok dengan foto yang sudah diedit AI. V2 menutup celah itu
dengan tanda tangan digital.

## Cara kerja

Saat gambar dibuat / diupload:

1. Hitung `SHA-256` dari file gambar — sidik jari gambar itu.
   Gambar diubah 1 piksel saja, hash-nya berubah total.
2. Bangun payload V1 seperti biasa (device, warna, cuaca, tanggal, jam).
3. Tandatangani `"<payload V1>|<sha256>"` dengan kunci pribadi Ed25519.
4. Simpan semuanya di QR:

```
V2|<payload V1>|<sha256 gambar>|<tanda tangan base64url>
```

Saat gambar dicek (`verify_signed.py`):

1. Format V2 benar?
2. Hash gambar sekarang sama dengan hash di QR?
3. Tanda tangan valid dengan kunci publik?
4. Metadata V1 cocok secara logis dengan foto?

Hanya kalau keempatnya lolos, hasilnya **ASLI / TERVERIFIKASI**.

## Cara pakai

```bash
pip install cryptography qrcode pillow

# 1. Buat kunci (sekali saja)
python3 sign_qr.py --gen-keys
# -> private.pem (PRIBADI, jangan dibagikan / di-commit)
# -> public.pem  (boleh dibagikan, ini yang dipakai verifikasi)

# 2. Tandatangani gambar
python3 sign_qr.py --image foto.jpg --device RMX750 \
    --date 07122026 --time 1030 --weather CLR --road false \
    --private-key private.pem --output qr-v2.png --qr-file qr-v2.txt

# 3. Verifikasi saat diupload
python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt \
    --public-key public.pem --weather CLR --lighting BRIGHT \
    --road false --tod DAY_AM --env OUTDOOR
```

## Hasil verifikasi

| Hasil | Arti |
|---|---|
| `ASLI / TERVERIFIKASI` | Hash cocok, tanda tangan valid, metadata cocok |
| `DIPALSUKAN` | Hash beda (gambar diubah) atau tanda tangan tidak valid (QR diubah) |
| `MERAGUKAN` | Tanda tangan valid, tapi metadata tidak cocok dengan foto |
| `FORMAT QR SALAH` | Bukan format V2 |

`verify_signed.py` keluar kode 0 hanya kalau ASLI, 1 kalau tidak.

## Contoh yang sudah dites

Gambar panen padi, QR V2 dibuat dan diverifikasi:

- Gambar + QR asli: **ASLI / TERVERIFIKASI**
- Gambar diedit (1 piksel diubah, lalu disimpan ulang): **DIPALSUKAN** — hash tidak cocok
- QR diubah (cuaca `CLR` jadi `DRK`): **DIPALSUKAN** — tanda tangan tidak valid

## Batasan — baca ini dulu

- Tanda tangan membuktikan **asal** (yang menandatangani memegang
  kunci pribadi) dan **keutuhan** (gambar tidak berubah sejak
  ditandatangani). Tanda tangan tidak membuktikan isi foto itu
  kejadian nyata di dunia — kalau yang memegang kunci pribadi
  menandatangani gambar AI, hasilnya tetap "terverifikasi" sebagai
  gambar dari penanda itu. Kepercayaan ada di siapa yang memegang
  kunci, idealnya perangkat / kamera yang mengambil foto, bukan
  sembarang orang.
- Kunci pribadi yang bocor = semua gambar bisa dipalsukan atas nama
  penanda itu. Simpan kunci pribadi di luar repo, jangan pernah
  di-commit. File `.gitignore` di repo ini sudah mengecualikan
  `private.pem`.
- QR V2 lebih panjang dari V1 (hash 64 karakter + tanda tangan
  88 karakter), jadi QR-nya lebih rapat — tetap bisa di-scan,
  tapi butuh ukuran cetak yang cukup.
