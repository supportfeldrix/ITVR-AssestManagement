"""ITVR Asset Management - IT asset register (primary version).

Run:  python app.py   ->  http://localhost:5051
"""
import csv
import io
import math
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from flask import Flask, Response, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)  # database, secret key and backups live here
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "assets.db")
KEY_PATH = os.path.join(DATA_DIR, "secret.key")
BACKUP_DIR = os.environ.get("BACKUP_DIR", os.path.join(DATA_DIR, "backups"))
BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "14"))
BACKUP_INTERVAL_HOURS = int(os.environ.get("BACKUP_INTERVAL_HOURS", "24"))
BACKUP_ENABLED = os.environ.get("BACKUP_ENABLED", "true").lower() == "true"
STATIC_DIR = os.path.join(BASE_DIR, "static")

STATUSES = ("On order", "In stock", "In use", "In repair", "Retired", "Lost or stolen")
INACTIVE_STATUSES = ("Retired", "Lost or stolen")          # no longer in service: excluded from expiry warnings
IN_SERVICE = ("In stock", "In use", "In repair")           # on the books and being used (not on order, retired or lost)
COST_TYPES = ("One-off", "Recurring")
# Money and procurement fields. Only admins and managers may see these: viewers get them removed on the server.
FINANCE_FIELDS = ("purchase_cost", "cost_type", "annual_cost", "po_number", "invoice_number", "cost_centre", "disposal_value")
DEFAULT_CURRENCY = "ZAR"
# Starting suggestions only. Finance sets the real useful life per category on the Finance page.
DEFAULT_USEFUL_LIFE = {"Laptop": 3, "Desktop": 4, "Server": 5, "Monitor": 4, "Network equipment": 5, "Mobile phone": 2,
                       "Tablet": 3, "Printer": 4, "Peripheral": 3, "Software licence": 0, "Other": 0}
ROLES = ("admin", "manager", "viewer")
WRITERS = ("admin", "manager")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TAG_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
PREFIX_RE = re.compile(r"^[A-Z0-9]{1,8}$")
DEFAULT_CATEGORIES = ("Laptop", "Desktop", "Server", "Monitor", "Network equipment", "Mobile phone", "Tablet",
                      "Printer", "Peripheral", "Software licence", "Other")
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Africa/Johannesburg")  # starting default; admins can change it in the app
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 5000
DB_LOCK = threading.RLock()

DEFAULT_BRANDING = {
    "company_name": "Your Company",
    "tagline": "IT Asset Management",
    "accent": "#0b5cad",
}
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_LOGO_BYTES = 512 * 1024
BACKUP_NAME_RE = re.compile(r"^(assets|pre-restore)-\d{8}-\d{6}(-\d{6})?\.db$")

def load_secret_key():
    if not os.path.exists(KEY_PATH):
        with open(KEY_PATH, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(KEY_PATH, 0o600)
    with open(KEY_PATH) as f:
        return f.read().strip()



app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Secure cookies only work over HTTPS, so enable them when TLS is in front of the app
    SESSION_COOKIE_SECURE=(os.environ.get("COOKIE_SECURE", "").lower() == "true" or bool(os.environ.get("CERT_FILE"))),
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,                   # CSV imports are limited to 5 MB inside the import code
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),     # inactivity timeout (refreshed per request)
)
if os.environ.get("TRUST_PROXY", "").lower() == "true":
    # behind a reverse proxy / OpenShift route: use X-Forwarded-* for client IP, scheme and host
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

LOGIN_MAX_FAILS = int(os.environ.get("LOGIN_MAX_FAILS", "5"))         # per username
LOGIN_IP_MAX_FAILS = int(os.environ.get("LOGIN_IP_MAX_FAILS", "30"))  # per client IP
LOCKOUT_MINUTES = int(os.environ.get("LOCKOUT_MINUTES", "15"))
DUMMY_HASH = generate_password_hash("not-a-real-password", method="pbkdf2:sha256")  # equalises timing


