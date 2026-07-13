<?php
// File opsional jika suatu saat ada bagian kecil yang ingin diakses dari PHP.
// Aplikasi utama LaundryCare berjalan lewat app.py menggunakan Flask.

$host = "localhost";
$user = "root";
$password = "";
$database = "laundrycare_db";

$koneksi = mysqli_connect($host, $user, $password, $database);

if (!$koneksi) {
    die("Koneksi database gagal: " . mysqli_connect_error());
}
?>
