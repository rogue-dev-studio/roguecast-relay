# RogueCast v2.0 — Render Cloud Browser Runner

Versi 2 menjalankan **RoguePond, Chromium, Xvfb dan FFmpeg di server**, bukan melakukan capture tab pada komputer Anda. Dashboard GitHub Pages hanya mengendalikan API dan menampilkan tangkapan preview aktual.

> **Penting:** Render Free (0,1 CPU / 512 MB) kemungkinan tidak cukup untuk menjalankan WebGL2 dan encoder. Uji API dahulu, lalu preset 360p15. Paket gratis bisa sleep setelah 15 menit tanpa trafik masuk, meskipun encoder mengirim video keluar. Jangan mengandalkan Free untuk siaran 24/7. Pakai compute yang sesuai dan perhitungkan biaya transfer data. Tidak ada mekanisme bypass sleep pada proyek ini.

## Isi paket

```text
dashboard/
├── index.html
├── .nojekyll
└── assets/
relay/
├── Dockerfile
├── api.py
├── runner.py
├── requirements.txt
├── .dockerignore
└── .env.example
tests/
README.md
```

Versi v1.0 masih dapat dipakai sebagai jalur capture komputer yang terpisah. **v2 tidak kompatibel dengan alamat WebSocket /live v1**; v2 menggunakan HTTPS API. Simpan backup repository v1 sebelum update.

## A. Upgrade repository backend yang sudah Anda buat

1. Buka repository `roguecast-relay` di GitHub.
2. Struktur repository Anda sebelumnya adalah `roguecast-relay/relay/Dockerfile`.
3. Ganti file Dockerfile dan requirements.txt dalam folder `relay/`, serta tambahkan `api.py`, `runner.py`, dan `.dockerignore` dari paket v2. File relay.py, Caddyfile dan compose.yaml v1 tidak dibutuhkan v2, boleh dihapus dari branch baru setelah backup.
4. Jangan upload file `.env` atau stream key. `.env.example` hanya berisi contoh.
5. Commit dan push. Repository backend tidak perlu Github Pages.

## B. Atur service Render

Buka service yang sudah dipakai sebelumnya pada dashboard Render. Gunakan Settings:

| Setting | Value |
|---|---|
| Service Type | Web Service |
| Runtime / Language | Docker |
| Branch | main (atau branch v2) |
| Root Directory | relay |
| Dockerfile Path | ./Dockerfile |
| Docker Build Context | . |
| Docker Command | Kosongkan (gunakan CMD Dockerfile) |
| Health Check Path | /health |
| Instance Count | 1 |

Jika sebelumnya instance free, Anda dapat mencoba apakah API dapat di-deploy terlebih dahulu. Tidak perlu mengganti URL service atau membuat service baru.

Environment variables:

| Key | Value |
|---|---|
| RELAY_TOKEN | Token rahasia yang sudah dibuat sebelumnya (16–200 karakter) |
| ALLOWED_ORIGINS | https://rogue-dev-studio.github.io |
| YOUTUBE_STREAM_KEY | Stream key dari YouTube Studio, rahasiakan |
| DEFAULT_PRESET | 360p15 (uji awal) |
| AUTO_START | false |
| TZ | Asia/Jakarta |
| PROFILE_DIR | /data/browser |

Origin hanya skema + hostname, tanpa path repo dan tanpa garis miring akhir. Jika domain GitHub Pages berbeda, isi origin yang sesuai. Anda dapat memakai beberapa origin eksplisit dipisahkan koma untuk pengujian lokal.

`PORT` disediakan oleh Render (umumnya 10000) dan dibaca oleh API. `RELAY_PORT` / `RELAY_HOST` v1 boleh dibiarkan atau dihapus; v2 tidak menggunakannya.

Simpan Environment Variables dan lakukan Manual Deploy → Deploy latest commit. Build Chromium bisa memakan waktu beberapa menit.

Tes dari browser:

```text
https://NAMA-SERVICE.onrender.com/health
```

Jika sehat, hasilnya JSON:

```json
{"service":"roguecast-cloud","version":"2.0.0","ok":true}
```

Health endpoint hanya menguji kesiapan API, **bukan** keberhasilan WebGL, FFmpeg atau streaming.

## C. Upgrade dashboard GitHub Pages

1. Buka repo `roguecast` tempat dashboard v1 berada.
2. Upload semua isi folder `dashboard/` ke root repo (index.html, assets/, .nojekyll). **Jangan** menaruh folder dashboard sebagai subfolder karena GitHub Pages memakai root.
3. Settings → Pages → Deploy from a branch → main → /(root).
4. Buka URL dashboard Anda; lakukan refresh penuh jika versi lama masih tersimpan.
5. Isi URL Render dengan skema HTTPS, **tanpa** path /live. Contoh `https://roguecast-relay.onrender.com`.
6. Masukkan `RELAY_TOKEN` yang sama dengan Render dan klik Hubungkan.

Dashboard menyimpan hanya alamat backend di localStorage. Token di memori halaman sampai Anda memutus koneksi atau menutup halaman. Stream key hanya dibaca backend dari environment; tidak dikirim kembali di respons API. Gunakan token kuat; jangan bagikan token, stream key, atau log yang berisi kredensial. Akses admin hosting dapat melihat environment/proses encoder, jadi gunakan akun cloud tepercaya.

## D. Cara menjalankan cloud streaming

