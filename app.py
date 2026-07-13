import base64
import csv
import hashlib
import io
import os
import re
import secrets
import textwrap
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

try:
    import mysql.connector
except ImportError:  # pragma: no cover - pesan ditampilkan saat aplikasi dijalankan
    mysql = None
else:
    mysql = mysql.connector


app = Flask(__name__)
app.secret_key = os.getenv("LAUNDRYCARE_SECRET_KEY", "laundrycare-dev-secret-change-me")
app.permanent_session_lifetime = timedelta(
    minutes=int(os.getenv("LAUNDRYCARE_SESSION_MINUTES", "30"))
)

DB_CONFIG = {
    "host": os.getenv("LAUNDRYCARE_DB_HOST", "localhost"),
    "user": os.getenv("LAUNDRYCARE_DB_USER", "root"),
    "password": os.getenv("LAUNDRYCARE_DB_PASSWORD", ""),
    "database": os.getenv("LAUNDRYCARE_DB_NAME", "laundrycare_db"),
    "port": int(os.getenv("LAUNDRYCARE_DB_PORT", "3306")),
    "charset": "utf8mb4",
    "use_unicode": True,
}

STATUS_FLOW = [
    "Diterima",
    "Dicuci",
    "Dikeringkan",
    "Disetrika/Dilipat",
    "Siap Diambil",
    "Selesai/Diambil",
]
PROCESS_STATUSES = STATUS_FLOW[:-2]
READY_STATUS = "Siap Diambil"
DONE_STATUS = "Selesai/Diambil"
PUBLIC_ENDPOINTS = {"login", "cek_status", "static"}


def get_db():
    if mysql is None:
        raise RuntimeError(
            "mysql-connector-python belum terpasang. Jalankan: pip install -r requirements.txt"
        )
    return mysql.connect(**DB_CONFIG)


def fetch_all(sql, params=None):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params or ())
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def fetch_one(sql, params=None):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params or ())
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def execute(sql, params=None, return_id=False):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(sql, params or ())
    conn.commit()
    last_id = cur.lastrowid
    cur.close()
    conn.close()
    return last_id if return_id else None


def hash_password(password, salt=None):
    salt = salt or secrets.token_urlsafe(18)
    iterations = 260000
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations
    )
    encoded = base64.b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${iterations}${salt}${encoded}"


def verify_password(stored_hash, password):
    try:
        algorithm, iterations, salt, encoded = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iterations),
        )
        expected = base64.b64encode(digest).decode("ascii")
        return secrets.compare_digest(expected, encoded)
    except (ValueError, TypeError):
        return False


def decimal_from_form(value, default="0"):
    try:
        return Decimal(str(value or default).replace(",", "."))
    except (InvalidOperation, ValueError):
        return Decimal(default)


def slug_username(name):
    cleaned = re.sub(r"[^a-z0-9]+", "", name.lower())
    return cleaned[:14] or f"admin{secrets.randbelow(999)}"


def generate_invoice():
    prefix = datetime.now().strftime("INV%Y%m%d")
    row = fetch_one(
        """
        SELECT no_invoice
        FROM tb_transaksi
        WHERE no_invoice LIKE %s
        ORDER BY no_invoice DESC
        LIMIT 1
        """,
        (f"{prefix}%",),
    )
    if row and row.get("no_invoice"):
        next_number = int(row["no_invoice"].replace(prefix, "") or 0) + 1
    else:
        next_number = 1
    return f"{prefix}{next_number:04d}"


def next_status(status):
    if status not in STATUS_FLOW:
        return None
    index = STATUS_FLOW.index(status)
    if index >= len(STATUS_FLOW) - 1:
        return None
    return STATUS_FLOW[index + 1]


def current_admin_id():
    if session.get("role") == "admin":
        return session.get("user_id")
    return None


def current_actor_name():
    return session.get("nama_lengkap") or session.get("username") or "Sistem"


def write_admin_log(aksi, modul, keterangan):
    admin_id = current_admin_id()
    if not admin_id:
        return
    execute(
        """
        INSERT INTO tb_log_aktivitas (id_admin, aksi, modul, keterangan, waktu)
        VALUES (%s, %s, %s, %s, NOW())
        """,
        (admin_id, aksi, modul, keterangan),
    )


def create_notification_if_ready(transaction_id):
    data = fetch_one(
        """
        SELECT t.no_invoice, p.nama, p.no_hp, p.email
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        WHERE t.id_transaksi = %s
        """,
        (transaction_id,),
    )
    if not data:
        return

    message = (
        f"Halo {data['nama']}, laundry Anda dengan invoice {data['no_invoice']} "
        "sudah siap diambil di LaundryCare."
    )
    if data.get("no_hp"):
        execute(
            """
            INSERT INTO tb_notifikasi (id_transaksi, jenis, tujuan, pesan)
            VALUES (%s, 'WhatsApp', %s, %s)
            """,
            (transaction_id, data["no_hp"], message),
        )
    if data.get("email"):
        execute(
            """
            INSERT INTO tb_notifikasi (id_transaksi, jenis, tujuan, pesan)
            VALUES (%s, 'Email', %s, %s)
            """,
            (transaction_id, data["email"], message),
        )


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("login"))
        if session.get("role") != "owner":
            flash("Halaman ini hanya untuk owner.", "danger")
            return redirect(url_for("dashboard_admin"))
        return view(*args, **kwargs)

    return wrapped


