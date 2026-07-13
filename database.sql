-- Database LaundryCare
-- Import file ini melalui phpMyAdmin/XAMPP, lalu jalankan aplikasi Flask.

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
SET time_zone = "+07:00";
SET NAMES utf8mb4;

DROP DATABASE IF EXISTS laundrycare_db;
CREATE DATABASE laundrycare_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE laundrycare_db;

CREATE TABLE tb_owner (
    id_owner INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    nama_lengkap VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE tb_admin (
    id_admin INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    nama_lengkap VARCHAR(100) NOT NULL,
    status_aktif TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE tb_pelanggan (
    id_pelanggan INT AUTO_INCREMENT PRIMARY KEY,
    nama VARCHAR(100) NOT NULL,
    no_hp VARCHAR(25) NOT NULL,
    email VARCHAR(120) NULL,
    alamat TEXT,
    catatan TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NULL,
    INDEX idx_pelanggan_nama (nama),
    INDEX idx_pelanggan_no_hp (no_hp),
    INDEX idx_pelanggan_email (email)
) ENGINE=InnoDB;

CREATE TABLE tb_layanan (
    id_layanan INT AUTO_INCREMENT PRIMARY KEY,
    nama_layanan VARCHAR(100) NOT NULL,
    harga DECIMAL(12,2) NOT NULL,
    satuan ENUM('kg','item') NOT NULL DEFAULT 'kg',
    estimasi_waktu VARCHAR(50) NOT NULL,
    status_aktif TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB;

CREATE TABLE tb_transaksi (
    id_transaksi INT AUTO_INCREMENT PRIMARY KEY,
    no_invoice VARCHAR(30) NOT NULL UNIQUE,
    id_pelanggan INT NOT NULL,
    id_layanan INT NOT NULL,
    id_admin INT NULL,
    berat_atau_qty DECIMAL(10,2) NOT NULL,
    total_harga DECIMAL(12,2) NOT NULL,
    status_cucian VARCHAR(40) NOT NULL DEFAULT 'Diterima',
    metode_bayar ENUM('Tunai','Transfer','QRIS') NOT NULL DEFAULT 'Tunai',
    status_bayar ENUM('Belum Lunas','Lunas') NOT NULL DEFAULT 'Belum Lunas',
    tanggal_masuk DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tanggal_selesai DATETIME NULL,
    CONSTRAINT fk_transaksi_pelanggan FOREIGN KEY (id_pelanggan) REFERENCES tb_pelanggan(id_pelanggan) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_transaksi_layanan FOREIGN KEY (id_layanan) REFERENCES tb_layanan(id_layanan) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_transaksi_admin FOREIGN KEY (id_admin) REFERENCES tb_admin(id_admin) ON UPDATE CASCADE ON DELETE SET NULL,
    INDEX idx_transaksi_invoice (no_invoice),
    INDEX idx_transaksi_status (status_cucian),
    INDEX idx_transaksi_tanggal (tanggal_masuk)
) ENGINE=InnoDB;

CREATE TABLE tb_status_history (
    id_history INT AUTO_INCREMENT PRIMARY KEY,
    id_transaksi INT NOT NULL,
    status_dari VARCHAR(40) NULL,
    status_ke VARCHAR(40) NOT NULL,
    diubah_oleh_admin INT NULL,
    waktu DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_history_transaksi FOREIGN KEY (id_transaksi) REFERENCES tb_transaksi(id_transaksi) ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_history_admin FOREIGN KEY (diubah_oleh_admin) REFERENCES tb_admin(id_admin) ON UPDATE CASCADE ON DELETE SET NULL,
    INDEX idx_history_transaksi (id_transaksi)
) ENGINE=InnoDB;

CREATE TABLE tb_log_aktivitas (
    id_log INT AUTO_INCREMENT PRIMARY KEY,
    id_admin INT NULL,
    aksi VARCHAR(80) NOT NULL,
    modul VARCHAR(80) NOT NULL,
    keterangan TEXT NOT NULL,
    waktu DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_read_owner TINYINT(1) NOT NULL DEFAULT 0,
    CONSTRAINT fk_log_admin FOREIGN KEY (id_admin) REFERENCES tb_admin(id_admin) ON UPDATE CASCADE ON DELETE SET NULL,
    INDEX idx_log_admin (id_admin),
    INDEX idx_log_waktu (waktu),
    INDEX idx_log_aksi (aksi)
) ENGINE=InnoDB;

CREATE TABLE tb_notifikasi (
    id_notifikasi INT AUTO_INCREMENT PRIMARY KEY,
    id_transaksi INT NOT NULL,
    jenis ENUM('WhatsApp','Email') NOT NULL DEFAULT 'WhatsApp',
    tujuan VARCHAR(120) NOT NULL,
    pesan TEXT NOT NULL,
    status_kirim ENUM('Tertunda','Terkirim','Gagal') NOT NULL DEFAULT 'Tertunda',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at DATETIME NULL,
    CONSTRAINT fk_notifikasi_transaksi FOREIGN KEY (id_transaksi) REFERENCES tb_transaksi(id_transaksi) ON UPDATE CASCADE ON DELETE CASCADE,
    INDEX idx_notifikasi_status (status_kirim)
) ENGINE=InnoDB;

INSERT INTO tb_owner (username, password, nama_lengkap) VALUES
('owner', 'pbkdf2_sha256$260000$laundrycare-owner-seed-2026$jekndA4v19orpMeqvcAZ47P3vLEF1Mr95xgOKgSr+8s=', 'Owner LaundryCare');

INSERT INTO tb_layanan (nama_layanan, harga, satuan, estimasi_waktu) VALUES
('Cuci Kering', 7000, 'kg', '1-2 hari'),
('Cuci Setrika', 10000, 'kg', '2 hari'),
('Dry Clean', 25000, 'item', '2-3 hari'),
('Setrika Saja', 6000, 'kg', '1 hari'),
('Bed Cover', 30000, 'item', '3 hari');

INSERT INTO tb_pelanggan (nama, no_hp, email, alamat, catatan) VALUES
('Budi Santoso', '081234567890', 'budi@example.com', 'Jl. Melati No. 12', 'Pakai deterjen lembut, pisahkan pakaian putih.'),
('Siti Aminah', '081298765432', 'siti@example.com', 'Jl. Kenanga No. 7', 'Hindari pewangi terlalu kuat.'),
('Raka Pratama', '085612345678', 'raka@example.com', 'Jl. Mawar No. 3', 'Kemeja kerja mudah luntur, cuci terpisah.');