# ---------------------------------------------------------------- core helpers
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if ts else None


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings(key, value) VALUES (?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


# ---------------------------------------------------------------- database
def init_db():
    with DB_LOCK, get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                must_change_password INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS branding_logo (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mime TEXT NOT NULL,
                data BLOB NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS login_failures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                ts TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_login_failures ON login_failures(key, ts);
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_name ON categories(lower(name));
            CREATE TABLE IF NOT EXISTS locations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_locations_name ON locations(lower(name));
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                department TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_people_email ON people(lower(email)) WHERE email<>'';
            CREATE TABLE IF NOT EXISTS assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tag TEXT NOT NULL,
                name TEXT NOT NULL,
                category_id INTEGER NOT NULL REFERENCES categories(id),
                manufacturer TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                serial TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'In stock',
                person_id INTEGER REFERENCES people(id),
                location_id INTEGER REFERENCES locations(id),
                supplier TEXT NOT NULL DEFAULT '',
                purchase_date TEXT,
                purchase_cost REAL,
                warranty_expiry TEXT,
                end_of_life TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                created_by INTEGER REFERENCES users(id)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_assets_tag ON assets(lower(tag));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_assets_serial ON assets(lower(serial)) WHERE serial<>'';
            CREATE INDEX IF NOT EXISTS idx_assets_status ON assets(status);
            CREATE INDEX IF NOT EXISTS idx_assets_person ON assets(person_id);
            CREATE INDEX IF NOT EXISTS idx_assets_warranty ON assets(warranty_expiry);
            CREATE TABLE IF NOT EXISTS asset_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
                actor_id INTEGER NOT NULL REFERENCES users(id),
                change TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_history_asset ON asset_history(asset_id);
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id INTEGER REFERENCES users(id),
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        for name in DEFAULT_CATEGORIES:
            conn.execute("INSERT OR IGNORE INTO categories(name) VALUES (?)", (name,))
        # --- finance fields (added after the first release)
        acols = {r["name"] for r in conn.execute("PRAGMA table_info(assets)")}
        for col, ddl in (("cost_type", "TEXT NOT NULL DEFAULT 'One-off'"), ("annual_cost", "REAL"),
                         ("po_number", "TEXT NOT NULL DEFAULT ''"), ("invoice_number", "TEXT NOT NULL DEFAULT ''"),
                         ("cost_centre", "TEXT NOT NULL DEFAULT ''"), ("disposal_date", "TEXT"), ("disposal_value", "REAL")):
            if col not in acols:
                conn.execute("ALTER TABLE assets ADD COLUMN %s %s" % (col, ddl))   # names and types above are fixed literals
        if "useful_life_years" not in {r["name"] for r in conn.execute("PRAGMA table_info(categories)")}:
            conn.execute("ALTER TABLE categories ADD COLUMN useful_life_years INTEGER NOT NULL DEFAULT 0")
            for cname, yrs in DEFAULT_USEFUL_LIFE.items():
                conn.execute("UPDATE categories SET useful_life_years=? WHERE lower(name)=lower(?)", (yrs, cname))
        if "finance" not in {r["name"] for r in conn.execute("PRAGMA table_info(asset_history)")}:
            conn.execute("ALTER TABLE asset_history ADD COLUMN finance INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE asset_history SET finance=1 WHERE change LIKE 'Purchase cost:%'")   # hide costs logged before this release
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            pw = secrets.token_urlsafe(12)
            conn.execute(
                "INSERT INTO users(username, full_name, email, password_hash, role, must_change_password) VALUES (?,?,?,?,?,1)",
                ("admin", "Administrator", "", generate_password_hash(pw, method="pbkdf2:sha256"), "admin"),
            )
            print("=" * 60, flush=True)
            print("First run: created user 'admin'", flush=True)
            print("Initial password: " + pw, flush=True)
            print("You will be asked to change it at first login. This is shown only once.", flush=True)
            print("=" * 60, flush=True)


# ---------------------------------------------------------------- auth
def client_ip():
    return request.remote_addr or "unknown"


def _lock_remaining(conn, key, limit, now):
    """Seconds until `key` may try again (sliding window: `limit` failures within LOCKOUT_MINUTES)."""
    cutoff = iso(now - timedelta(minutes=LOCKOUT_MINUTES))
    row = conn.execute(
        "SELECT ts FROM login_failures WHERE key=? AND ts>? ORDER BY ts DESC LIMIT 1 OFFSET ?",
        (key, cutoff, limit - 1)).fetchone()
    if not row:
        return 0
    return max(0, int((parse(row["ts"]) + timedelta(minutes=LOCKOUT_MINUTES) - now).total_seconds()))


def lockout_seconds(conn, username, ip=None):
    now = now_utc()
    secs = _lock_remaining(conn, "user:" + username.lower()[:64], LOGIN_MAX_FAILS, now)
    if ip:
        secs = max(secs, _lock_remaining(conn, "ip:" + ip, LOGIN_IP_MAX_FAILS, now))
    return secs


def record_failure(conn, username, ip):
    now = now_utc()
    conn.execute("DELETE FROM login_failures WHERE ts<?", (iso(now - timedelta(minutes=LOCKOUT_MINUTES * 4)),))
    for key in ("user:" + username.lower()[:64], "ip:" + ip):
        conn.execute("INSERT INTO login_failures(key, ts) VALUES (?,?)", (key, iso(now)))


def check_password_policy(pw, username=""):
    """Return an error message, or None when the password is acceptable."""
    if len(pw) < 10:
        return "Password must be at least 10 characters"
    if len(pw) > 128:
        return "Password must be at most 128 characters"
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain at least one letter and one number"
    if username and pw.lower() == username.lower():
        return "Password must not be the same as the username"
    return None


def generate_temp_password():
    while True:
        pw = secrets.token_urlsafe(10)
        if check_password_policy(pw) is None:
            return pw


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    with DB_LOCK, get_db() as conn:
        row = conn.execute(
            "SELECT id, username, full_name, email, role, must_change_password FROM users WHERE id=? AND active=1",
            (uid,),
        ).fetchone()
    return dict(row) if row else None


def login_required(roles=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return jsonify(error="Not authenticated"), 401
            if user["must_change_password"] and request.endpoint not in ("change_password", "me"):
                return jsonify(error="You must change your password first", code="password_change_required"), 403
            if roles and user["role"] not in roles:
                return jsonify(error="Forbidden"), 403
            request.user = user
            return fn(*args, **kwargs)

        return wrapper

    return deco


@app.before_request
def reject_cross_site_writes():
    """Browsers send Origin on cross-site writes; refuse anything not coming from this site."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).netloc != request.host:
            return jsonify(error="Cross-site request blocked"), 403


@app.errorhandler(HTTPException)
def handle_http_error(e):
    if request.path.startswith("/api/"):
        return jsonify(error=e.description or e.name), e.code
    return e


@app.errorhandler(Exception)
def handle_unexpected_error(e):
    app.logger.exception("Unhandled error on %s %s", request.method, request.path)
    if request.path.startswith("/api/"):
        return jsonify(error="Internal server error"), 500  # details stay in the server log
    return "Internal server error", 500


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    if app.config["SESSION_COOKIE_SECURE"] or request.is_secure:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    resp.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "no-cache"
    return resp


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()[:128]
    password = str(data.get("password", ""))[:256]
    ip = client_ip()
    with DB_LOCK, get_db() as conn:
        wait = lockout_seconds(conn, username, ip)
        if wait:
            app.logger.warning("login blocked (locked) user=%r ip=%s", username, ip)
            resp = jsonify(error="Too many failed attempts. Try again in %d minute(s)." % math.ceil(wait / 60))
            resp.status_code = 429
            resp.headers["Retry-After"] = str(wait)
            return resp
        row = conn.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
        good = check_password_hash(row["password_hash"] if row else DUMMY_HASH, password) and row is not None
        if not good:
            record_failure(conn, username, ip)
            app.logger.warning("login failed user=%r ip=%s", username, ip)
            return jsonify(error="Invalid username or password"), 401
        conn.execute("DELETE FROM login_failures WHERE key=?", ("user:" + username.lower()[:64],))
    session.clear()
    session.permanent = True
    session["uid"] = row["id"]
    return jsonify(user={k: row[k] for k in ("id", "username", "full_name", "email", "role", "must_change_password")})


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(ok=True)


@app.route("/api/auth/me")
@login_required()
def me():
    return jsonify(user=request.user)


@app.route("/api/auth/password", methods=["POST"])
@login_required()
def change_password():
    data = request.get_json(silent=True) or {}
    old, new = str(data.get("old_password", "")), str(data.get("new_password", ""))
    problem = check_password_policy(new, request.user["username"])
    if problem:
        return jsonify(error=problem), 400
    if new == old:
        return jsonify(error="New password must be different from the current one"), 400
    with DB_LOCK, get_db() as conn:
        key = "user:" + request.user["username"].lower()
        if _lock_remaining(conn, key, LOGIN_MAX_FAILS, now_utc()):
            return jsonify(error="Too many failed attempts. Try again later."), 429
        row = conn.execute("SELECT password_hash FROM users WHERE id=?", (request.user["id"],)).fetchone()
        if not check_password_hash(row["password_hash"], old):
            record_failure(conn, request.user["username"], client_ip())  # stops password guessing via this route
            return jsonify(error="Current password is incorrect"), 400
        conn.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?",
                     (generate_password_hash(new, method="pbkdf2:sha256"), request.user["id"]))
    return jsonify(ok=True)


# ---------------------------------------------------------------- branding
def read_branding(conn):
    b = dict(DEFAULT_BRANDING)
    for r in conn.execute("SELECT key, value FROM settings"):
        if r["key"] in b:
            b[r["key"]] = r["value"]
    logo = conn.execute("SELECT updated_at FROM branding_logo WHERE id=1").fetchone()
    b["custom_logo"] = bool(logo)
    b["logo_version"] = logo["updated_at"] if logo else "default"
    return b


@app.route("/api/branding", methods=["GET"])
def get_branding():
    """Public: the login page needs it before anyone is authenticated."""
    with DB_LOCK, get_db() as conn:
        return jsonify(read_branding(conn))


@app.route("/api/branding", methods=["PUT"])
@login_required(["admin"])
def set_branding():
    d = request.get_json(silent=True) or {}
    name = str(d.get("company_name", "")).strip()
    tagline = str(d.get("tagline", "")).strip()
    accent = str(d.get("accent", DEFAULT_BRANDING["accent"])).strip()
    if not name or len(name) > 80:
        return jsonify(error="Company name is required (max 80 characters)"), 400
    if len(tagline) > 120:
        return jsonify(error="Tagline is too long (max 120 characters)"), 400
    if not HEX_RE.match(accent):
        return jsonify(error="Colour must look like #0b5cad"), 400
    with DB_LOCK, get_db() as conn:
        for k, v in (("company_name", name), ("tagline", tagline), ("accent", accent)):
            conn.execute("INSERT INTO settings(key, value) VALUES (?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
    return jsonify(ok=True)


def detect_image(data):
    """Identify by file signature (never trust the client's Content-Type). SVG is refused on purpose."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@app.route("/api/branding/logo", methods=["GET"])
def get_logo():
    with DB_LOCK, get_db() as conn:
        row = conn.execute("SELECT mime, data FROM branding_logo WHERE id=1").fetchone()
    if row:
        return app.response_class(row["data"], mimetype=row["mime"])
    return send_from_directory(STATIC_DIR, "default-logo.svg", mimetype="image/svg+xml")


@app.route("/api/branding/logo", methods=["POST"])
@login_required(["admin"])
def upload_logo():
    data = request.get_data()
    if not data or len(data) > MAX_LOGO_BYTES:
        return jsonify(error="Logo must be a PNG, JPG or WebP file under 512 KB"), 400
    mime = detect_image(data)
    if not mime:
        return jsonify(error="Unsupported file. Use PNG, JPG or WebP."), 400
    with DB_LOCK, get_db() as conn:
        conn.execute(
            "INSERT INTO branding_logo(id, mime, data, updated_at) VALUES (1,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET mime=excluded.mime, data=excluded.data, updated_at=excluded.updated_at",
            (mime, data, iso(now_utc())))
    return jsonify(ok=True)


@app.route("/api/branding/logo", methods=["DELETE"])
@login_required(["admin"])
def reset_logo():
    with DB_LOCK, get_db() as conn:
        conn.execute("DELETE FROM branding_logo WHERE id=1")
    return jsonify(ok=True)


# ---------------------------------------------------------------- users
@app.route("/api/users", methods=["GET"])
@login_required(["admin"])
def list_users():
    with DB_LOCK, get_db() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, username, full_name, email, role, active FROM users"
            " WHERE username<>'system' ORDER BY username")]
    with DB_LOCK, get_db() as conn:
        for r in rows:
            r["locked_seconds"] = lockout_seconds(conn, r["username"])
    return jsonify(users=rows)


@app.route("/api/users", methods=["POST"])
@login_required(["admin"])
def create_user():
    d = request.get_json(silent=True) or {}
    username = str(d.get("username", "")).strip()
    full_name = str(d.get("full_name", "")).strip()
    password = str(d.get("password", ""))
    role = d.get("role", "viewer")
    if not USERNAME_RE.match(username):
        return jsonify(error="Username: letters, digits, . _ - only (max 64)"), 400
    email = str(d.get("email", "")).strip()
    if email and not EMAIL_RE.match(email):
        return jsonify(error="Invalid email address"), 400
    if not full_name or role not in ROLES:
        return jsonify(error="Full name and a valid role are required"), 400
    problem = check_password_policy(password, username)
    if problem:
        return jsonify(error=problem), 400
    try:
        with DB_LOCK, get_db() as conn:
            conn.execute(
                "INSERT INTO users(username, full_name, email, password_hash, role, must_change_password) VALUES (?,?,?,?,?,1)",
                (username, full_name, email,
                 generate_password_hash(password, method="pbkdf2:sha256"), role))
    except sqlite3.IntegrityError:
        return jsonify(error="Username already exists"), 409
    return jsonify(ok=True), 201


@app.route("/api/users/<int:uid>", methods=["PATCH"])
@login_required(["admin"])
def update_user(uid):
    d = request.get_json(silent=True) or {}
    sets, params = [], []
    if "role" in d:
        if d["role"] not in ROLES:
            return jsonify(error="Invalid role"), 400
        sets.append("role=?"); params.append(d["role"])
    if "active" in d:
        sets.append("active=?"); params.append(1 if d["active"] else 0)
    if "email" in d:
        email = str(d["email"]).strip()
        if email and not EMAIL_RE.match(email):
            return jsonify(error="Invalid email address"), 400
        sets.append("email=?"); params.append(email)
    if uid == request.user["id"] and (d.get("role", "admin") != "admin" or d.get("active", True) is False):
        return jsonify(error="You cannot demote or deactivate yourself"), 400
    if not sets:
        return jsonify(error="Nothing to update"), 400
    with DB_LOCK, get_db() as conn:
        conn.execute("UPDATE users SET " + ", ".join(sets) + " WHERE id=?", params + [uid])
    return jsonify(ok=True)


@app.route("/api/users/<int:uid>/reset-password", methods=["POST"])
@login_required(["admin"])
def reset_user_password(uid):
    """Set a one-time temporary password (shown once) and force a change at next login. Also unlocks."""
    with DB_LOCK, get_db() as conn:
        u = conn.execute("SELECT username FROM users WHERE id=? AND username<>'system'", (uid,)).fetchone()
        if not u:
            return jsonify(error="User not found"), 404
        pw = generate_temp_password()
        conn.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?",
                     (generate_password_hash(pw, method="pbkdf2:sha256"), uid))
        conn.execute("DELETE FROM login_failures WHERE key=?", ("user:" + u["username"].lower(),))
    app.logger.warning("password reset for user=%r by admin=%r", u["username"], request.user["username"])
    return jsonify(password=pw)


@app.route("/api/users/<int:uid>/unlock", methods=["POST"])
@login_required(["admin"])
def unlock_user(uid):
    with DB_LOCK, get_db() as conn:
        u = conn.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            return jsonify(error="User not found"), 404
        conn.execute("DELETE FROM login_failures WHERE key=?", ("user:" + u["username"].lower(),))
    return jsonify(ok=True)


# ---------------------------------------------------------------- backup and restore
def run_backup():
    """Consistent online copy of the database (safe while the app is running) + the key needed to read it."""
    stamp = now_utc().strftime("%Y%m%d-%H%M%S-%f")
    os.makedirs(BACKUP_DIR, mode=0o700, exist_ok=True)
    dest = os.path.join(BACKUP_DIR, "assets-%s.db" % stamp)
    src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(dest)
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()
    os.chmod(dest, 0o600)
    key_copy = os.path.join(BACKUP_DIR, "secret.key.bak")  # without it the stored SMTP password cannot be read
    shutil.copyfile(KEY_PATH, key_copy)
    os.chmod(key_copy, 0o600)
    files = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith("assets-") and f.endswith(".db"))
    for old in files[:-BACKUP_KEEP] if BACKUP_KEEP > 0 else []:
        os.remove(os.path.join(BACKUP_DIR, old))
    info = {"file": os.path.basename(dest), "size": os.path.getsize(dest), "at": iso(now_utc())}
    with DB_LOCK, get_db() as conn:
        set_setting(conn, "backup_last_at", info["at"])
        set_setting(conn, "backup_last_file", info["file"])
        set_setting(conn, "backup_last_size", str(info["size"]))
        set_setting(conn, "backup_last_error", "")
    return info