def admin_or_owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("login"))
        if session.get("role") not in {"admin", "owner"}:
            flash("Akses tidak dikenali.", "danger")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


@app.template_filter("rupiah")
def rupiah(value):
    amount = Decimal(value or 0)
    return "Rp{:,.0f}".format(amount).replace(",", ".")


@app.template_filter("tanggal")
def tanggal(value):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    return value.strftime("%d %b %Y, %H:%M")


@app.template_filter("tanggal_singkat")
def tanggal_singkat(value):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    return value.strftime("%d/%m/%Y")


@app.context_processor
def inject_globals():
    return {
        "STATUS_FLOW": STATUS_FLOW,
        "next_status": next_status,
        "READY_STATUS": READY_STATUS,
        "DONE_STATUS": DONE_STATUS,
    }


@app.before_request
def enforce_session_timeout():
    endpoint = request.endpoint or ""
    if endpoint in PUBLIC_ENDPOINTS or endpoint.startswith("static"):
        return None
    if not session.get("user_id"):
        return None

    now = datetime.utcnow()
    last_activity = session.get("last_activity")
    if last_activity:
        try:
            last = datetime.fromisoformat(last_activity)
        except ValueError:
            last = now
        if now - last > app.permanent_session_lifetime:
            session.clear()
            flash("Sesi berakhir karena tidak aktif. Silakan login lagi.", "warning")
            return redirect(url_for("login"))
    session["last_activity"] = now.isoformat()
    session.permanent = True
    return None


@app.route("/")
def index():
    if session.get("role") == "owner":
        return redirect(url_for("dashboard_owner"))
    if session.get("role") == "admin":
        return redirect(url_for("dashboard_admin"))
    return redirect(url_for("login"))


