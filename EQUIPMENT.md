# Equipment — Daftar Device

Sebelumnya semua device di-hardcode di `DEVICE_MAP` di dalam
`validator_qr.py` (10 device). HP atau kamera baru tidak dikenal,
dan menambah satu device berarti mengedit kode validator.

Sekarang daftar device hidup di `devices.json`, dikelola lewat
`equipment.py` / `register_device.py`. Validator, `make_qr`,
`sign_qr`, dan `photo_analysis` membaca daftar yang sama.

## Lihat device yang dikenali

```bash
python3 register_device.py --list
```

## Tambah device baru

```bash
python3 register_device.py --add GP8P --type MOBILE \
    --model "Google Pixel 8 Pro" --processor "Google Tensor G3" \
    --keywords "pixel 8 pro,google pixel 8 pro"
```

- `--add`: kode device, huruf/angka/dash, maks 12 karakter, mis. `GP8P`
- `--type`: `MOBILE` | `PC` | `CAMERA`
- `--model`: nama model yang tampil di hasil validasi
- `--processor`: prosesor / SoC (boleh kosong)
- `--keywords`: kata kunci EXIF, dipisah koma — dipakai untuk
  mencocokkan `camera_model` dari EXIF ke kode device ini.
  Kalau EXIF foto bilang "Google Pixel 8 Pro", device-nya dikenali
  sebagai `GP8P` tanpa perlu mengetik manual.
- `--force`: timpa device yang kodenya sudah ada

## Hapus device

```bash
python3 register_device.py --remove GP8P
```

Hanya device yang ada di `devices.json` yang bisa dihapus;
10 device bawaan di `validator_qr.py` tidak bisa dihapus dari sini.

## Device yang sudah ada di devices.json

| Kode | Tipe | Model |
|---|---|---|
| `GP8P` | MOBILE | Google Pixel 8 Pro |
| `IPH16PM` | MOBILE | iPhone 16 Pro Max |
| `EOSR5` | CAMERA | Canon EOS R5 |
| `A7IV` | CAMERA | Sony Alpha 7 IV |

Ditambah 10 device bawaan: `RMX750`, `SM-A546`, `SM-S928`,
`IPH15PM`, `RN13P`, `I5-12400F`, `I7-13700K`, `R5-5600`,
`R7-7800X3D`, `M3-PRO`.

## Cara kerja

1. `validator_qr.py` memuat `devices.json` saat di-import dan
   menggabungkannya ke `DEVICE_MAP` (devices.json menang kalau
   kodenya sama).
2. `equipment.py` menyediakan `load_devices()`,
   `find_device_by_exif()`, `register_device()`, `remove_device()`,
   dan `list_devices()` — dipakai `photo_analysis.py` untuk
   menebak device dari EXIF.
3. `devices.json` adalah data, bukan kode — jadi menambah device
   tidak butuh mengubah validator, dan tidak butuh rilis versi baru.

## Batasan

- EXIF `camera_model` harus mengandung salah satu keyword supaya
  device dikenali otomatis; kalau tidak cocok, device harus
  diisi manual (`--device`).
- Kode device yang sama di `devices.json` menimpa device bawaan —
  hati-hati menimpa kode yang sudah ada.
- Registry ini membuktikan device yang diklaim ada di daftar,
  bukan membuktikan foto itu benar-benar diambil device tersebut —
  itu tugas EXIF + tanda tangan V2.