def list_backups():
    out = []
    if os.path.isdir(BACKUP_DIR):
        for f in os.listdir(BACKUP_DIR):
            if BACKUP_NAME_RE.match(f):
                st = os.stat(os.path.join(BACKUP_DIR, f))
                out.append({"file": f, "size": st.st_size,
                            "at": iso(datetime.fromtimestamp(st.st_mtime, timezone.utc)),
                            "kind": "safety copy" if f.startswith("pre-restore") else "backup"})
    return sorted(out, key=lambda x: x["at"], reverse=True)


def _readonly_uri(path):
    return Path(path).resolve().as_uri() + "?mode=ro"


def validate_backup_file(path):
    """Return a human-readable problem, or None if the file is safe to restore."""
    try:
        with open(path, "rb") as fh:
            if fh.read(16) != b"SQLite format 3\x00":
                return "This is not an asset register backup (it is not a database file)."
        conn = sqlite3.connect(_readonly_uri(path), uri=True)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return "The backup file is damaged (integrity check failed)."
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"users", "assets"} <= tables:
                return "This database is not from the asset register (users/assets are missing)."
            if not conn.execute("SELECT 1 FROM users WHERE role='admin' AND active=1 LIMIT 1").fetchone():
                return "The backup has no active admin user, so nobody could sign in after restoring it."
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as e:
        return "Cannot read the backup file: %s" % str(e)[:120]
    return None


def restore_backup(path):
    """Replace the live database with the backup at `path`. Returns {"safety": name|None, "warnings": [...]}."""
    problem = validate_backup_file(path)
    if problem:
        raise ValueError(problem)
    os.makedirs(BACKUP_DIR, mode=0o700, exist_ok=True)
    safety = None
    with DB_LOCK:
        if os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > 0:   # keep a way back
            safety = "pre-restore-%s.db" % now_utc().strftime("%Y%m%d-%H%M%S-%f")
            cur, dst = sqlite3.connect(DB_PATH), sqlite3.connect(os.path.join(BACKUP_DIR, safety))
            try:
                with dst:
                    cur.backup(dst)
            finally:
                cur.close()
                dst.close()
            os.chmod(os.path.join(BACKUP_DIR, safety), 0o600)
        src, live = sqlite3.connect(_readonly_uri(path), uri=True), sqlite3.connect(DB_PATH)
        try:
            src.backup(live)   # copied inside a transaction: a failure leaves the current data untouched
        finally:
            src.close()
            live.close()
        init_db()              # upgrades the schema if the backup came from an older version
        os.chmod(DB_PATH, 0o600)
    warnings = []
    olds = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith("pre-restore-") and f.endswith(".db"))
    for f in olds[:-5]:
        os.remove(os.path.join(BACKUP_DIR, f))
    return {"safety": safety, "warnings": warnings}


def backup_loop():
    while True:
        try:
            with DB_LOCK, get_db() as conn:
                last = get_setting(conn, "backup_last_at")
            if not last or now_utc() - parse(last) >= timedelta(hours=BACKUP_INTERVAL_HOURS):
                run_backup()
        except Exception as e:  # never let a failed backup kill the loop; surface it in Admin
            app.logger.error("backup failed: %s", e)
            try:
                with DB_LOCK, get_db() as conn:
                    set_setting(conn, "backup_last_error", "%s: %s" % (iso(now_utc()), str(e)[:200]))
            except Exception:
                pass
        time.sleep(600)


@app.route("/api/backup", methods=["GET"])
@login_required(["admin"])
def backup_status():
    with DB_LOCK, get_db() as conn:
        info = {k: get_setting(conn, "backup_last_" + k) for k in ("at", "file", "size", "error")}
    return jsonify(enabled=BACKUP_ENABLED, directory=BACKUP_DIR, keep=BACKUP_KEEP,
                   interval_hours=BACKUP_INTERVAL_HOURS, last=info, files=list_backups())


@app.route("/api/backup/run", methods=["POST"])
@login_required(["admin"])
def backup_now():
    try:
        return jsonify(run_backup())
    except Exception as e:
        app.logger.error("manual backup failed: %s", e)
        return jsonify(error="Backup failed: " + str(e)[:200]), 500


@app.route("/api/backup/restore", methods=["POST"])
@login_required(["admin"])
def backup_restore():
    d = request.get_json(silent=True) or {}
    name = str(d.get("file", ""))
    if d.get("confirm") != "RESTORE":
        return jsonify(error="Type RESTORE to confirm"), 400
    if not BACKUP_NAME_RE.match(name):   # only files from the backup folder; blocks path tricks like ../
        return jsonify(error="Unknown backup file"), 400
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.isfile(path):
        return jsonify(error="Backup file not found"), 404
    try:
        result = restore_backup(path)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        app.logger.error("restore failed: %s", e)
        return jsonify(error="Restore failed; your current data was not changed."), 500
    app.logger.warning("database restored from %s by admin=%r", name, request.user["username"])
    session.clear()   # user ids may differ in the restored data, so everyone signs in again
    return jsonify(ok=True, **result)