1. Buka YouTube Studio → Go Live → Buat stream menggunakan encoder. Uji dengan Unlisted.
2. Pastikan token terhubung dan status stream key terpasang (green).
3. Pilih 360p15 sebagai tes awal.
4. Klik **Siapkan simulator cloud**. Server menjalankan Xvfb, Chromium, membuka URL RoguePond dan memeriksa canvas + WebGL2.
5. Tunggu status Preview aktif. Frame aktual tampil jika browser sehat. Aktifkan Kontrol scene untuk klik, drag, atau scroll pada frame. Jika UI simulator menyediakan opsi kualitas rendah atau kamera fullscreen, pilih lewat preview.
6. Klik **Mulai stream ke YouTube**. FFmpeg mengambil layar virtual, mengirim H.264 + AAC diam menggunakan RTMPS ke YouTube. Status Mengirim video berarti encoder memiliki progres; bukan jaminan channel sudah live. Konfirmasi di YouTube Studio, klik Go Live jika diperlukan.
7. Setelah berhasil, dashboard dapat ditutup tanpa mengirim stop. Komputer pribadi tidak lagi diperlukan **selama backend cloud terus berjalan**.
8. Hentikan encoder dengan tetap membiarkan preview atau klik Stop seluruh runner untuk menutup browser/encoder dan membebaskan resource.

Remote preview adalah tangkapan JPEG berkala, bukan video smooth. Matikan preview otomatis jika tidak dibutuhkan untuk mengurangi beban CPU/bandwidth. Preview dapat dibuka kembali sesudah dashboard terputus. Render bisa mengganti/restart instance sewaktu-waktu.

## E. Auto-reconnect dan persistence

- FFmpeg dicoba ulang saat exit atau tidak mencapai progres, dengan jeda bertahap hingga 60 detik.
- Browser/Xvfb dibuat ulang jika crash atau halaman gagal dibuka.
- `AUTO_START=false` aman untuk pengujian. Jika Anda ingin backend **otomatis memulai siaran pada setiap start/redeploy**, ubah `AUTO_START=true` setelah memverifikasi key dan resource. Ini bisa menimbulkan biaya dan memulai pengiriman tanpa menekan tombol dashboard; gunakan hanya jika Anda memang menginginkan perilaku ini.
- File profil Chromium menggunakan `PROFILE_DIR`. Render Free bersifat ephemeral; data localStorage dapat hilang saat spin-down/redeploy. Untuk menyimpan data antar restart, gunakan paid persistent disk di /data (pastikan writable bagi UID 10001) atau backup manual dari simulator.
- Jam pada server memakai TZ Asia/Jakarta.
- Tidak ada auto-start eksternal, keepalive palsu, atau bypass kebijakan free instance.

## F. Estimasi awal data keluar ke YouTube

Perhitungan teoretis: (video bitrate + audio 96 kbps) × 3600 / 8. Belum termasuk overhead jaringan dan preview. Penggunaan nyata tergantung encoder dan bandwidth.

| Preset | Video | Per jam (aproksimasi) | 30 hari × 24 jam |
|---|---:|---:|---:|
| 360p15 | 700 kbps | 0.36 GB | 258 GB |
| 480p24 | 1200 kbps | 0.58 GB | 420 GB |
| 720p30 | 3000 kbps | 1.39 GB | 1003 GB |
| 1080p30 | 6000 kbps | 2.74 GB | 1975 GB |

Periksa billing/bandwidth Render sebelum siaran panjang. Paket free kemungkinan tidak bisa menjalankan Chromium dan FFmpeg dalam resource 512 MB; tidak ada jaminan resolusi tertentu pada paket berbayar sebelum benchmark.

Dokumentasi:
- https://render.com/docs/free
- https://render.com/docs/compute-plans
- https://render.com/docs/disks
- https://render.com/docs/health-checks
- https://render.com/pricing

## G. Troubleshooting

- /health berfungsi, dashboard tidak dapat koneksi: pastikan alamat HTTPS tanpa /live, token sama, origin valid, dan backend versi 2.0.0.
- Render gagal build: cek log Docker, root directory dan path; Chromium membutuhkan download browser dan dependency sistem. Build package belum dijalankan pada Render oleh pembuat paket.
- Render restart / OOM: kemungkinan memori/CPU tidak mencukupi. Uji preset 360p15, hentikan runner, atau gunakan compute lebih besar. Preset mengubah ukuran virtual display tetapi tidak menjamin simulator mengurangi detail 3D.
- Canvas/WebGL gagal: software rendering cloud mungkin tidak mendukung workload. Pastikan sumber dapat diakses dan gunakan hardware/GPU bila perlu.
- FPS rendah atau speed <1.0x: encoding tidak realtime. Turunkan preset dan kualitas visual, atau tambah compute.
- Encoder mengulang reconnect: cek YouTube stream key, koneksi RTMPS keluar, limit bandwidth, dan CPU. Log sengaja tidak memuat argumen FFmpeg yang mengandung secret.
- Preview lambat: matikan polling JPEG sementara, kontrol scene tidak tersedia saat belum siap.

## H. Pengujian

```bash
node --check dashboard/assets/app.js
node tests/test_dashboard.cjs
python -m pip install -r relay/requirements.txt httpx
python tests/test_api.py
```

Pengujian API menggunakan runner tersimulasi dan memastikan auth, CORS, input validation, lifecycle dan kode respons. Pengujian supervisor menggunakan mock proses/browser. Pengujian codec menggunakan FFmpeg sungguhan dengan video sintetis (bukan Xvfb) dan ffprobe memverifikasi H.264/AAC. Pengujian dashboard menggunakan mock DOM/fetch. Build Docker/Xvfb, rendering WebGL aktual dan streaming YouTube belum diuji end-to-end dalam lingkungan pengerjaan ini. Uji terlebih dahulu di Render sebelum mengandalkan siaran otomatis.
