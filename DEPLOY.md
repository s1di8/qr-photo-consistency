# Deploy — Demo + API + PWA (Modal)

Laporan deploy 10 Desember 2026. Demo, JSON API, dan PWA sudah online
dan sudah dites langsung.

## URL live

- Demo (UI desktop): https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/
- PWA (mobile, bisa di-install di Android): https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/pwa
- API: `GET /api/health`, `POST /api/sign`, `POST /api/verify`

## Hosting

- **Modal**, workspace `hormanehdeui`, paket Starter — **gratis, tanpa kartu**.
  Hanya $1 dari kredit $30/bln yang kebuka tanpa kartu; sisanya $29 kekunci
  dan baru kebuka kalau daftar kartu (tidak dilakukan — aturan: jangan
  pernah bayar). Kalau kredit $1 habis, workload berhenti sendiri,
  tidak ada tagihan diam-diam.
- 1 kontainer max, RAM 2 GiB, 1 CPU, scale-to-zero kalau sepi. Perkiraan
  biaya: ~$0,063/jam kontainer aktif, jadi $1 ≈ 16 jam aktif/bulan —
  cukup untuk demo ringan.
- Model AI di-bake ke image saat build (`warmup_models.py`), jadi
  cold start hanya load model ke RAM (~13–26 detik di tes), bukan
  download ~670 MB.

## Cara deploy ulang

Source deploy ada di `~/workspace/qr-modal/` (di luar repo ini — lihat
catatan di bawah):

```bash
cd ~/workspace/qr-modal
~/.venv-qr/bin/python -u -m modal deploy modal_app.py
```

Syarat CLI: `pip install 'modal[api-proxy-support]'` (dukungan proxy),
PATH memuat `~/.venv-qr/bin`, dan `modal setup` sekali (token tersimpan
di `~/.modal.toml`). Perhatian: Modal melarang build step sesudah
`add_local_dir` — pakai `copy=True` supaya warmup tetap jalan.

## Yang dites (10 Des 2026)

- `GET /health` dan `GET /api/health` → 200.
- `POST /api/sign` foto jalan Bogor (narzo 50 5G) → **REAL • REAL PHOTO
  (100%)**, device RMX3571 cocok, waktu foto 09 Des 2026 17:15.
- `POST /api/verify` foto + `qr_text` hasil sign → **REAL • REAL PHOTO
  (100%)**, signature valid, SHA-256 cocok.
- Demo browser langsung (upload foto di UI, tombol "Buat QR & cek") →
  hasil sama, tampil cepat.
- PWA: `GET /pwa` 200, `manifest.json` valid (standalone, 2 ikon),
  `sw.js` 200, ikon 192/512 200, sign ulang live → REAL 100%.
- Akun Modal dibuat user sendiri via Google (hormanehdeui@gmail.com).
  Tidak ada akun GitHub baru — GitHub tetap `s1di8` saja.

## Yang belum beres / diketahui

- Halaman hasil `/sign` versi desktop menampilkan isi QR sebagai teks
  saja — gambar QR (PNG) tidak kelihatan di pengecekan browser
  10 Des 2026. Perlu dicek (PWA tidak kena: QR tampil dari base64).
- Foto cafe-man AI masih lolos sebagai REAL PHOTO (98%) — miss
  detektor masih terbuka sejak V2.5.
- Fixture JPEG/PNG belum ada di GitHub (connector menolak file biner) —
  fresh clone gagal di tes QR-scan sampai di-upload manual.
- File deploy (`modal_app.py`, PWA, `MODAL.md`) **tidak** ada di repo
  ini: kode API sempat dihapus dari repo publik 10 Des 2026 atas
  permintaan pemilik ("biar aman", API lokal saja). Kalau mau
  deploy dari repo, file-file itu harus diputuskan dulu mau di-push
  atau tetap lokal.

## Berikutnya

- Cek bug dulu (sesuai rencana), lalu V4 — ruang lingkup V4 belum
  ditentukan.
