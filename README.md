# RogueCast — Ecosystem Live Studio

Studio streaming browser untuk [RoguePond](https://rogue-dev-studio.github.io/ecosystem-simulator/) dari [rogue-dev-studio/ecosystem-simulator](https://github.com/rogue-dev-studio/ecosystem-simulator). Frontend statis, tanpa build, siap GitHub Pages.

## Arsitektur

```text
RoguePond GitHub Pages → Tab broadcast scene (stage.html)
                      → Browser MediaRecorder (WebM)
                      → WSS → Python relay + FFmpeg (H.264 / AAC)
                      → RTMPS → YouTube Live
```

GitHub Pages hanya menyajikan HTML/CSS/JS; bukan server encoder. Relay wajib berjalan di VPS atau komputer untuk jalur browser tanpa OBS. Web ini tidak mengirim langsung ke YouTube melalui RTMP dan tidak mengklaim publikasi Live sebelum dikonfirmasi di YouTube Studio.

Jalur alternatif: langsung gunakan URL broadcast scene sebagai Browser Source atau Window Capture di OBS, tanpa relay. Browser pengguna harus tetap terbuka, izin capture tetap aktif dan sumber harus dirender. Untuk streaming 24/7 saat komputer mati, diperlukan lingkungan render browser + encoder yang selalu berjalan di server; paket ini belum menyediakan runner headless otomatis tersebut.

## 1. Deploy dashboard GitHub Pages

1. Buat repositori baru di GitHub, misalnya `rogue-dev-studio/roguecast` (jangan menimpa repositori simulator).
2. Ekstrak ZIP. Upload `index.html`, `stage.html`, `assets/`, `.nojekyll`, `.gitignore`, dan `README.md` ke root repo.
3. Settings → Pages → Build and deployment → Deploy from a branch → `main` → `/(root)` → Save.
4. Buka URL hasil deployment. Contoh jika repo bernama roguecast:
   `https://rogue-dev-studio.github.io/roguecast/`.
5. Jangan upload `relay/.env`, stream key, atau token. Folder relay dan tests cukup disimpan terpisah; keduanya tidak perlu dipublikasikan oleh Pages.

URL sumber default: `https://rogue-dev-studio.github.io/ecosystem-simulator/`. Bisa diganti pada dashboard. Jika iframe tidak memperoleh izin dari situs sumber, buka simulator langsung, kemudian capture tab tersebut.

## 2. Relay online: VPS + Docker Compose (tanpa OBS)

Prasyarat: VPS Linux dengan Docker Engine dan Docker Compose, domain/subdomain yang DNS A/AAAA-nya mengarah ke VPS, serta firewall TCP 80/443 terbuka. FFmpeg melakukan transcoding CPU; mulai dengan 720p30 pada VPS kecil, lalu pantau CPU/memori/bandwidth. 1080p dan 60fps tidak dijamin pada VPS 2 vCPU.

Salin folder `relay/` ke VPS, lalu:

```bash
cd relay
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Edit `.env`:

```dotenv
RELAY_DOMAIN=relay.domain-anda.com
RELAY_TOKEN=GANTI_DENGAN_TOKEN_ACAK_YANG_BARU_DIBUAT
ALLOWED_ORIGINS=https://rogue-dev-studio.github.io
```

Gunakan origin situs yang sebenarnya (skema + host saja, **tanpa** path repo atau garis miring terakhir). Jangan gunakan wildcard.

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f relay
```

Caddy memperoleh sertifikat HTTPS otomatis jika DNS dan port 80/443 benar. Browser akan terhubung ke relay:
`wss://relay.domain-anda.com/live`.

Di dashboard isi **Alamat relay**, **Token relay** (nilai `RELAY_TOKEN`), dan **YouTube stream key** dari Live Control Room. Token dan key tidak disimpan localStorage, tetapi tetap dikirim dalam koneksi WSS ke server encoder yang Anda kelola. Admin VPS dapat mengakses proses encoder; gunakan VPS tepercaya. Jangan pernah memasukkan key atau token pada URL, repo, log, atau chat. Relay hanya satu stream pada satu waktu dan tidak menerima tujuan RTMP sewenang-wenang; tujuan ditetapkan ke YouTube RTMPS.

## 3. Mulai streaming

1. Pastikan channel Anda sudah memiliki akses YouTube Live. Buka [YouTube Studio](https://studio.youtube.com/) → Go Live → Stream (encoder).
2. Buat judul, deskripsi, kategori, privasi (uji coba dengan Unlisted), lalu ambil stream key.
3. Pada RogueCast, pilih pengaturan resolusi, FPS dan bitrate. Untuk uji pertama, gunakan 720p, 30FPS, 3000 kbps.
4. Klik **Buka broadcast scene**. Tab baru berisi simulator dan overlay opsional nama siaran + jam lokal (`DD-MM-YYYY HH:mm:ss`). Atur kamera, kualitas WebGL, pakan otomatis, serta waktu simulasi dari RoguePond.
5. Kembali ke studio dan klik **Pilih tab untuk capture**. Pilih tab broadcast scene, bukan dashboard. Jika ingin audio tab, centang Share tab audio pada dialog browser (jika tersedia).
6. Pastikan preview capture terlihat. Lengkapi relay URL, token relay dan stream key; klik **Mulai stream**. Jangan tutup tab simulator, tab studio atau browser. Hindari mengunci/sleep perangkat. Browser dapat membatasi animasi tab latar belakang, jadi pantau scene dan preview.
7. Buka YouTube Studio untuk memeriksa video masuk. Klik Go Live jika YouTube belum otomatis memulai siaran.
8. Klik **Hentikan stream** dan akhiri siaran di YouTube Studio apabila diperlukan. Hentikan capture untuk menutup berbagi layar.

Status “Mengirim video” berarti browser dan relay mengirim data, **bukan** jaminan siaran publik sedang aktif. Data bitrate pada dashboard adalah lalu-lintas browser → relay, bukan statistik endpoint YouTube. YouTube Studio adalah sumber status live yang otoritatif.

### OBS (tanpa VPS maupun relay)

1. Klik **Salin URL untuk OBS**.
2. OBS → Sources → Browser → URL tersebut; pilih Width 1920, Height 1080 (atau 1280×720). Alternatif: Window Capture pada Chrome/Edge yang menampilkan simulator.
3. Settings → Stream → YouTube (RTMPS), isi key di OBS.
4. Klik Start Streaming. Pastikan browser source OBS mendukung WebGL2/hardware acceleration; bila tidak, gunakan Window Capture.
5. Konfirmasi preview dan status di YouTube Studio.

Jika broadcast scene gagal tampil karena iframe atau WebGL, gunakan Window Capture pada tab simulator asli.

## 4. Menjalankan lokal tanpa Docker

Terminal pertama, dari root paket:

```bash
python -m http.server 8080 --bind 127.0.0.1
```

Terminal kedua (Python 3.11/3.12, FFmpeg dengan libx264 dan AAC terpasang pada PATH):

```bash
cd relay
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export RELAY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ALLOWED_ORIGINS="http://localhost:8080,http://127.0.0.1:8080"
echo "$RELAY_TOKEN"
python relay.py
```

Pada Windows PowerShell, aktifkan dengan `.venv\Scripts\Activate.ps1` dan gunakan `$env:RELAY_TOKEN = "TOKEN_ACAK"`, `$env:ALLOWED_ORIGINS = "http://localhost:8080,http://127.0.0.1:8080"`.

Buka `http://localhost:8080/` di Chrome atau Edge desktop dan masukkan relay URL `ws://127.0.0.1:8765/live`. Jangan buka frontend lewat `file://`. Halaman GitHub Pages HTTPS membutuhkan relay WSS.

## 5. Troubleshooting

- *Capture tidak tersedia*: gunakan Chrome/Edge desktop serta HTTPS atau localhost, lalu izinkan screen sharing. Perangkat mobile umumnya tidak mendukung capture tab ini.
- *Koneksi relay gagal*: cek WSS, status Caddy, DNS, firewall, token, dan origin. Relay mendengarkan path `/live`.
- *FFmpeg berhenti*: periksa key YouTube, bandwidth upload VPS, CPU, dan akses RTMPS keluar. Karena key rahasia tidak ditulis di log, pesan error server bersifat umum.
- *Preview simulator kosong*: gunakan tab simulator langsung. Cek WebGL2, akses URL dan pengaturan hardware acceleration.
- *YouTube tidak menerima audio*: pilih audio tab saat capture jika tersedia. Jika tidak, relay menyisipkan track AAC diam.
- *Video tersendat*: ubah simulator ke kualitas ringan, gunakan 720p30 dan bitrate lebih rendah. Hentikan stream/capture sebelum mengubah preset. Tidak ada auto-reconnect untuk menjamin WebM dimulai dari header yang valid; jika terputus klik Mulai stream lagi.
- *Jam berbeda*: jam berasal dari zona waktu perangkat yang merender scene, bukan zona waktu VPS.

## 6. Pengujian

```bash
node --check assets/app.js
node --check assets/stage.js
node tests/test_frontend.cjs
python -m pip install -r relay/requirements.txt
python tests/test_relay.py
```

Pengujian frontend menggunakan DOM/media mock (bukan browser nyata). Test relay mengirim video WebM sintetis melalui WebSocket secara lokal dan menggunakan FFmpeg nyata, lalu memeriksa keluaran FLV H.264/AAC dengan ffprobe; ada pengujian token, origin, single-stream lock dan pengaturan video. Pengujian relay menggunakan output lokal sementara, bukan YouTube, dan tidak membutuhkan stream key sungguhan.

Catatan rilis: browser visual, tab capture sungguhan, akses iframe eksternal, sertifikat Caddy di VPS, dan streaming ke channel YouTube belum diverifikasi end-to-end pada rilis ini.

## Struktur

```text
index.html                 Dashboard streaming
stage.html                 Scene bersih untuk capture/OBS
assets/                    CSS, JavaScript, ikon
relay/                     Python WebSocket + FFmpeg, Docker, Caddy
tests/                     Pengujian frontend & relay
.nojekyll                  Hosting statis GitHub Pages
README.md                  Panduan
```