@app.route("/login.html", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        role = request.form.get("role", "admin")
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if role == "owner":
            owner = fetch_one("SELECT * FROM tb_owner WHERE username = %s", (username,))
            if owner and verify_password(owner["password"], password):
                session.clear()
                session.update(
                    {
                        "user_id": owner["id_owner"],
                        "username": owner["username"],
                        "nama_lengkap": owner["nama_lengkap"],
                        "role": "owner",
                        "last_activity": datetime.utcnow().isoformat(),
                    }
                )
                session.permanent = True
                return redirect(url_for("dashboard_owner"))
            flash("Username atau password owner salah.", "danger")
        else:
            admin = fetch_one("SELECT * FROM tb_admin WHERE username = %s", (username,))
            if admin and verify_password(admin["password"], password):
                if not admin["status_aktif"]:
                    flash("Akun admin ini sedang dinonaktifkan owner.", "danger")
                    return render_template("login.html", active_role="admin")
                session.clear()
                session.update(
                    {
                        "user_id": admin["id_admin"],
                        "username": admin["username"],
                        "nama_lengkap": admin["nama_lengkap"],
                        "role": "admin",
                        "last_activity": datetime.utcnow().isoformat(),
                    }
                )
                session.permanent = True
                return redirect(url_for("dashboard_admin"))
            flash("Username atau password admin salah.", "danger")

    return render_template("login.html", active_role=request.form.get("role", "admin"))


@app.route("/logout")
def logout():
    session.clear()
    flash("Kamu sudah logout.", "success")
    return redirect(url_for("login"))


@app.route("/dashboard_admin.html")
@admin_or_owner_required
def dashboard_admin():
    summary = fetch_one(
        """
        SELECT
            SUM(CASE WHEN DATE(tanggal_masuk) = CURDATE() THEN 1 ELSE 0 END) AS masuk_hari_ini,
            SUM(CASE WHEN status_cucian IN ('Diterima','Dicuci','Dikeringkan','Disetrika/Dilipat') THEN 1 ELSE 0 END) AS masih_diproses,
            SUM(CASE WHEN status_cucian = 'Siap Diambil' THEN 1 ELSE 0 END) AS siap_diambil
        FROM tb_transaksi
        """
    )
    recent_transactions = fetch_all(
        """
        SELECT t.*, p.nama AS nama_pelanggan, l.nama_layanan, a.nama_lengkap AS nama_admin
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        JOIN tb_layanan l ON l.id_layanan = t.id_layanan
        LEFT JOIN tb_admin a ON a.id_admin = t.id_admin
        ORDER BY t.tanggal_masuk DESC
        LIMIT 8
        """
    )
    reminders = fetch_all(
        """
        SELECT t.no_invoice, p.nama, p.no_hp,
               COALESCE(MAX(h.waktu), t.tanggal_masuk) AS tanggal_siap,
               DATEDIFF(NOW(), COALESCE(MAX(h.waktu), t.tanggal_masuk)) AS hari_menunggu
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        LEFT JOIN tb_status_history h
               ON h.id_transaksi = t.id_transaksi AND h.status_ke = 'Siap Diambil'
        WHERE t.status_cucian = 'Siap Diambil'
        GROUP BY t.id_transaksi, t.no_invoice, p.nama, p.no_hp, t.tanggal_masuk
        HAVING hari_menunggu >= 7
        ORDER BY hari_menunggu DESC
        """
    )
    return render_template(
        "dashboard_admin.html",
        summary=summary or {},
        recent_transactions=recent_transactions,
        reminders=reminders,
    )


@app.route("/dashboard_owner.html")
@owner_required
def dashboard_owner():
    today = date.today()
    first_day = today.replace(day=1)
    stats = fetch_one(
        """
        SELECT
            (SELECT COUNT(*) FROM tb_admin) AS total_admin,
            (SELECT COUNT(*) FROM tb_admin WHERE status_aktif = 1) AS admin_aktif,
            (SELECT COUNT(*) FROM tb_transaksi WHERE DATE(tanggal_masuk) = CURDATE()) AS transaksi_hari_ini,
            (SELECT COALESCE(SUM(total_harga), 0) FROM tb_transaksi WHERE DATE(tanggal_masuk) BETWEEN %s AND %s) AS pendapatan_bulan_ini,
            (SELECT COUNT(*) FROM tb_log_aktivitas WHERE is_read_owner = 0) AS log_baru
        """,
        (first_day, today),
    )
    latest_logs = fetch_all(
        """
        SELECT log.*, a.nama_lengkap AS nama_admin
        FROM tb_log_aktivitas log
        LEFT JOIN tb_admin a ON a.id_admin = log.id_admin
        ORDER BY log.waktu DESC
        LIMIT 8
        """
    )
    performance = fetch_all(
        """
        SELECT a.id_admin, a.nama_lengkap,
               SUM(CASE WHEN DATE(t.tanggal_masuk) = CURDATE() THEN 1 ELSE 0 END) AS transaksi_hari_ini,
               COUNT(t.id_transaksi) AS jumlah_transaksi_bulan,
               COALESCE(SUM(t.total_harga), 0) AS total_pendapatan
        FROM tb_admin a
        LEFT JOIN tb_transaksi t
               ON t.id_admin = a.id_admin
              AND DATE(t.tanggal_masuk) BETWEEN %s AND %s
        GROUP BY a.id_admin, a.nama_lengkap
        ORDER BY jumlah_transaksi_bulan DESC, total_pendapatan DESC
        LIMIT 10
        """,
        (first_day, today),
    )
    revenue_chart = fetch_all(
        """
        SELECT DATE(tanggal_masuk) AS label, COALESCE(SUM(total_harga), 0) AS value
        FROM tb_transaksi
        WHERE tanggal_masuk >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
        GROUP BY DATE(tanggal_masuk)
        ORDER BY DATE(tanggal_masuk)
        """
    )
    return render_template(
        "dashboard_owner.html",
        stats=stats or {},
        latest_logs=latest_logs,
        performance=performance,
        chart_labels=[str(row["label"]) for row in revenue_chart],
        chart_values=[float(row["value"]) for row in revenue_chart],
    )


@app.route("/kelola_admin.html", methods=["GET", "POST"])
@owner_required
def kelola_admin():
    if request.method == "POST":
        action = request.form.get("action")
        admin_id = request.form.get("id_admin")
        nama = request.form.get("nama_lengkap", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        try:
            if action == "create":
                username = username or f"{slug_username(nama)}{secrets.randbelow(900) + 100}"
                plain_password = password or secrets.token_urlsafe(6)
                execute(
                    """
                    INSERT INTO tb_admin (username, password, nama_lengkap, status_aktif)
                    VALUES (%s, %s, %s, 1)
                    """,
                    (username, hash_password(plain_password), nama),
                )
                flash(
                    f"Admin berhasil dibuat. Username: {username} | Password: {plain_password}",
                    "success",
                )
            elif action == "update" and admin_id:
                if password:
                    execute(
                        """
                        UPDATE tb_admin
                        SET username = %s, nama_lengkap = %s, password = %s
                        WHERE id_admin = %s
                        """,
                        (username, nama, hash_password(password), admin_id),
                    )
                else:
                    execute(
                        """
                        UPDATE tb_admin
                        SET username = %s, nama_lengkap = %s
                        WHERE id_admin = %s
                        """,
                        (username, nama, admin_id),
                    )
                flash("Data admin berhasil diperbarui.", "success")
            elif action == "toggle" and admin_id:
                admin = fetch_one(
                    "SELECT status_aktif FROM tb_admin WHERE id_admin = %s", (admin_id,)
                )
                new_status = 0 if admin and admin["status_aktif"] else 1
                execute(
                    "UPDATE tb_admin SET status_aktif = %s WHERE id_admin = %s",
                    (new_status, admin_id),
                )
                flash("Status admin berhasil diubah.", "success")
            elif action == "delete" and admin_id:
                execute("DELETE FROM tb_admin WHERE id_admin = %s", (admin_id,))
                flash("Admin berhasil dihapus.", "success")
        except Exception as exc:
            flash(f"Gagal memproses admin: {exc}", "danger")
        return redirect(url_for("kelola_admin"))

    admins = fetch_all("SELECT * FROM tb_admin ORDER BY created_at DESC")
    return render_template("kelola_admin.html", admins=admins)


@app.route("/pelanggan.html", methods=["GET", "POST"])
@admin_or_owner_required
def pelanggan():
    if request.method == "POST":
        action = request.form.get("action")
        id_pelanggan = request.form.get("id_pelanggan")
        nama = request.form.get("nama", "").strip()
        no_hp = request.form.get("no_hp", "").strip()
        email = request.form.get("email", "").strip()
        alamat = request.form.get("alamat", "").strip()
        catatan = request.form.get("catatan", "").strip()

        try:
            if action == "create":
                execute(
                    """
                    INSERT INTO tb_pelanggan (nama, no_hp, email, alamat, catatan)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (nama, no_hp, email or None, alamat, catatan),
                )
                write_admin_log(
                    "Tambah pelanggan",
                    "Pelanggan",
                    f"{current_actor_name()} menambahkan pelanggan baru: {nama}",
                )
                flash("Pelanggan berhasil ditambahkan.", "success")
            elif action == "update" and id_pelanggan:
                execute(
                    """
                    UPDATE tb_pelanggan
                    SET nama = %s, no_hp = %s, email = %s, alamat = %s, catatan = %s, updated_at = NOW()
                    WHERE id_pelanggan = %s
                    """,
                    (nama, no_hp, email or None, alamat, catatan, id_pelanggan),
                )
                write_admin_log(
                    "Edit pelanggan",
                    "Pelanggan",
                    f"{current_actor_name()} mengedit data pelanggan: {nama}",
                )
                flash("Pelanggan berhasil diperbarui.", "success")
            elif action == "delete" and id_pelanggan:
                old = fetch_one(
                    "SELECT nama FROM tb_pelanggan WHERE id_pelanggan = %s",
                    (id_pelanggan,),
                )
                execute("DELETE FROM tb_pelanggan WHERE id_pelanggan = %s", (id_pelanggan,))
                if old:
                    write_admin_log(
                        "Hapus pelanggan",
                        "Pelanggan",
                        f"{current_actor_name()} menghapus pelanggan: {old['nama']}",
                    )
                flash("Pelanggan berhasil dihapus.", "success")
        except Exception as exc:
            flash(f"Gagal memproses pelanggan: {exc}", "danger")
        return redirect(url_for("pelanggan"))

    q = request.args.get("q", "").strip()
    params = []
    where = ""
    if q:
        where = "WHERE nama LIKE %s OR no_hp LIKE %s OR email LIKE %s"
        like = f"%{q}%"
        params = [like, like, like]
    rows = fetch_all(
        f"""
        SELECT p.*,
               COUNT(t.id_transaksi) AS total_transaksi,
               COALESCE(SUM(t.total_harga), 0) AS total_belanja,
               MAX(t.tanggal_masuk) AS terakhir_order
        FROM tb_pelanggan p
        LEFT JOIN tb_transaksi t ON t.id_pelanggan = p.id_pelanggan
        {where}
        GROUP BY p.id_pelanggan
        ORDER BY p.created_at DESC
        """,
        params,
    )
    return render_template("pelanggan.html", pelanggan=rows, q=q)


def create_customer_from_transaction_form():
    nama = request.form.get("nama_pelanggan_baru", "").strip()
    no_hp = request.form.get("no_hp_baru", "").strip()
    email = request.form.get("email_baru", "").strip()
    alamat = request.form.get("alamat_baru", "").strip()
    catatan = request.form.get("catatan_baru", "").strip()
    if not nama or not no_hp:
        raise ValueError("Nama dan nomor HP pelanggan baru wajib diisi.")
    id_pelanggan = execute(
        """
        INSERT INTO tb_pelanggan (nama, no_hp, email, alamat, catatan)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (nama, no_hp, email or None, alamat, catatan),
        return_id=True,
    )
    write_admin_log(
        "Tambah pelanggan",
        "Pelanggan",
        f"{current_actor_name()} menambahkan pelanggan baru dari form transaksi: {nama}",
    )
    return id_pelanggan


@app.route("/transaksi.html", methods=["GET", "POST"])
@admin_or_owner_required
def transaksi():
    if request.method == "POST":
        action = request.form.get("action")
        id_transaksi = request.form.get("id_transaksi")

        try:
            if action in {"create", "update"}:
                id_pelanggan = request.form.get("id_pelanggan")
                if action == "create" and id_pelanggan == "__new__":
                    id_pelanggan = create_customer_from_transaction_form()
                id_layanan = request.form.get("id_layanan")
                qty = decimal_from_form(request.form.get("berat_atau_qty"))
                layanan = fetch_one(
                    "SELECT * FROM tb_layanan WHERE id_layanan = %s", (id_layanan,)
                )
                if not layanan:
                    raise ValueError("Layanan tidak ditemukan.")
                total = qty * Decimal(str(layanan["harga"]))
                metode_bayar = request.form.get("metode_bayar", "Tunai")
                status_bayar = request.form.get("status_bayar", "Belum Lunas")

            if action == "create":
                no_invoice = generate_invoice()
                new_id = execute(
                    """
                    INSERT INTO tb_transaksi
                    (no_invoice, id_pelanggan, id_layanan, id_admin, berat_atau_qty,
                     total_harga, metode_bayar, status_bayar, status_cucian, tanggal_masuk)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Diterima', NOW())
                    """,
                    (
                        no_invoice,
                        id_pelanggan,
                        id_layanan,
                        current_admin_id(),
                        qty,
                        total,
                        metode_bayar,
                        status_bayar,
                    ),
                    return_id=True,
                )
                execute(
                    """
                    INSERT INTO tb_status_history
                    (id_transaksi, status_dari, status_ke, diubah_oleh_admin)
                    VALUES (%s, NULL, 'Diterima', %s)
                    """,
                    (new_id, current_admin_id()),
                )
                write_admin_log(
                    "Tambah transaksi",
                    "Transaksi",
                    f"{current_actor_name()} menambahkan transaksi {no_invoice}",
                )
                flash(f"Transaksi {no_invoice} berhasil dibuat.", "success")
            elif action == "update" and id_transaksi:
                old = fetch_one(
                    "SELECT no_invoice FROM tb_transaksi WHERE id_transaksi = %s",
                    (id_transaksi,),
                )
                execute(
                    """
                    UPDATE tb_transaksi
                    SET id_pelanggan = %s, id_layanan = %s, berat_atau_qty = %s,
                        total_harga = %s, metode_bayar = %s, status_bayar = %s
                    WHERE id_transaksi = %s
                    """,
                    (
                        id_pelanggan,
                        id_layanan,
                        qty,
                        total,
                        metode_bayar,
                        status_bayar,
                        id_transaksi,
                    ),
                )
                if old:
                    write_admin_log(
                        "Edit transaksi",
                        "Transaksi",
                        f"{current_actor_name()} mengedit transaksi {old['no_invoice']}",
                    )
                flash("Transaksi berhasil diperbarui.", "success")
            elif action == "delete" and id_transaksi:
                old = fetch_one(
                    "SELECT no_invoice FROM tb_transaksi WHERE id_transaksi = %s",
                    (id_transaksi,),
                )
                execute("DELETE FROM tb_transaksi WHERE id_transaksi = %s", (id_transaksi,))
                if old:
                    write_admin_log(
                        "Hapus transaksi",
                        "Transaksi",
                        f"{current_actor_name()} menghapus transaksi {old['no_invoice']}",
                    )
                flash("Transaksi berhasil dihapus.", "success")
        except Exception as exc:
            flash(f"Gagal memproses transaksi: {exc}", "danger")
        return redirect(url_for("transaksi"))

    filters = {
        "q": request.args.get("q", "").strip(),
        "status": request.args.get("status", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    where_parts = []
    params = []
    if filters["q"]:
        where_parts.append("(p.nama LIKE %s OR t.no_invoice LIKE %s)")
        like = f"%{filters['q']}%"
        params.extend([like, like])
    if filters["status"]:
        where_parts.append("t.status_cucian = %s")
        params.append(filters["status"])
    if filters["date_from"]:
        where_parts.append("DATE(t.tanggal_masuk) >= %s")
        params.append(filters["date_from"])
    if filters["date_to"]:
        where_parts.append("DATE(t.tanggal_masuk) <= %s")
        params.append(filters["date_to"])
    where_sql = "WHERE " + " AND ".join(where_parts) if where_parts else ""

    rows = fetch_all(
        f"""
        SELECT t.*, p.nama AS nama_pelanggan, p.no_hp, p.email,
               l.nama_layanan, l.harga, l.satuan, l.estimasi_waktu,
               a.nama_lengkap AS nama_admin
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        JOIN tb_layanan l ON l.id_layanan = t.id_layanan
        LEFT JOIN tb_admin a ON a.id_admin = t.id_admin
        {where_sql}
        ORDER BY t.tanggal_masuk DESC
        """,
        params,
    )
    customers = fetch_all("SELECT * FROM tb_pelanggan ORDER BY nama ASC")
    services = fetch_all(
        "SELECT * FROM tb_layanan WHERE status_aktif = 1 ORDER BY nama_layanan ASC"
    )
    return render_template(
        "transaksi.html",
        transaksi=rows,
        pelanggan=customers,
        layanan=services,
        filters=filters,
    )


@app.route("/api/transaksi/<int:id_transaksi>/status", methods=["POST"])
@admin_or_owner_required
def api_update_status(id_transaksi):
    payload = request.get_json(silent=True) or request.form
    requested_status = payload.get("status")
    trx = fetch_one(
        """
        SELECT t.*, p.nama AS nama_pelanggan
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        WHERE t.id_transaksi = %s
        """,
        (id_transaksi,),
    )
    if not trx:
        return jsonify({"ok": False, "message": "Transaksi tidak ditemukan."}), 404

    allowed_next = next_status(trx["status_cucian"])
    if requested_status != allowed_next:
        return (
            jsonify(
                {
                    "ok": False,
                    "message": "Status harus diubah sesuai urutan proses laundry.",
                }
            ),
            400,
        )

    finished_sql = ", tanggal_selesai = NOW()" if requested_status == DONE_STATUS else ""
    execute(
        f"""
        UPDATE tb_transaksi
        SET status_cucian = %s {finished_sql}
        WHERE id_transaksi = %s
        """,
        (requested_status, id_transaksi),
    )
    execute(
        """
        INSERT INTO tb_status_history
        (id_transaksi, status_dari, status_ke, diubah_oleh_admin)
        VALUES (%s, %s, %s, %s)
        """,
        (id_transaksi, trx["status_cucian"], requested_status, current_admin_id()),
    )
    write_admin_log(
        "Ubah status transaksi",
        "Transaksi",
        (
            f"{current_actor_name()} mengubah status transaksi {trx['no_invoice']} "
            f"dari {trx['status_cucian']} menjadi {requested_status}"
        ),
    )
    if requested_status == READY_STATUS:
        create_notification_if_ready(id_transaksi)

    return jsonify(
        {
            "ok": True,
            "message": "Status berhasil diperbarui.",
            "status": requested_status,
            "next_status": next_status(requested_status),
            "invoice": trx["no_invoice"],
        }
    )


@app.route("/api/pelanggan/search")
@admin_or_owner_required
def api_customer_search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    rows = fetch_all(
        """
        SELECT id_pelanggan, nama, no_hp, email, alamat
        FROM tb_pelanggan
        WHERE nama LIKE %s OR no_hp LIKE %s OR email LIKE %s
        ORDER BY nama
        LIMIT 10
        """,
        (f"%{q}%", f"%{q}%", f"%{q}%"),
    )
    return jsonify(rows)


@app.route("/layanan.html", methods=["GET", "POST"])
@owner_required
def layanan():
    if request.method == "POST":
        action = request.form.get("action")
        id_layanan = request.form.get("id_layanan")
        nama = request.form.get("nama_layanan", "").strip()
        harga = decimal_from_form(request.form.get("harga"))
        satuan = request.form.get("satuan", "kg")
        estimasi = request.form.get("estimasi_waktu", "").strip()
        try:
            if action == "create":
                execute(
                    """
                    INSERT INTO tb_layanan (nama_layanan, harga, satuan, estimasi_waktu)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (nama, harga, satuan, estimasi),
                )
                flash("Layanan berhasil ditambahkan.", "success")
            elif action == "update" and id_layanan:
                execute(
                    """
                    UPDATE tb_layanan
                    SET nama_layanan = %s, harga = %s, satuan = %s, estimasi_waktu = %s
                    WHERE id_layanan = %s
                    """,
                    (nama, harga, satuan, estimasi, id_layanan),
                )
                flash("Layanan berhasil diperbarui.", "success")
            elif action == "toggle" and id_layanan:
                row = fetch_one(
                    "SELECT status_aktif FROM tb_layanan WHERE id_layanan = %s",
                    (id_layanan,),
                )
                new_status = 0 if row and row["status_aktif"] else 1
                execute(
                    "UPDATE tb_layanan SET status_aktif = %s WHERE id_layanan = %s",
                    (new_status, id_layanan),
                )
                flash("Status layanan berhasil diubah.", "success")
            elif action == "delete" and id_layanan:
                try:
                    execute("DELETE FROM tb_layanan WHERE id_layanan = %s", (id_layanan,))
                    flash("Layanan berhasil dihapus.", "success")
                except Exception:
                    execute(
                        "UPDATE tb_layanan SET status_aktif = 0 WHERE id_layanan = %s",
                        (id_layanan,),
                    )
                    flash(
                        "Layanan sudah pernah dipakai transaksi, jadi dinonaktifkan.",
                        "warning",
                    )
        except Exception as exc:
            flash(f"Gagal memproses layanan: {exc}", "danger")
        return redirect(url_for("layanan"))

    rows = fetch_all("SELECT * FROM tb_layanan ORDER BY status_aktif DESC, nama_layanan")
    return render_template("layanan.html", layanan=rows)


@app.route("/log_aktivitas.html")
@owner_required
def log_aktivitas():
    filters = {
        "admin": request.args.get("admin", "").strip(),
        "aksi": request.args.get("aksi", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    logs = query_logs(filters)
    admins = fetch_all("SELECT id_admin, nama_lengkap FROM tb_admin ORDER BY nama_lengkap")
    actions = fetch_all(
        "SELECT DISTINCT aksi FROM tb_log_aktivitas ORDER BY aksi"
    )
    return render_template(
        "log_aktivitas.html",
        logs=logs,
        admins=admins,
        actions=actions,
        filters=filters,
    )


def query_logs(filters, limit=100):
    where_parts = []
    params = []
    if filters.get("admin"):
        where_parts.append("log.id_admin = %s")
        params.append(filters["admin"])
    if filters.get("aksi"):
        where_parts.append("log.aksi = %s")
        params.append(filters["aksi"])
    if filters.get("date_from"):
        where_parts.append("DATE(log.waktu) >= %s")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        where_parts.append("DATE(log.waktu) <= %s")
        params.append(filters["date_to"])
    where_sql = "WHERE " + " AND ".join(where_parts) if where_parts else ""
    return fetch_all(
        f"""
        SELECT log.*, a.nama_lengkap AS nama_admin
        FROM tb_log_aktivitas log
        LEFT JOIN tb_admin a ON a.id_admin = log.id_admin
        {where_sql}
        ORDER BY log.waktu DESC
        LIMIT {int(limit)}
        """,
        params,
    )


@app.route("/api/logs")
@owner_required
def api_logs():
    filters = {
        "admin": request.args.get("admin", "").strip(),
        "aksi": request.args.get("aksi", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    logs = query_logs(filters, limit=30)
    for log in logs:
        if isinstance(log.get("waktu"), datetime):
            log["waktu"] = log["waktu"].strftime("%d %b %Y, %H:%M")
    return jsonify(logs)


@app.route("/api/owner/notifications")
@owner_required
def api_owner_notifications():
    count = fetch_one(
        "SELECT COUNT(*) AS total FROM tb_log_aktivitas WHERE is_read_owner = 0"
    )
    latest = fetch_all(
        """
        SELECT log.id_log, log.aksi, log.keterangan, log.waktu, a.nama_lengkap AS nama_admin
        FROM tb_log_aktivitas log
        LEFT JOIN tb_admin a ON a.id_admin = log.id_admin
        WHERE log.is_read_owner = 0
        ORDER BY log.waktu DESC
        LIMIT 5
        """
    )
    for item in latest:
        if isinstance(item.get("waktu"), datetime):
            item["waktu"] = item["waktu"].strftime("%d %b %Y, %H:%M")
    return jsonify({"count": count["total"] if count else 0, "latest": latest})


@app.route("/api/owner/notifications/read", methods=["POST"])
@owner_required
def api_owner_notifications_read():
    execute("UPDATE tb_log_aktivitas SET is_read_owner = 1 WHERE is_read_owner = 0")
    return jsonify({"ok": True})


@app.route("/laporan.html")
@owner_required
def laporan():
    data = build_report_data()
    return render_template("laporan.html", **data)


def build_report_data():
    today = date.today()
    first_day = today.replace(day=1)
    filters = {
        "date_from": request.args.get("date_from") or str(first_day),
        "date_to": request.args.get("date_to") or str(today),
        "admin": request.args.get("admin", ""),
    }
    where_parts = ["DATE(t.tanggal_masuk) BETWEEN %s AND %s"]
    params = [filters["date_from"], filters["date_to"]]
    if filters["admin"]:
        where_parts.append("t.id_admin = %s")
        params.append(filters["admin"])
    where_sql = "WHERE " + " AND ".join(where_parts)

    transactions = fetch_all(
        f"""
        SELECT t.no_invoice, t.tanggal_masuk, t.total_harga, t.status_bayar,
               p.nama AS nama_pelanggan, l.nama_layanan, a.nama_lengkap AS nama_admin
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        JOIN tb_layanan l ON l.id_layanan = t.id_layanan
        LEFT JOIN tb_admin a ON a.id_admin = t.id_admin
        {where_sql}
        ORDER BY t.tanggal_masuk DESC
        """,
        params,
    )
    summary = fetch_one(
        f"""
        SELECT COUNT(*) AS jumlah_transaksi,
               COALESCE(SUM(t.total_harga), 0) AS total_pendapatan,
               COALESCE(SUM(CASE WHEN t.status_bayar = 'Lunas' THEN t.total_harga ELSE 0 END), 0) AS total_lunas,
               COALESCE(SUM(CASE WHEN t.status_bayar = 'Belum Lunas' THEN t.total_harga ELSE 0 END), 0) AS total_piutang
        FROM tb_transaksi t
        {where_sql}
        """,
        params,
    )
    daily = fetch_all(
        f"""
        SELECT DATE(t.tanggal_masuk) AS label, COALESCE(SUM(t.total_harga), 0) AS value
        FROM tb_transaksi t
        {where_sql}
        GROUP BY DATE(t.tanggal_masuk)
        ORDER BY DATE(t.tanggal_masuk)
        """,
        params,
    )
    by_admin = fetch_all(
        f"""
        SELECT COALESCE(a.nama_lengkap, 'Owner/Sistem') AS nama_admin,
               COUNT(t.id_transaksi) AS jumlah_transaksi,
               COALESCE(SUM(t.total_harga), 0) AS total_pendapatan
        FROM tb_transaksi t
        LEFT JOIN tb_admin a ON a.id_admin = t.id_admin
        {where_sql}
        GROUP BY COALESCE(a.nama_lengkap, 'Owner/Sistem')
        ORDER BY total_pendapatan DESC
        """,
        params,
    )
    admins = fetch_all("SELECT id_admin, nama_lengkap FROM tb_admin ORDER BY nama_lengkap")
    return {
        "filters": filters,
        "transactions": transactions,
        "summary": summary or {},
        "daily": daily,
        "by_admin": by_admin,
        "admins": admins,
        "chart_labels": [str(row["label"]) for row in daily],
        "chart_values": [float(row["value"]) for row in daily],
    }


@app.route("/export/laporan/excel")
@owner_required
def export_laporan_excel():
    data = build_report_data()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Invoice", "Tanggal", "Pelanggan", "Layanan", "Admin", "Status Bayar", "Total"])
    for row in data["transactions"]:
        writer.writerow(
            [
                row["no_invoice"],
                row["tanggal_masuk"].strftime("%Y-%m-%d %H:%M")
                if isinstance(row["tanggal_masuk"], datetime)
                else row["tanggal_masuk"],
                row["nama_pelanggan"],
                row["nama_layanan"],
                row["nama_admin"] or "Owner/Sistem",
                row["status_bayar"],
                row["total_harga"],
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=laporan_laundrycare.csv"
        },
    )


@app.route("/export/laporan/pdf")
@owner_required
def export_laporan_pdf():
    data = build_report_data()
    lines = [
        "LAPORAN KEUANGAN LAUNDRYCARE",
        f"Periode: {data['filters']['date_from']} sampai {data['filters']['date_to']}",
        f"Jumlah transaksi: {data['summary'].get('jumlah_transaksi', 0)}",
        f"Total pendapatan: {rupiah(data['summary'].get('total_pendapatan', 0))}",
        "",
        "Rincian transaksi:",
    ]
    for row in data["transactions"][:35]:
        lines.append(
            f"{row['no_invoice']} | {row['nama_pelanggan']} | {row['nama_layanan']} | {rupiah(row['total_harga'])}"
        )
    pdf_bytes = build_simple_pdf(lines)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": "attachment; filename=laporan_laundrycare.pdf"
        },
    )


def build_simple_pdf(lines):
    escaped_lines = []
    for raw in lines:
        clean = str(raw).encode("latin-1", "replace").decode("latin-1")
        for part in textwrap.wrap(clean, width=88) or [""]:
            part = part.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            escaped_lines.append(part)

    content = ["BT", "/F1 11 Tf", "50 790 Td", "14 TL"]
    for index, line in enumerate(escaped_lines):
        if index:
            content.append("T*")
        content.append(f"({line}) Tj")
    content.append("ET")
    stream = "\n".join(content).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    pdf = io.BytesIO()
    pdf.write(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(pdf.tell())
        pdf.write(f"{number} 0 obj\n".encode("ascii"))
        pdf.write(obj)
        pdf.write(b"\nendobj\n")
    xref = pdf.tell()
    pdf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.write(b"0000000000 65535 f \n")
    for offset in offsets:
        pdf.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode(
            "ascii"
        )
    )
    return pdf.getvalue()


@app.route("/invoice/<int:id_transaksi>")
@admin_or_owner_required
def invoice(id_transaksi):
    trx = fetch_one(
        """
        SELECT t.*, p.nama AS nama_pelanggan, p.no_hp, p.alamat,
               l.nama_layanan, l.harga, l.satuan, l.estimasi_waktu,
               a.nama_lengkap AS nama_admin
        FROM tb_transaksi t
        JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
        JOIN tb_layanan l ON l.id_layanan = t.id_layanan
        LEFT JOIN tb_admin a ON a.id_admin = t.id_admin
        WHERE t.id_transaksi = %s
        """,
        (id_transaksi,),
    )
    if not trx:
        flash("Invoice tidak ditemukan.", "danger")
        return redirect(url_for("transaksi"))
    histories = fetch_all(
        """
        SELECT h.*, a.nama_lengkap AS nama_admin
        FROM tb_status_history h
        LEFT JOIN tb_admin a ON a.id_admin = h.diubah_oleh_admin
        WHERE h.id_transaksi = %s
        ORDER BY h.waktu ASC
        """,
        (id_transaksi,),
    )
    return render_template("invoice.html", trx=trx, histories=histories)


@app.route("/cek_status.html", methods=["GET", "POST"])
def cek_status():
    invoice_number = (
        request.form.get("no_invoice")
        or request.args.get("no_invoice")
        or request.args.get("invoice")
        or ""
    ).strip()
    trx = None
    histories = []
    if invoice_number:
        trx = fetch_one(
            """
            SELECT t.no_invoice, t.status_cucian, t.tanggal_masuk, t.tanggal_selesai,
                   t.total_harga, p.nama AS nama_pelanggan, l.nama_layanan, l.estimasi_waktu
            FROM tb_transaksi t
            JOIN tb_pelanggan p ON p.id_pelanggan = t.id_pelanggan
            JOIN tb_layanan l ON l.id_layanan = t.id_layanan
            WHERE t.no_invoice = %s
            """,
            (invoice_number,),
        )
        if trx:
            histories = fetch_all(
                """
                SELECT status_ke, waktu
                FROM tb_status_history
                WHERE id_transaksi = (
                    SELECT id_transaksi FROM tb_transaksi WHERE no_invoice = %s
                )
                ORDER BY waktu ASC
                """,
                (invoice_number,),
            )
        else:
            flash("Nomor invoice tidak ditemukan.", "danger")
    return render_template(
        "cek_status.html", trx=trx, histories=histories, invoice_number=invoice_number
    )


if __name__ == "__main__":
    app.run(debug=True)