# ================================================================= assets
class Problem(Exception):
    """A validation or conflict problem that is reported to the user as JSON."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


@app.errorhandler(Problem)
def handle_problem(e):
    return jsonify(error=e.message), e.status


def body():
    return request.get_json(silent=True) or {}


def app_tz(conn):
    name = get_setting(conn, "timezone", APP_TIMEZONE)
    try:
        return name, ZoneInfo(name)
    except Exception:
        return "UTC", timezone.utc


def today(conn):
    return now_utc().astimezone(app_tz(conn)[1]).date()


def audit(conn, actor_id, action, detail):
    conn.execute("INSERT INTO audit_log(actor_id, action, detail, created_at) VALUES (?,?,?,?)",
                 (actor_id, action, str(detail)[:500], iso(now_utc())))


def log_asset(conn, asset_id, actor_id, change, finance=False):
    conn.execute("INSERT INTO asset_history(asset_id, actor_id, change, created_at, finance) VALUES (?,?,?,?,?)",
                 (asset_id, actor_id, str(change)[:500], iso(now_utc()), 1 if finance else 0))


# ---- input cleaning ------------------------------------------------------
def clean_text(v, limit, label, required=False, multiline=False):
    s = str(v if v is not None else "")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s) if multiline else re.sub(r"[\x00-\x1f\x7f]", " ", s)
    s = s.strip()
    if required and not s:
        raise Problem("%s is required" % label)
    if len(s) > limit:
        raise Problem("%s is too long (max %d characters)" % (label, limit))
    return s


def as_int(v, label):
    if v is None or str(v).strip() == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        raise Problem("%s is not valid" % label)


def parse_date(v, label):
    s = str(v or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            d = datetime.strptime(s, fmt).date()
        except ValueError:
            continue
        if not 1990 <= d.year <= 2100:
            break
        return d.isoformat()
    raise Problem("%s is not a valid date (use YYYY-MM-DD)" % label)


def parse_cost(v):
    if v is None or str(v).strip() == "":
        return None
    s = re.sub(r"[^0-9.,\-]", "", str(v))
    if "," in s and "." in s:      # the later separator is the decimal point
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.match(r"^\d{1,3}(,\d{3})+$", s) else s.replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        raise Problem("Purchase cost must be a number")
    if not 0 <= f <= 1e9:
        raise Problem("Purchase cost must be between 0 and 1,000,000,000")
    return round(f, 2)


COST_TYPE_WORDS = {"one-off": "One-off", "one off": "One-off", "oneoff": "One-off", "once": "One-off", "purchase": "One-off",
                   "recurring": "Recurring", "subscription": "Recurring", "annual": "Recurring", "yearly": "Recurring"}


def norm_cost_type(v):
    s = re.sub(r"\s+", " ", str(v or "").strip().lower())
    if not s:
        return "One-off"
    if s in COST_TYPE_WORDS:
        return COST_TYPE_WORDS[s]
    raise Problem("Cost type must be One-off or Recurring")


def add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:                       # 29 February
        return d.replace(year=d.year + n, day=28)


def book_value(cost, pdate, life, today_d):
    """Straight-line estimate down to zero over the useful life. Returns (value, how it was worked out)."""
    if cost is None:
        return None, "no cost recorded"
    if not life or life <= 0:
        return cost, "not depreciated"
    if pdate is None:
        return cost, "no purchase date"
    total = (add_years(pdate, life) - pdate).days
    age = max(0, (today_d - pdate).days)
    fraction = min(1.0, age / total) if total > 0 else 1.0
    return round(cost * (1 - fraction), 2), "straight-line"


def replace_by(eol, pdate, life):
    """When the asset should be replaced: its end-of-life date, otherwise purchase date plus useful life."""
    if eol:
        return eol, "end of life date"
    if pdate and life and life > 0:
        return add_years(pdate, life).isoformat(), "useful life"
    return None, None


def finance_info(a, life, today_d):
    """Estimated book value and replacement date for one asset row (a dict with the finance columns)."""
    pdate = date.fromisoformat(a["purchase_date"]) if a.get("purchase_date") else None
    recurring = a["cost_type"] == "Recurring"
    in_service = a["status"] in IN_SERVICE
    if recurring or not in_service:
        bv, basis = None, ("recurring cost" if recurring else "not in service")
        rb, rbb = None, None
    else:
        bv, basis = book_value(a["purchase_cost"], pdate, life, today_d)
        rb, rbb = replace_by(a["end_of_life"], pdate, life)
    return {"book_value": bv, "book_basis": basis, "useful_life_years": life, "replace_by": rb, "replace_by_basis": rbb,
            "replace_in_days": (date.fromisoformat(rb) - today_d).days if rb else None}


FIELD_LABELS = (("name", "Name"), ("category_id", "Category"), ("manufacturer", "Manufacturer"), ("model", "Model"),
                ("serial", "Serial number"), ("status", "Status"), ("person_id", "Assigned to"), ("location_id", "Location"),
                ("supplier", "Supplier"), ("purchase_date", "Purchase date"), ("purchase_cost", "Purchase cost"),
                ("warranty_expiry", "Warranty/support expires"), ("end_of_life", "End of life"), ("notes", "Notes"),
                ("cost_type", "Cost type"), ("annual_cost", "Annual cost"), ("po_number", "PO number"),
                ("invoice_number", "Invoice number"), ("cost_centre", "Cost centre"), ("disposal_date", "Disposal date"),
                ("disposal_value", "Disposal value"))


def normalize_asset(conn, d, current=None):
    """Validate input for an asset. For an update `current` is the existing row; fields missing from `d` keep their value."""
    cur = dict(current) if current else {}
    out = {}
    out["name"] = clean_text(d["name"], 150, "Name", True) if "name" in d else cur.get("name")
    if not out["name"]:
        raise Problem("Name is required")
    for k, lim, label in (("manufacturer", 80, "Manufacturer"), ("model", 120, "Model"),
                          ("serial", 120, "Serial number"), ("supplier", 120, "Supplier")):
        out[k] = clean_text(d[k], lim, label) if k in d else cur.get(k, "")
    out["notes"] = clean_text(d["notes"], 5000, "Notes", multiline=True) if "notes" in d else cur.get("notes", "")

    cid = as_int(d["category_id"], "Category") if "category_id" in d else cur.get("category_id")
    if not cid or not conn.execute("SELECT 1 FROM categories WHERE id=?", (cid,)).fetchone():
        raise Problem("Choose a category")
    out["category_id"] = cid
    lid = as_int(d["location_id"], "Location") if "location_id" in d else cur.get("location_id")
    if lid and not conn.execute("SELECT 1 FROM locations WHERE id=?", (lid,)).fetchone():
        raise Problem("Unknown location")
    out["location_id"] = lid or None
    pid = as_int(d["person_id"], "Person") if "person_id" in d else cur.get("person_id")
    if pid:
        p = conn.execute("SELECT active FROM people WHERE id=?", (pid,)).fetchone()
        if not p:
            raise Problem("Unknown person")
        if not p["active"] and pid != cur.get("person_id"):
            raise Problem("That person is marked inactive, so assets cannot be assigned to them")
    out["person_id"] = pid or None

    status = d.get("status") if "status" in d else None
    if status in (None, ""):
        status = cur.get("status")
        if "person_id" in d or not cur:   # assigning or un-assigning moves the status with it
            if out["person_id"] and status in (None, "In stock"):
                status = "In use"
            elif not out["person_id"] and status in (None, "In use"):
                status = "In stock"
    if status not in STATUSES:
        raise Problem("Choose a valid status")
    if out["person_id"] and status in ("Retired", "Lost or stolen", "In stock", "On order"):
        raise Problem("An asset that is '%s' cannot be assigned to a person. Check it in first." % status)
    out["status"] = status

    for k, label in (("purchase_date", "Purchase date"), ("warranty_expiry", "Warranty/support expiry"), ("end_of_life", "End of life")):
        out[k] = parse_date(d[k], label) if k in d else cur.get(k)
    # ---- finance fields
    given = lambda k: k in d and d[k] not in (None, "")
    ct = norm_cost_type(d["cost_type"]) if "cost_type" in d else (cur.get("cost_type") or "One-off")
    pc = parse_cost(d["purchase_cost"]) if "purchase_cost" in d else cur.get("purchase_cost")
    ac = parse_cost(d["annual_cost"]) if "annual_cost" in d else cur.get("annual_cost")
    if ct == "Recurring":
        if given("purchase_cost"):
            raise Problem("A recurring item has an annual cost, not a purchase cost")
        pc = None
    else:
        if given("annual_cost"):
            raise Problem("Annual cost is only for recurring items. Set the cost type to Recurring first.")
        ac = None
    out["cost_type"], out["purchase_cost"], out["annual_cost"] = ct, pc, ac
    for k, label in (("po_number", "PO number"), ("invoice_number", "Invoice number"), ("cost_centre", "Cost centre")):
        out[k] = clean_text(d[k], 60, label) if k in d else cur.get(k, "")
    dd = parse_date(d["disposal_date"], "Disposal date") if "disposal_date" in d else cur.get("disposal_date")
    dv = parse_cost(d["disposal_value"]) if "disposal_value" in d else cur.get("disposal_value")
    if out["status"] not in INACTIVE_STATUSES:
        if given("disposal_date") or given("disposal_value"):
            raise Problem("Disposal details can only be set on a Retired or Lost or stolen asset")
        dd = dv = None          # bringing an asset back into service clears its old disposal details
    out["disposal_date"], out["disposal_value"] = dd, dv
    return out


def next_tag(conn):
    prefix = get_setting(conn, "tag_prefix", "AST")
    n = int(get_setting(conn, "tag_next", "1") or 1)
    while True:
        tag = "%s-%05d" % (prefix, n)
        n += 1
        if not conn.execute("SELECT 1 FROM assets WHERE lower(tag)=lower(?)", (tag,)).fetchone():
            break
    set_setting(conn, "tag_next", str(n))
    return tag


def check_serial(conn, serial, own_id):
    if serial:
        r = conn.execute("SELECT id, tag FROM assets WHERE lower(serial)=lower(?) AND id<>?", (serial, own_id or 0)).fetchone()
        if r:
            raise Problem("Serial number %s is already used by asset %s" % (serial, r["tag"]), 409)


def show_value(conn, col, val):
    if col == "notes":
        return "(changed)"
    if val in (None, ""):
        return "(none)"
    table = {"category_id": "categories", "location_id": "locations", "person_id": "people"}.get(col)
    if table:
        r = conn.execute("SELECT name FROM %s WHERE id=?" % table, (val,)).fetchone()   # table name is from the fixed map above
        return r["name"] if r else "(deleted)"
    return str(val)


def person_name(conn, pid):
    r = conn.execute("SELECT name FROM people WHERE id=?", (pid,)).fetchone()
    return r["name"] if r else "(unknown)"


def create_asset_core(conn, d, actor_id, tag=None, via=""):
    v = normalize_asset(conn, d)
    tag = (tag or "").strip()
    if tag:
        if not TAG_RE.match(tag):
            raise Problem("Asset tag may only contain letters, numbers and . _ - (max 40 characters)")
        if conn.execute("SELECT 1 FROM assets WHERE lower(tag)=lower(?)", (tag,)).fetchone():
            raise Problem("Asset tag %s already exists" % tag, 409)
    else:
        tag = next_tag(conn)
    check_serial(conn, v["serial"], None)
    now = iso(now_utc())
    cur = conn.execute(
        """INSERT INTO assets(tag, name, category_id, manufacturer, model, serial, status, person_id, location_id,
           supplier, purchase_date, purchase_cost, warranty_expiry, end_of_life, notes, created_at, updated_at, created_by,
           cost_type, annual_cost, po_number, invoice_number, cost_centre, disposal_date, disposal_value)
           VALUES (%s)""" % ",".join(["?"] * 25),
        (tag, v["name"], v["category_id"], v["manufacturer"], v["model"], v["serial"], v["status"], v["person_id"],
         v["location_id"], v["supplier"], v["purchase_date"], v["purchase_cost"], v["warranty_expiry"], v["end_of_life"],
         v["notes"], now, now, actor_id, v["cost_type"], v["annual_cost"], v["po_number"], v["invoice_number"],
         v["cost_centre"], v["disposal_date"], v["disposal_value"]))
    aid = cur.lastrowid
    log_asset(conn, aid, actor_id, "Asset created" + via)
    if v["person_id"]:
        log_asset(conn, aid, actor_id, "Checked out to " + person_name(conn, v["person_id"]))
    return aid, tag


def update_asset_core(conn, aid, d, actor_id, via=""):
    """Returns True if anything changed."""
    row = conn.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
    if not row:
        raise Problem("Asset not found", 404)
    v = normalize_asset(conn, d, row)
    check_serial(conn, v["serial"], aid)
    empty = lambda x: None if x in ("", None) else x
    changes = [("%s: %s -> %s" % (label, show_value(conn, col, row[col]), show_value(conn, col, v[col])), col in FINANCE_FIELDS)
               for col, label in FIELD_LABELS if empty(row[col]) != empty(v[col])]
    if not changes:
        return False
    cols = [c for c, _ in FIELD_LABELS]
    conn.execute("UPDATE assets SET " + ", ".join(c + "=?" for c in cols) + ", updated_at=? WHERE id=?",   # column names are fixed above
                 [v[c] for c in cols] + [iso(now_utc()), aid])
    for text, is_finance in changes:
        log_asset(conn, aid, actor_id, text + via, is_finance)
    return True


ASSET_SELECT = """
    SELECT a.*, c.name AS category, c.useful_life_years AS useful_life_years, l.name AS location, p.name AS person_name, p.email AS person_email,
           p.department AS person_department
    FROM assets a
    JOIN categories c ON c.id = a.category_id
    LEFT JOIN locations l ON l.id = a.location_id
    LEFT JOIN people p ON p.id = a.person_id
