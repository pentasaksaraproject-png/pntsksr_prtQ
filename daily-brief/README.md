# Daily Brief Saham

Berita RSS (Antara, CNBC Indonesia) disaring per kode emiten, diringkas AI, dikirim ke Telegram tiap 30 menit (06.07-21.37 WIB, hari kerja). Hanya berita baru yang dikirim.

## Pengaturan (Settings > Secrets and variables > Actions)

| Jenis | Nama | Isi |
|---|---|---|
| Secret | `TELEGRAM_TOKEN` | Token dari @BotFather |
| Secret | `TELEGRAM_CHAT_ID` | Kirim pesan ke bot, lalu buka `https://api.telegram.org/bot<TOKEN>/getUpdates` dan lihat `chat.id` |
| Secret | `LLM_API_KEY` | API key dari console.groq.com |
| Variable (opsional) | `TICKERS` | Kosong = daftar di `tickers.txt` |
| Variable (opsional) | `LLM_MODEL`, `LLM_BASE_URL` | Ganti model/penyedia (format OpenAI) |

Uji: tab **Actions > Daily Brief > Run workflow**.

## Catatan
- Penyaringan mencocokkan kode atau nama lengkap emiten. Sebutan singkat (mis. "BCA") akan terlewat.
- AI hanya untuk 20 emiten teramai (`MAX_AI`), sisanya judul dan tautan.

## Memperbarui daftar saham
Unduh Daftar Saham terbaru, ganti nama jadi `saham.xlsx`, lalu unggah menimpa file lama.
- Hanya berita 24 jam terakhir. Berita akhir pekan yang lebih lama tidak dikirim.
- Jadwal GitHub Actions bisa terlambat. Di repo publik, jadwal dimatikan otomatis setelah 60 hari tanpa aktivitas.
- Kuota dan model API gratis sering berubah.
- Ringkasan AI bisa keliru. Cek tautan aslinya. Bukan saran investasi.
