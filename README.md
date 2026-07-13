# LaundryCare

LaundryCare adalah sistem CRUD internal untuk operasional usaha laundry. Aplikasi ini memakai Python Flask sebagai backend, MySQL sebagai database, session login untuk owner/admin, audit trail aktivitas admin, laporan, export, dan halaman publik cek status invoice.

## Akun Awal

- Role: Owner
- Username: `owner`
- Password: `owner123`

Akun admin tidak disediakan dari seed. Admin harus dibuat oleh owner dari menu **Kelola Admin**.

## Struktur Folder

```text
laundrycare/
  app.py
  database.sql
  koneksi.php
  requirements.txt
  README.md
  static/
    style.css
    script.js
  templates/
    login.html
    dashboard_admin.html
    dashboard_owner.html
    kelola_admin.html
    pelanggan.html
    transaksi.html
    layanan.html
    log_aktivitas.html
    laporan.html
    cek_status.html
    invoice.html
```

## Cara Menjalankan

1. Buka XAMPP Control Panel.
2. Start **Apache** dan **MySQL**.
3. Buka phpMyAdmin di browser: `http://localhost/phpmyadmin`.
4. Pilih tab **Import**.
5. Pilih file `database.sql` dari folder `laundrycare`.
6. Klik **Go/Kirim** sampai database `laundrycare_db` berhasil dibuat.
7. Buka terminal di folder `laundrycare`.
8. Install dependency Python:

```bash
pip install -r requirements.txt
```

9. Jalankan Flask:

```bash
python app.py
```

10. Buka website:

```text
http://127.0.0.1:5000/login.html
```

11. Login sebagai owner dengan `owner / owner123`.
12. Buat akun admin dari menu **Kelola Admin**.
13. Logout, lalu login sebagai admin untuk mencoba dashboard admin.

## Jika Password MySQL Bukan Kosong

Default aplikasi mengikuti XAMPP standar: user `root`, password kosong, database `laundrycare_db`.

Kalau MySQL kamu memakai password, set environment variable sebelum menjalankan aplikasi.

PowerShell:

```powershell
$env:LAUNDRYCARE_DB_PASSWORD="password_mysql_kamu"
python app.py
```

Command Prompt:

```bat
set LAUNDRYCARE_DB_PASSWORD=password_mysql_kamu
python app.py
```

## Fitur Utama

- Login owner dan admin dengan session.
- Password owner/admin disimpan dalam bentuk hash PBKDF2.
- Admin nonaktif tidak bisa login.
- Owner dapat tambah, edit, nonaktifkan, hapus, dan generate akun admin.
- CRUD pelanggan dengan pencarian agar tidak input dobel.
- CRUD transaksi dengan invoice unik dan perhitungan total otomatis.
- Urutan status cucian: Diterima, Dicuci, Dikeringkan, Disetrika/Dilipat, Siap Diambil, Selesai/Diambil.
- Riwayat perubahan status tersimpan di database.
- Struk invoice bisa dicetak dari halaman invoice.
- Audit trail otomatis untuk aktivitas admin.
- Dashboard owner berisi log real-time, performa admin, ranking admin, dan pendapatan.
- Owner mengatur layanan dan harga.
- Laporan keuangan dengan filter tanggal/admin, grafik sederhana, export PDF, dan export CSV yang bisa dibuka di Excel.
- Halaman publik `cek_status.html` untuk pelanggan mengecek status invoice tanpa login.
- Reminder cucian yang sudah siap diambil lebih dari 7 hari.
- Notifikasi WhatsApp/email dicatat otomatis ke tabel `tb_notifikasi` saat status menjadi **Siap Diambil**.
- Session otomatis logout setelah tidak aktif sesuai konfigurasi.

## Catatan Notifikasi

Fitur notifikasi WhatsApp/email sudah otomatis membuat antrean notifikasi di tabel `tb_notifikasi`. Untuk benar-benar mengirim pesan ke WhatsApp atau email, hubungkan tabel ini dengan layanan pihak ketiga seperti WhatsApp Business API, SMTP, atau provider email lain.