"""


def days_until(iso_date, today_d):
    return (date.fromisoformat(iso_date) - today_d).days if iso_date else None


def serialize_asset(row, today_d, finance=False):
    a = dict(row)
    life = a.pop("useful_life_years", 0) or 0
    a["warranty_days_left"] = days_until(a["warranty_expiry"], today_d)
    a["eol_days_left"] = days_until(a["end_of_life"], today_d)
    active = a["status"] not in INACTIVE_STATUSES
    d = a["warranty_days_left"]
    a["warranty_state"] = None if d is None or not active else ("expired" if d < 0 else "soon" if d <= 90 else "ok")
    if finance:
        a.update(finance_info(a, life, today_d))
    else:
        for k in FINANCE_FIELDS:      # viewers never receive money or procurement details
            a.pop(k, None)
    return a


def esc_like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


SORTS = {"tag": "a.tag", "name": "a.name", "category": "c.name", "status": "a.status", "person": "p.name",
         "location": "l.name", "warranty": "a.warranty_expiry", "created": "a.created_at", "cost": "a.purchase_cost"}


def asset_filters(conn, args):
    where, params = [], []
    q = (args.get("q") or "").strip()
    if q:
        like = "%" + esc_like(q) + "%"
        where.append("(" + " OR ".join(c + " LIKE ? ESCAPE '\\'" for c in
                     ("a.tag", "a.name", "a.serial", "a.model", "a.manufacturer", "p.name", "p.email")) + ")")
        params += [like] * 7
    for arg, col in (("status", "a.status"), ("category", "a.category_id"), ("location", "a.location_id"), ("person", "a.person_id")):
        v = args.get(arg)
        if v:
            where.append(col + " = ?")
            params.append(v)
    w = args.get("warranty")
    if w:
        t = today(conn)
        active = "a.status NOT IN ('Retired','Lost or stolen') AND a.warranty_expiry IS NOT NULL"
        if w == "expired":
            where.append(active + " AND a.warranty_expiry < ?"); params.append(t.isoformat())
        elif w in ("30", "60", "90"):
            where.append(active + " AND a.warranty_expiry BETWEEN ? AND ?")
            params += [t.isoformat(), (t + timedelta(days=int(w))).isoformat()]
    if args.get("unassigned_in_use") == "1":
        where.append("a.status = 'In use' AND a.person_id IS NULL")
    miss = args.get("missing")
    if miss:
        if request.user["role"] not in WRITERS:
            raise Problem("Not allowed", 403)
        in_service = "a.status IN ('In stock','In use','In repair')"
        if miss == "cost":
            where.append(in_service + " AND a.cost_type='One-off' AND a.purchase_cost IS NULL")
        elif miss == "purchase_date":
            where.append(in_service + " AND a.cost_type='One-off' AND a.purchase_date IS NULL")
        elif miss == "annual_cost":
            where.append(in_service + " AND a.cost_type='Recurring' AND a.annual_cost IS NULL")
        else:
            raise Problem("Unknown filter")
    return (" WHERE " + " AND ".join(where)) if where else "", params


@app.route("/api/meta")
@login_required()
def meta():
    with DB_LOCK, get_db() as conn:
        cats = [dict(r) for r in conn.execute("SELECT id, name FROM categories ORDER BY name")]
        locs = [dict(r) for r in conn.execute("SELECT id, name FROM locations ORDER BY name")]
        people = [dict(r) for r in conn.execute(
            "SELECT id, name, email FROM people WHERE active=1 ORDER BY name LIMIT 5000")]
        tzname = app_tz(conn)[0]
        prefix = get_setting(conn, "tag_prefix", "AST")
    return jsonify(statuses=STATUSES, categories=cats, locations=locs, people=people, roles=ROLES,
                   timezone=tzname, tag_prefix=prefix, currency=currency_code())


@app.route("/api/assets", methods=["GET"])
@login_required()
def list_assets():
    try:
        page = max(1, int(request.args.get("page", 1)))
        size = min(200, max(1, int(request.args.get("page_size", 50))))
    except ValueError:
        raise Problem("Invalid page")
    finance = request.user["role"] in WRITERS
    if request.args.get("sort") == "cost" and not finance:
        raise Problem("Not allowed", 403)       # sorting by cost would reveal how the costs compare
    sort = SORTS.get(request.args.get("sort", "tag"), "a.tag")
    direction = "DESC" if request.args.get("dir") == "desc" else "ASC"
    with DB_LOCK, get_db() as conn:
        where, params = asset_filters(conn, request.args)
        total = conn.execute("SELECT COUNT(*) FROM assets a JOIN categories c ON c.id=a.category_id "
                             "LEFT JOIN locations l ON l.id=a.location_id LEFT JOIN people p ON p.id=a.person_id" + where, params).fetchone()[0]
        rows = conn.execute(ASSET_SELECT + where + " ORDER BY " + sort + " " + direction + ", a.id LIMIT ? OFFSET ?",   # sort/direction come from fixed maps
                            params + [size, (page - 1) * size]).fetchall()
        t = today(conn)
    return jsonify(assets=[serialize_asset(r, t, finance) for r in rows], total=total, page=page, page_size=size)


@app.route("/api/assets", methods=["POST"])
@login_required(WRITERS)
def create_asset():
    d = body()
    with DB_LOCK, get_db() as conn:
        aid, tag = create_asset_core(conn, d, request.user["id"], tag=d.get("tag"))
    return jsonify(id=aid, tag=tag), 201


@app.route("/api/assets/<int:aid>", methods=["GET"])
@login_required()
def get_asset(aid):
    with DB_LOCK, get_db() as conn:
        row = conn.execute(ASSET_SELECT + " WHERE a.id=?", (aid,)).fetchone()
        if not row:
            raise Problem("Asset not found", 404)
        finance = request.user["role"] in WRITERS
        history = [dict(r) for r in conn.execute(
            "SELECT h.change, h.created_at, u.full_name AS actor FROM asset_history h JOIN users u ON u.id=h.actor_id "
            "WHERE h.asset_id=?" + ("" if finance else " AND h.finance=0") + " ORDER BY h.id DESC", (aid,))]
        t = today(conn)
    return jsonify(asset=serialize_asset(row, t, finance), history=history)


@app.route("/api/assets/<int:aid>", methods=["PATCH"])
@login_required(WRITERS)
def update_asset(aid):
    with DB_LOCK, get_db() as conn:
        changed = update_asset_core(conn, aid, body(), request.user["id"])
    return jsonify(ok=True, changed=changed)


@app.route("/api/assets/<int:aid>", methods=["DELETE"])
@login_required(["admin"])
def delete_asset(aid):
    with DB_LOCK, get_db() as conn:
        row = conn.execute("SELECT tag, name FROM assets WHERE id=?", (aid,)).fetchone()
        if not row:
            raise Problem("Asset not found", 404)
        conn.execute("DELETE FROM assets WHERE id=?", (aid,))
        audit(conn, request.user["id"], "asset deleted", "%s (%s)" % (row["tag"], row["name"]))
    return jsonify(ok=True)


@app.route("/api/assets/<int:aid>/checkout", methods=["POST"])
@login_required(WRITERS)
def checkout_asset(aid):
    d = body()
    note = clean_text(d.get("note", ""), 200, "Note")
    with DB_LOCK, get_db() as conn:
        a = conn.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
        if not a:
            raise Problem("Asset not found", 404)
        pid = as_int(d.get("person_id"), "Person")
        p = conn.execute("SELECT id, name, active FROM people WHERE id=?", (pid,)).fetchone() if pid else None
        if not p or not p["active"]:
            raise Problem("Choose an active person")
        if a["status"] not in ("In stock", "In use"):
            raise Problem("An asset that is '%s' cannot be checked out" % a["status"])
        if a["person_id"] == pid:
            raise Problem("This asset is already assigned to %s" % p["name"])
        before = person_name(conn, a["person_id"]) if a["person_id"] else None
        conn.execute("UPDATE assets SET person_id=?, status='In use', updated_at=? WHERE id=?", (pid, iso(now_utc()), aid))
        msg = ("Transferred from %s to %s" % (before, p["name"])) if before else "Checked out to " + p["name"]
        log_asset(conn, aid, request.user["id"], msg + ((" - " + note) if note else ""))
    return jsonify(ok=True)


@app.route("/api/assets/<int:aid>/checkin", methods=["POST"])
@login_required(WRITERS)
def checkin_asset(aid):
    d = body()
    note = clean_text(d.get("note", ""), 200, "Note")
    status = d.get("status") or "In stock"
    if status not in ("In stock", "In repair", "Retired", "Lost or stolen"):
        raise Problem("Choose where the asset goes after check-in")
    with DB_LOCK, get_db() as conn:
        a = conn.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
        if not a:
            raise Problem("Asset not found", 404)
        if not a["person_id"]:
            raise Problem("This asset is not checked out to anyone")
        lid = as_int(d.get("location_id"), "Location") if d.get("location_id") not in (None, "") else a["location_id"]
        if lid and not conn.execute("SELECT 1 FROM locations WHERE id=?", (lid,)).fetchone():
            raise Problem("Unknown location")
        who = person_name(conn, a["person_id"])
        conn.execute("UPDATE assets SET person_id=NULL, status=?, location_id=?, updated_at=? WHERE id=?",
                     (status, lid, iso(now_utc()), aid))
        log_asset(conn, aid, request.user["id"], "Checked in from %s (now: %s)" % (who, status) + ((" - " + note) if note else ""))
    return jsonify(ok=True)


# ---- dashboard -----------------------------------------------------------
@app.route("/api/dashboard")
@login_required()
def dashboard():
    with DB_LOCK, get_db() as conn:
        t = today(conn)
        one = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]
        finance = request.user["role"] in WRITERS
        active = "status NOT IN ('Retired','Lost or stolen')"
        by_status = {s: 0 for s in STATUSES}
        for r in conn.execute("SELECT status, COUNT(*) n FROM assets GROUP BY status"):
            by_status[r["status"]] = r["n"]
        by_category = [dict(r) for r in conn.execute(
            "SELECT c.name, COUNT(a.id) AS count FROM categories c JOIN assets a ON a.category_id=c.id "
            "GROUP BY c.id ORDER BY count DESC, c.name LIMIT 12")]
        within = lambda days: one("SELECT COUNT(*) FROM assets WHERE %s AND warranty_expiry BETWEEN ? AND ?" % active,
                                  (t.isoformat(), (t + timedelta(days=days)).isoformat()))
        expiring = [dict(r, days_left=days_until(r["warranty_expiry"], t)) for r in conn.execute(
            "SELECT id, tag, name, warranty_expiry FROM assets WHERE %s AND warranty_expiry IS NOT NULL AND warranty_expiry <= ? "
            "ORDER BY warranty_expiry LIMIT 10" % active, ((t + timedelta(days=90)).isoformat(),))]
        recent = [dict(r) for r in conn.execute(
            "SELECT a.id AS asset_id, a.tag, a.name, h.change, h.created_at, u.full_name AS actor FROM asset_history h "
            "JOIN assets a ON a.id=h.asset_id JOIN users u ON u.id=h.actor_id" + ("" if finance else " WHERE h.finance=0")
            + " ORDER BY h.id DESC LIMIT 10")]
        return jsonify(
            today=t.isoformat(), total=one("SELECT COUNT(*) FROM assets"), by_status=by_status, by_category=by_category,
            finance=(finance_headline(conn, t) if finance else None),
            warranty={"expired": one("SELECT COUNT(*) FROM assets WHERE %s AND warranty_expiry < ?" % active, (t.isoformat(),)),
                      "d30": within(30), "d60": within(60), "d90": within(90)},
            attention={"in_use_unassigned": one("SELECT COUNT(*) FROM assets WHERE status='In use' AND person_id IS NULL"),
                       "eol_passed": one("SELECT COUNT(*) FROM assets WHERE %s AND end_of_life < ?" % active, (t.isoformat(),)),
                       "no_warranty_date": one("SELECT COUNT(*) FROM assets WHERE %s AND warranty_expiry IS NULL" % active)},
            expiring=expiring, recent=recent)


# ---- CSV import / export -------------------------------------------------
ASSET_COLS = ("tag", "name", "category", "manufacturer", "model", "serial", "status", "assigned_to", "assigned_email",
              "location", "supplier", "purchase_date", "warranty_expiry", "end_of_life", "notes")
# only written to the export (and shown in the template) for admins and managers
FINANCE_COLS = ("purchase_cost", "cost_type", "annual_cost", "po_number", "invoice_number", "cost_centre", "disposal_date", "disposal_value")
ASSET_ALIASES = {
    "tag": ("tag", "asset_tag", "assettag", "asset_id", "asset_number"),
    "name": ("name", "asset_name", "description", "hostname", "device_name"),
    "category": ("category", "type", "asset_type", "device_type"),
    "manufacturer": ("manufacturer", "make", "brand", "vendor"),
    "model": ("model", "model_number"),
    "serial": ("serial", "serial_number", "serial_no", "sn", "service_tag"),
    "status": ("status", "state"),
    "assigned_to": ("assigned_to", "assignee", "user", "owner", "employee", "assigned_user"),
    "assigned_email": ("assigned_email", "assigned_to_email", "email", "user_email", "owner_email"),
    "location": ("location", "site", "office", "room"),
    "supplier": ("supplier", "purchased_from", "reseller"),
    "purchase_date": ("purchase_date", "date_purchased", "bought", "purchased"),
    "purchase_cost": ("purchase_cost", "cost", "price", "value", "purchase_price"),
    "cost_type": ("cost_type", "billing_type", "one_off_or_recurring"),
    "annual_cost": ("annual_cost", "yearly_cost", "annual_price", "renewal_cost"),
    "po_number": ("po_number", "po", "purchase_order", "po_no"),
    "invoice_number": ("invoice_number", "invoice", "invoice_no"),
    "cost_centre": ("cost_centre", "cost_center", "costcentre", "cc"),
    "disposal_date": ("disposal_date", "disposed", "date_disposed"),
    "disposal_value": ("disposal_value", "proceeds", "sale_value", "sold_for"),
    "warranty_expiry": ("warranty_expiry", "warranty", "warranty_expires", "warranty_end", "warranty_expiry_date"),
    "end_of_life": ("end_of_life", "eol", "end_of_support", "eol_date"),
    "notes": ("notes", "comments", "note", "remarks"),
}
PEOPLE_ALIASES = {"name": ("name", "full_name", "employee", "person"), "email": ("email", "email_address", "mail"),
                  "department": ("department", "dept", "team", "division")}


def csv_safe(v):
    """Stop spreadsheet programs treating exported text as a formula (CSV injection)."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def norm_header(h):
    return re.sub(r"[^a-z0-9]+", "_", str(h).strip().lower()).strip("_")


def read_csv_upload(aliases):
    """Returns (colmap {canonical: index}, rows [(line_no, [cells])], ignored header names)."""
    raw = request.get_data()
    if not raw.strip():
        raise Problem("The file is empty")
    if len(raw) > MAX_CSV_BYTES:
        raise Problem("The file is larger than %d MB" % (MAX_CSV_BYTES // 1048576))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")     # Excel on Windows
    delim = max((",", ";", "\t"), key=text.split("\n", 1)[0].count)    # some regional Excel settings use semicolons
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = []
    try:
        for cells in reader:
            if any(c.strip() for c in cells):
                rows.append((reader.line_num, cells))
                if len(rows) > MAX_CSV_ROWS + 1:
                    raise Problem("Too many rows (max %d per file)" % MAX_CSV_ROWS)
    except csv.Error as e:
        raise Problem("The file could not be read as CSV: %s" % e)
    if len(rows) < 2:
        raise Problem("The file needs a header row and at least one data row")
    lookup = {a: canon for canon, names in aliases.items() for a in names}
    colmap, ignored = {}, []
    for i, h in enumerate(rows[0][1]):
        canon = lookup.get(norm_header(h))
        if canon and canon not in colmap:
            colmap[canon] = i
        elif h.strip():
            ignored.append(h.strip()[:40])
    return colmap, rows[1:], ignored


def get_or_create_named(conn, table, name, created):
    """Find a category/location by name (case-insensitive), creating it if needed. `table` is a fixed literal."""
    r = conn.execute("SELECT id FROM %s WHERE lower(name)=lower(?)" % table, (name,)).fetchone()
    if r:
        return r["id"]
    cur = conn.execute("INSERT INTO %s(name) VALUES (?)" % table, (name,))
    created.add(name)
    return cur.lastrowid


def find_person(conn, email, name):
    if email:
        r = conn.execute("SELECT id FROM people WHERE lower(email)=lower(?)", (email,)).fetchone()
        if not r:
            raise Problem("No person with email %s. Add them on the People page (or import people first)." % email)
        return r["id"]
    rs = conn.execute("SELECT id FROM people WHERE lower(name)=lower(?) AND active=1", (name,)).fetchall()
    if not rs:
        raise Problem("No person named '%s'. Add them on the People page (or import people first)." % name)
    if len(rs) > 1:
        raise Problem("More than one person is named '%s'. Use their email address instead." % name)
    return rs[0]["id"]


@app.route("/api/assets/template.csv")
@login_required(WRITERS)
def asset_template():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(ASSET_COLS + FINANCE_COLS)
    w.writerow(["", "Dell Latitude 5440", "Laptop", "Dell", "Latitude 5440", "ABC1234", "In use", "Jane Smith", "jane@company.com",
                "Head office", "Dell Direct", "2026-03-01", "2029-03-01", "2030-03-01", "Issued at onboarding",
                "18500.00", "One-off", "", "PO-1001", "INV-2001", "FIN-100", "", ""])
    w.writerow(["", "Microsoft 365 licences", "Software licence", "Microsoft", "", "", "In use", "", "", "", "Microsoft partner",
                "", "2027-02-01", "", "The warranty/support column is the renewal date",
                "", "Recurring", "450000", "PO-1002", "", "IT-200", "", ""])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="asset-import-template.csv"'})


def money2(x):
    return "" if x is None else "%.2f" % x


@app.route("/api/assets/export.csv")
@login_required()
def export_assets():
    finance = request.user["role"] in WRITERS       # viewers get the register without any money columns
    with DB_LOCK, get_db() as conn:
        where, params = asset_filters(conn, request.args)
        rows = conn.execute(ASSET_SELECT + where + " ORDER BY a.tag LIMIT 50000", params).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(ASSET_COLS + (FINANCE_COLS if finance else ()))
    for r in rows:
        base = (r["tag"], r["name"], r["category"], r["manufacturer"], r["model"], r["serial"], r["status"], r["person_name"] or "",
                r["person_email"] or "", r["location"] or "", r["supplier"], r["purchase_date"] or "", r["warranty_expiry"] or "",
                r["end_of_life"] or "", r["notes"])
        extra = ((money2(r["purchase_cost"]), r["cost_type"], money2(r["annual_cost"]), r["po_number"], r["invoice_number"],
                  r["cost_centre"], r["disposal_date"] or "", money2(r["disposal_value"])) if finance else ())
        w.writerow([csv_safe(x) for x in base + extra])
    name = "assets-%s.csv" % now_utc().strftime("%Y-%m-%d")
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="%s"' % name})


@app.route("/api/assets/import", methods=["POST"])
@login_required(WRITERS)
def import_assets():
    """All-or-nothing: if any row has a problem nothing is saved. `?dry_run=1` checks the file without saving."""
    dry = request.args.get("dry_run") == "1"
    colmap, rows, ignored = read_csv_upload(ASSET_ALIASES)
    if "tag" not in colmap and not ("name" in colmap and "category" in colmap):
        raise Problem("The file needs either a 'tag' column or both 'name' and 'category' columns")
    errors, created, updated, unchanged = [], 0, 0, 0
    new_cats, new_locs = set(), set()
    actor = request.user["id"]
    with DB_LOCK, get_db() as conn:
        seen_tags = set()
        for line, cells in rows:
            rec = {c: (cells[i].strip() if i < len(cells) else "") for c, i in colmap.items()}
            try:
                tag = rec.get("tag", "")
                if tag and tag.lower() in seen_tags:
                    raise Problem("Asset tag %s appears more than once in the file" % tag)
                if tag:
                    seen_tags.add(tag.lower())
                d = {k: rec[k] for k in ("name", "manufacturer", "model", "serial", "supplier", "purchase_date", "purchase_cost",
                                         "warranty_expiry", "end_of_life", "notes", "status", "cost_type", "annual_cost",
                                         "po_number", "invoice_number", "cost_centre", "disposal_date", "disposal_value") if rec.get(k)}
                if rec.get("category"):
                    d["category_id"] = get_or_create_named(conn, "categories", clean_text(rec["category"], 80, "Category"), new_cats)
                if rec.get("location"):
                    d["location_id"] = get_or_create_named(conn, "locations", clean_text(rec["location"], 80, "Location"), new_locs)
                if rec.get("assigned_email") or rec.get("assigned_to"):
                    d["person_id"] = find_person(conn, rec.get("assigned_email", ""), rec.get("assigned_to", ""))
                existing = conn.execute("SELECT id FROM assets WHERE lower(tag)=lower(?)", (tag,)).fetchone() if tag else None
                if existing:
                    if update_asset_core(conn, existing["id"], d, actor, via=" (CSV import)"):
                        updated += 1
                    else:
                        unchanged += 1
                else:
                    create_asset_core(conn, d, actor, tag=tag, via=" (CSV import)")
                    created += 1
            except Problem as e:
                errors.append({"row": line, "message": e.message})
        ok = not errors
        if ok and not dry:
            audit(conn, actor, "assets imported", "%d created, %d updated" % (created, updated))
            conn.commit()
        else:
            conn.rollback()      # a check-only run, or a file with problems, changes nothing
    return jsonify(ok=ok, dry_run=dry, saved=ok and not dry, created=created, updated=updated, unchanged=unchanged,
                   new_categories=sorted(new_cats), new_locations=sorted(new_locs), ignored_columns=ignored,
                   error_count=len(errors), errors=errors[:100])


# ================================================================= people
def person_row(r):
    return dict(r)


@app.route("/api/people", methods=["GET"])
@login_required()
def list_people():
    q = (request.args.get("q") or "").strip()
    where, params = [], []
    if request.args.get("include_inactive") != "1":
        where.append("p.active = 1")
    if q:
        like = "%" + esc_like(q) + "%"
        where.append("(p.name LIKE ? ESCAPE '\\' OR p.email LIKE ? ESCAPE '\\' OR p.department LIKE ? ESCAPE '\\')")
        params += [like] * 3
    sql = ("SELECT p.id, p.name, p.email, p.department, p.active, (SELECT COUNT(*) FROM assets a WHERE a.person_id=p.id) AS asset_count "
           "FROM people p" + ((" WHERE " + " AND ".join(where)) if where else "") + " ORDER BY p.name LIMIT 1000")
    with DB_LOCK, get_db() as conn:
        return jsonify(people=[person_row(r) for r in conn.execute(sql, params)])


def clean_person(d, current=None):
    cur = dict(current) if current else {}
    name = clean_text(d["name"], 100, "Name", True) if "name" in d else cur.get("name")
    if not name:
        raise Problem("Name is required")
    email = clean_text(d["email"], 200, "Email").lower() if "email" in d else cur.get("email", "")
    if email and not EMAIL_RE.match(email):
        raise Problem("Email address is not valid")
    dept = clean_text(d["department"], 100, "Department") if "department" in d else cur.get("department", "")
    return name, email, dept


def email_taken(conn, email, own_id):
    if email:
        r = conn.execute("SELECT name FROM people WHERE lower(email)=lower(?) AND id<>?", (email, own_id or 0)).fetchone()
        if r:
            raise Problem("%s already has that email address" % r["name"], 409)


@app.route("/api/people", methods=["POST"])
@login_required(WRITERS)
def create_person():
    name, email, dept = clean_person(body())
    with DB_LOCK, get_db() as conn:
        email_taken(conn, email, None)
        cur = conn.execute("INSERT INTO people(name, email, department, created_at) VALUES (?,?,?,?)",
                           (name, email, dept, iso(now_utc())))
    return jsonify(id=cur.lastrowid), 201


@app.route("/api/people/<int:pid>", methods=["PATCH"])
@login_required(WRITERS)
def update_person(pid):
    d = body()
    with DB_LOCK, get_db() as conn:
        row = conn.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()
        if not row:
            raise Problem("Person not found", 404)
        name, email, dept = clean_person(d, row)
        email_taken(conn, email, pid)
        active = row["active"]
        if "active" in d:
            active = 1 if d["active"] else 0
            held = conn.execute("SELECT COUNT(*) FROM assets WHERE person_id=?", (pid,)).fetchone()[0]
            if not active and held:
                raise Problem("%s still has %d asset(s). Check them in before marking this person inactive." % (row["name"], held), 409)
        conn.execute("UPDATE people SET name=?, email=?, department=?, active=? WHERE id=?", (name, email, dept, active, pid))
    return jsonify(ok=True)


@app.route("/api/people/<int:pid>", methods=["DELETE"])
@login_required(["admin"])
def delete_person(pid):
    with DB_LOCK, get_db() as conn:
        row = conn.execute("SELECT name FROM people WHERE id=?", (pid,)).fetchone()
        if not row:
            raise Problem("Person not found", 404)
        if conn.execute("SELECT COUNT(*) FROM assets WHERE person_id=?", (pid,)).fetchone()[0]:
            raise Problem("%s still has assets. Check them in first, or mark the person inactive." % row["name"], 409)
        conn.execute("DELETE FROM people WHERE id=?", (pid,))
        audit(conn, request.user["id"], "person deleted", row["name"])
    return jsonify(ok=True)


@app.route("/api/people/import", methods=["POST"])
@login_required(WRITERS)
def import_people():
    dry = request.args.get("dry_run") == "1"
    colmap, rows, ignored = read_csv_upload(PEOPLE_ALIASES)
    if "name" not in colmap:
        raise Problem("The file needs a 'name' column (and optionally 'email' and 'department')")
    errors, created, updated = [], 0, 0
    with DB_LOCK, get_db() as conn:
        for line, cells in rows:
            rec = {c: (cells[i].strip() if i < len(cells) else "") for c, i in colmap.items()}
            try:
                name, email, dept = clean_person({"name": rec.get("name", ""), "email": rec.get("email", ""), "department": rec.get("department", "")})
                row = conn.execute("SELECT * FROM people WHERE lower(email)=lower(?)", (email,)).fetchone() if email else None
                if not row and not email:
                    named = conn.execute("SELECT * FROM people WHERE lower(name)=lower(?)", (name,)).fetchall()
                    row = named[0] if len(named) == 1 else None
                if row:
                    conn.execute("UPDATE people SET name=?, department=CASE WHEN ?<>'' THEN ? ELSE department END, active=1 WHERE id=?",
                                 (name, dept, dept, row["id"]))
                    updated += 1
                else:
                    conn.execute("INSERT INTO people(name, email, department, created_at) VALUES (?,?,?,?)", (name, email, dept, iso(now_utc())))
                    created += 1
            except Problem as e:
                errors.append({"row": line, "message": e.message})
        ok = not errors
        if ok and not dry:
            audit(conn, request.user["id"], "people imported", "%d created, %d updated" % (created, updated))
            conn.commit()
        else:
            conn.rollback()
    return jsonify(ok=ok, dry_run=dry, saved=ok and not dry, created=created, updated=updated, ignored_columns=ignored,
                   error_count=len(errors), errors=errors[:100])


# ================================================================= admin settings
def named_list_routes(table, label, plural):
    """Add/rename/delete endpoints for categories and locations. `table` is a fixed literal chosen below."""
    ref = "category_id" if table == "categories" else "location_id"

    @app.route("/api/%s" % plural, methods=["POST"], endpoint="add_" + plural)
    @login_required(WRITERS)
    def add():
        name = clean_text(body().get("name"), 80, label, True)
        with DB_LOCK, get_db() as conn:
            if conn.execute("SELECT 1 FROM %s WHERE lower(name)=lower(?)" % table, (name,)).fetchone():
                raise Problem("%s '%s' already exists" % (label, name), 409)
            cur = conn.execute("INSERT INTO %s(name) VALUES (?)" % table, (name,))
        return jsonify(id=cur.lastrowid), 201

    @app.route("/api/%s/<int:rid>" % plural, methods=["PATCH"], endpoint="rename_" + plural)
    @login_required(WRITERS)
    def rename(rid):
        name = clean_text(body().get("name"), 80, label, True)
        with DB_LOCK, get_db() as conn:
            if not conn.execute("SELECT 1 FROM %s WHERE id=?" % table, (rid,)).fetchone():
                raise Problem("%s not found" % label, 404)
            if conn.execute("SELECT 1 FROM %s WHERE lower(name)=lower(?) AND id<>?" % table, (name, rid)).fetchone():
                raise Problem("%s '%s' already exists" % (label, name), 409)
            conn.execute("UPDATE %s SET name=? WHERE id=?" % table, (name, rid))
        return jsonify(ok=True)

    @app.route("/api/%s/<int:rid>" % plural, methods=["DELETE"], endpoint="delete_" + plural)
    @login_required(["admin"])
    def delete(rid):
        with DB_LOCK, get_db() as conn:
            row = conn.execute("SELECT name FROM %s WHERE id=?" % table, (rid,)).fetchone()
            if not row:
                raise Problem("%s not found" % label, 404)
            n = conn.execute("SELECT COUNT(*) FROM assets WHERE %s=?" % ref, (rid,)).fetchone()[0]
            if n:
                raise Problem("%d asset(s) still use '%s'. Move them first." % (n, row["name"]), 409)
            conn.execute("DELETE FROM %s WHERE id=?" % table, (rid,))
        return jsonify(ok=True)


named_list_routes("categories", "Category", "categories")
named_list_routes("locations", "Location", "locations")


@app.route("/api/settings", methods=["GET"])
@login_required(["admin"])
def get_settings():
    with DB_LOCK, get_db() as conn:
        n = int(get_setting(conn, "tag_next", "1") or 1)
        prefix = get_setting(conn, "tag_prefix", "AST")
        tzname, tz = app_tz(conn)
        counts = {r["category_id"]: r["n"] for r in conn.execute("SELECT category_id, COUNT(*) n FROM assets GROUP BY category_id")}
        loc_counts = {r["location_id"]: r["n"] for r in conn.execute("SELECT location_id, COUNT(*) n FROM assets WHERE location_id IS NOT NULL GROUP BY location_id")}
        cats = [dict(r, assets=counts.get(r["id"], 0)) for r in conn.execute("SELECT id, name FROM categories ORDER BY name")]
        locs = [dict(r, assets=loc_counts.get(r["id"], 0)) for r in conn.execute("SELECT id, name FROM locations ORDER BY name")]
    return jsonify(tag_prefix=prefix, next_tag="%s-%05d" % (prefix, n), timezone=tzname, categories=cats, locations=locs,
                   currency=currency_code())


@app.route("/api/settings", methods=["PUT"])
@login_required(["admin"])
def set_settings():
    d = body()
    prefix = str(d.get("tag_prefix", "")).strip().upper()
    tzname = str(d.get("timezone", "")).strip()
    new_currency = None
    if "currency" in d:
        new_currency = str(d["currency"]).strip().upper()
        if not re.match(r"^[A-Z]{3}$", new_currency):
            raise Problem("The currency must be a three-letter code such as ZAR, USD or EUR")
    if not PREFIX_RE.match(prefix):
        raise Problem("The tag prefix must be 1 to 8 letters or numbers, for example AST")
    try:
        if not re.match(r"^[A-Za-z0-9_+\-/]{1,64}$", tzname):
            raise ValueError
        ZoneInfo(tzname)
    except Exception:
        raise Problem("Unknown time zone. Use a name like Africa/Johannesburg or UTC.")
    with DB_LOCK, get_db() as conn:
        set_setting(conn, "tag_prefix", prefix)
        set_setting(conn, "timezone", tzname)
        if new_currency:
            set_setting(conn, "currency", new_currency)
    return jsonify(ok=True)


# ================================================================= finance (admins and managers only)
def currency_code():
    with DB_LOCK, get_db() as conn:
        return get_setting(conn, "currency", DEFAULT_CURRENCY) or DEFAULT_CURRENCY


def _r2(x):
    return round(float(x) + 0.0, 2)


def _add_group(groups, name, cost, book):
    g = groups.setdefault(name, {"name": name, "count": 0, "cost": 0.0, "book_value": 0.0})
    g["count"] += 1
    g["cost"] += cost or 0.0
    g["book_value"] += book or 0.0


def compute_finance(conn, t):
    """Every number on the Finance page, worked out from the register as it is today (`t`)."""
    rows = [dict(r) for r in conn.execute(ASSET_SELECT + " ORDER BY a.id")]
    categories = [dict(r) for r in conn.execute(
        "SELECT c.id, c.name, c.useful_life_years, COUNT(a.id) AS assets FROM categories c "
        "LEFT JOIN assets a ON a.category_id=c.id GROUP BY c.id ORDER BY c.name")]
    spend = {y: {"year": y, "count": 0, "cost": 0.0} for y in range(t.year - 5, t.year + 1)}
    groups = {"category": {}, "cost_centre": {}, "supplier": {}, "location": {}}
    equipment = {"count": 0, "cost": 0.0, "book_value": 0.0}
    on_order = {"count": 0, "cost": 0.0}
    recurring, annual_total = [], 0.0
    disposals, disposed = [], {"count": 0, "cost": 0.0, "proceeds": 0.0}
    buckets = {k: {"count": 0, "cost": 0.0} for k in ("overdue", "next12", "next24")}
    replace_list, replace_unknown = [], 0
    dq = {"no_cost": 0, "no_purchase_date": 0, "recurring_no_annual": 0}
    no_life = {}

    for a in rows:
        life = a["useful_life_years"] or 0
        info = finance_info(a, life, t)
        status, cost = a["status"], a["purchase_cost"]

        if a["cost_type"] == "Recurring":              # subscriptions and licences: a yearly cost, no purchase price
            if status in IN_SERVICE:
                annual_total += a["annual_cost"] or 0.0
                if a["annual_cost"] is None:
                    dq["recurring_no_annual"] += 1
                recurring.append({"id": a["id"], "tag": a["tag"], "name": a["name"], "supplier": a["supplier"],
                                  "annual_cost": a["annual_cost"], "renewal_date": a["warranty_expiry"],
                                  "days_left": days_until(a["warranty_expiry"], t), "cost_centre": a["cost_centre"]})
            continue

        if cost is not None and a["purchase_date"]:     # money spent, by the year it was bought
            y = int(a["purchase_date"][:4])
            if y in spend:
                spend[y]["count"] += 1
                spend[y]["cost"] += cost

        if status == "On order":
            on_order["count"] += 1
            on_order["cost"] += cost or 0.0
        elif status in INACTIVE_STATUSES:
            disposed["count"] += 1
            disposed["cost"] += cost or 0.0
            disposed["proceeds"] += a["disposal_value"] or 0.0
            disposals.append({"id": a["id"], "tag": a["tag"], "name": a["name"], "status": status, "purchase_cost": cost,
                              "disposal_date": a["disposal_date"], "disposal_value": a["disposal_value"]})
        elif status in IN_SERVICE:
            bv = info["book_value"]
            equipment["count"] += 1
            equipment["cost"] += cost or 0.0
            equipment["book_value"] += bv or 0.0
            for dim, name in (("category", a["category"]), ("cost_centre", a["cost_centre"] or "(none)"),
                              ("supplier", a["supplier"] or "(none)"), ("location", a["location"] or "(none)")):
                _add_group(groups[dim], name, cost, bv)
            if cost is None:
                dq["no_cost"] += 1
            if not a["purchase_date"]:
                dq["no_purchase_date"] += 1
            if life <= 0:
                no_life[a["category"]] = no_life.get(a["category"], 0) + 1
            days = info["replace_in_days"]
            if info["replace_by"] is None:
                replace_unknown += 1
            else:
                bucket = "overdue" if days < 0 else "next12" if days <= 365 else "next24" if days <= 730 else None
                if bucket:
                    buckets[bucket]["count"] += 1
                    buckets[bucket]["cost"] += cost or 0.0
                    replace_list.append({"id": a["id"], "tag": a["tag"], "name": a["name"], "category": a["category"],
                                         "replace_by": info["replace_by"], "basis": info["replace_by_basis"],
                                         "days": days, "cost": cost, "bucket": bucket})

    replace_list.sort(key=lambda x: (x["replace_by"], x["tag"]))
    disposals.sort(key=lambda x: (x["disposal_date"] or "", x["tag"]), reverse=True)
    for g in groups.values():
        for row in g.values():
            row["cost"], row["book_value"] = _r2(row["cost"]), _r2(row["book_value"])
    for b in buckets.values():
        b["cost"] = _r2(b["cost"])
    return {
        "currency": get_setting(conn, "currency", DEFAULT_CURRENCY) or DEFAULT_CURRENCY,
        "today": t.isoformat(),
        "equipment": {"count": equipment["count"], "cost": _r2(equipment["cost"]), "book_value": _r2(equipment["book_value"]),
                      "depreciation": _r2(equipment["cost"] - equipment["book_value"])},
        "on_order": {"count": on_order["count"], "cost": _r2(on_order["cost"])},
        "recurring": {"total_annual": _r2(annual_total), "count": len(recurring),
                      "items": sorted(recurring, key=lambda x: (x["renewal_date"] or "9999", x["tag"]))},
        "spend_by_year": [{"year": y, "count": spend[y]["count"], "cost": _r2(spend[y]["cost"])} for y in sorted(spend)],
        "breakdown": {dim: sorted(g.values(), key=lambda r: (-r["cost"], r["name"])) for dim, g in groups.items()},
        "forecast": {"buckets": buckets, "unknown": replace_unknown, "assets": replace_list[:50], "listed_of": len(replace_list)},
        "disposals": {"count": disposed["count"], "cost": _r2(disposed["cost"]), "proceeds": _r2(disposed["proceeds"]),
                      "items": disposals[:100]},
        "data_quality": dict(dq, categories_without_life=[{"name": n, "assets": c} for n, c in sorted(no_life.items())]),
        "categories": categories,
    }


def finance_headline(conn, t):
    f = compute_finance(conn, t)
    return {"equipment_cost": f["equipment"]["cost"], "book_value": f["equipment"]["book_value"], "recurring_annual": f["recurring"]["total_annual"]}


@app.route("/api/finance/summary")
@login_required(WRITERS)
def finance_summary():
    with DB_LOCK, get_db() as conn:
        return jsonify(compute_finance(conn, today(conn)))


FINANCE_EXPORT_COLS = ("tag", "name", "category", "status", "cost_type", "purchase_date", "purchase_cost", "annual_cost",
                       "useful_life_years", "book_value_estimate", "replace_by", "replace_by_basis", "supplier", "po_number",
                       "invoice_number", "cost_centre", "location", "assigned_to", "warranty_or_renewal_date",
                       "disposal_date", "disposal_value", "currency")


@app.route("/api/finance/export.csv")
@login_required(WRITERS)
def finance_export():
    with DB_LOCK, get_db() as conn:
        t = today(conn)
        cur = get_setting(conn, "currency", DEFAULT_CURRENCY) or DEFAULT_CURRENCY
        rows = [dict(r) for r in conn.execute(ASSET_SELECT + " ORDER BY a.tag LIMIT 100000")]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(FINANCE_EXPORT_COLS)
    for a in rows:
        life = a["useful_life_years"] or 0
        info = finance_info(a, life, t)
        w.writerow([csv_safe(x) for x in (
            a["tag"], a["name"], a["category"], a["status"], a["cost_type"], a["purchase_date"] or "", money2(a["purchase_cost"]),
            money2(a["annual_cost"]), life, money2(info["book_value"]), info["replace_by"] or "", info["replace_by_basis"] or "",
            a["supplier"], a["po_number"], a["invoice_number"], a["cost_centre"], a["location"] or "", a["person_name"] or "",
            a["warranty_expiry"] or "", a["disposal_date"] or "", money2(a["disposal_value"]), cur)])
    name = "finance-%s.csv" % now_utc().strftime("%Y-%m-%d")
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="%s"' % name})


@app.route("/api/categories/<int:rid>/useful-life", methods=["PUT"])
@login_required(WRITERS)
def set_useful_life(rid):
    v = body().get("useful_life_years")
    try:
        if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
            raise ValueError
        yrs = int(v)
    except (TypeError, ValueError):
        raise Problem("Useful life must be a whole number of years (0 means it is not depreciated)")
    if not 0 <= yrs <= 50:
        raise Problem("Useful life must be between 0 and 50 years")
    with DB_LOCK, get_db() as conn:
        row = conn.execute("SELECT name, useful_life_years FROM categories WHERE id=?", (rid,)).fetchone()
        if not row:
            raise Problem("Category not found", 404)
        if row["useful_life_years"] != yrs:
            conn.execute("UPDATE categories SET useful_life_years=? WHERE id=?", (yrs, rid))
            audit(conn, request.user["id"], "useful life changed", "%s: %d -> %d years" % (row["name"], row["useful_life_years"], yrs))
    return jsonify(ok=True)


@app.route("/api/audit", methods=["GET"])
@login_required(["admin"])
def get_audit():
    with DB_LOCK, get_db() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT l.action, l.detail, l.created_at, COALESCE(u.full_name, '') AS actor FROM audit_log l "
            "LEFT JOIN users u ON u.id=l.actor_id ORDER BY l.id DESC LIMIT 100")]
    return jsonify(audit=rows)


# ---------------------------------------------------------------- site
@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


# ---------------------------------------------------------------- startup
_bg_started = False


def start_background():
    """Start the backup scheduler once per process (run with ONE worker)."""
    global _bg_started
    if _bg_started:
        return
    _bg_started = True
    if BACKUP_ENABLED:
        threading.Thread(target=backup_loop, daemon=True, name="backup-scheduler").start()


def startup():
    init_db()
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass
    start_background()


if __name__ == "__main__":
    startup()
    print("Backups %s" % (("every %dh into %s" % (BACKUP_INTERVAL_HOURS, BACKUP_DIR)) if BACKUP_ENABLED else "disabled"))
    print("NOTE: this is the development server. For real use run: gunicorn -c gunicorn.conf.py wsgi:application")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5051)), debug=False)
