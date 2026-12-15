import os, re, sqlite3, secrets, hashlib, hmac, json
import threading
import webbrowser
from datetime import datetime
from functools import wraps
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, send_from_directory
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
INSTANCE_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("CONNECT_SECRET_KEY", "dev-only-change-this-secret-key"),
    DATABASE=str(INSTANCE_DIR / "connect_nanded.sqlite3"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
CATEGORIES = [
    "Water & Water Supply", "Roads & Potholes", "Waste Management",
    "Electricity & Streetlights", "Drainage & Sewage", "Public Health",
    "Public Transport", "Education & Facilities", "Environment"
]
WORKING_CATEGORIES = CATEGORIES[:5]
STATUSES = ["Submitted", "Under Review", "Assigned", "In Progress", "Resolved", "Rejected"]
DEPARTMENTS = [
    "Water Supply Department", "Roads & Public Works", "Sanitation Department",
    "Electricity Department", "Drainage Department", "Public Health Department",
    "Transport Department", "Education Department", "Environment Department",
    "General Administration"
]

def db():
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260000)
    return salt.hex() + "$" + digest.hex()

def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        calculated = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 260000)
        return hmac.compare_digest(calculated.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def init_db():
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_code TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            photo_filename TEXT,
            priority TEXT NOT NULL DEFAULT 'Medium',
            ai_recommendation TEXT,
            department TEXT NOT NULL DEFAULT 'General Administration',
            status TEXT NOT NULL DEFAULT 'Submitted',
            admin_remarks TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS complaint_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
            status TEXT NOT NULL,
            department TEXT NOT NULL,
            remarks TEXT NOT NULL DEFAULT '',
            changed_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)
        conn.commit()

def ensure_demo_admin():
    # Demo credentials can be overridden with environment variables before first run.
    email = os.environ.get("CONNECT_ADMIN_EMAIL", "admin@connect-nanded.local").strip().lower()
    password = os.environ.get("CONNECT_ADMIN_PASSWORD", "NandedAdmin!2026")
    with db() as conn:
        row = conn.execute("SELECT id FROM admins WHERE email = ?", (email,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO admins (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                ("CONNECT Administrator", email, hash_password(password), datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to continue.", "info")
            return redirect(url_for("signin", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def get_ai_suggestions(category, title, description):
    """Use an external OpenAI-compatible API if configured; otherwise provide honest rule-based suggestions."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    text = (category + " " + title + " " + description).lower()
    rules = [
        (("leak", "no water", "water supply", "pipe", "water"), "High", "Water Supply Department", "Check the supply line, nearby valves, and affected households."),
        (("pothole", "road", "street", "traffic", "footpath"), "High", "Roads & Public Works", "Inspect the location, assess public safety, and schedule a repair."),
        (("garbage", "waste", "rubbish", "dump", "litter"), "Medium", "Sanitation Department", "Arrange a site inspection and waste collection."),
        (("streetlight", "electricity", "power", "light", "wire"), "High", "Electricity Department", "Inspect the electrical asset and secure any immediate hazard."),
        (("drain", "sewage", "sewer", "overflow"), "High", "Drainage Department", "Inspect the drain and assess blockage or overflow risk."),
    ]
    priority, department, recommendation = "Medium", {
        CATEGORIES[0]:"Water Supply Department", CATEGORIES[1]:"Roads & Public Works",
        CATEGORIES[2]:"Sanitation Department", CATEGORIES[3]:"Electricity Department",
        CATEGORIES[4]:"Drainage Department"
    }.get(category, "General Administration"), "Review the report, verify the location, and route it to the responsible team."
    for words, p, d, r in rules:
        if any(word in text for word in words):
            priority, department, recommendation = p, d, r
            break
    source = "Rule-based fallback"
    if api_key:
        try:
            import urllib.request
            endpoint = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
            payload = {
                "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                "messages": [
                    {"role":"system","content":"Return only valid JSON with keys priority (Low/Medium/High), department (short name), recommendation (one concise sentence). Be cautious and do not claim a report is verified."},
                    {"role":"user","content":f"Category: {category}\\nTitle: {title}\\nDescription: {description}"}
                ],
                "temperature": 0.2
            }
            req = urllib.request.Request(endpoint, data=json.dumps(payload).encode(), headers={"Authorization":f"Bearer {api_key}","Content-Type":"application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode())
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            if parsed.get("priority") in ("Low", "Medium", "High"):
                priority = parsed["priority"]
            if isinstance(parsed.get("department"), str) and parsed["department"].strip():
                department = parsed["department"].strip()[:100]
            if isinstance(parsed.get("recommendation"), str) and parsed["recommendation"].strip():
                recommendation = parsed["recommendation"].strip()[:500]
            source = "External AI API"
        except Exception:
            source = "Rule-based fallback (API unavailable)"
    return priority, department, recommendation, source

@app.context_processor
def inject_globals():
    return {"categories": CATEGORIES, "working_categories": WORKING_CATEGORIES, "statuses": STATUSES}

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(name) < 2 or len(name) > 80:
            flash("Enter a name between 2 and 80 characters.", "error")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Enter a valid email address.", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        else:
            try:
                with db() as conn:
                    cur = conn.execute("INSERT INTO users (name,email,password_hash,created_at) VALUES (?,?,?,?)",
                        (name, email, hash_password(password), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                    conn.commit()
                    session.clear()
                    session["user_id"] = cur.lastrowid
                    session["user_name"] = name
                    return redirect(url_for("home"))
            except sqlite3.IntegrityError:
                flash("An account with that email already exists. Please sign in.", "error")
    return render_template("auth.html", mode="signup")

@app.route("/signin", methods=["GET", "POST"])
def signin():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and verify_password(password, user["password_hash"]):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session.permanent = True
            app.permanent_session_lifetime = __import__("datetime").timedelta(days=7)
            target = request.args.get("next", "")
            if target.startswith("/") and not target.startswith("//"):
                return redirect(target)
            return redirect(url_for("home"))
        flash("Email or password is incorrect.", "error")
    return render_template("auth.html", mode="signin")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("home"))

@app.route("/report", methods=["GET", "POST"])
@login_required
def report():
    selected = request.args.get("category", "")
    if selected not in WORKING_CATEGORIES:
        selected = WORKING_CATEGORIES[0]
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        photo = request.files.get("photo")
        errors = []
        if category not in WORKING_CATEGORIES: errors.append("Choose one of the five available categories.")
        if len(title) < 4 or len(title) > 120: errors.append("Title must be between 4 and 120 characters.")
        if len(description) < 15 or len(description) > 4000: errors.append("Description must be between 15 and 4,000 characters.")
        if len(location) < 2 or len(location) > 180: errors.append("Enter an area or location in Nanded.")
        filename = None
        if photo and photo.filename:
            safe = secure_filename(photo.filename)
            ext = safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
            if ext not in ALLOWED_EXTENSIONS:
                errors.append("Photo must be PNG, JPG, JPEG, or WEBP.")
            else:
                filename = secrets.token_hex(12) + "." + ext
        if errors:
            for error in errors: flash(error, "error")
            return render_template("report.html", selected=category if category in WORKING_CATEGORIES else selected)
        priority, department, recommendation, source = get_ai_suggestions(category, title, description)
        if filename:
            photo.save(UPLOAD_DIR / filename)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        code = "CN-" + datetime.now().strftime("%y%m%d") + "-" + secrets.token_hex(3).upper()
        with db() as conn:
            cur = conn.execute("""INSERT INTO complaints
                (complaint_code,user_id,category,title,description,location,photo_filename,priority,ai_recommendation,department,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (code, session["user_id"], category, title, description, location, filename, priority, recommendation, department, "Submitted", now, now))
            complaint_id = cur.lastrowid
            conn.execute("INSERT INTO complaint_history (complaint_id,status,department,remarks,changed_by,created_at) VALUES (?,?,?,?,?,?)",
                (complaint_id, "Submitted", department, "Complaint received.", "System", now))
            conn.commit()
        return render_template("confirmation.html", code=code, category=category)
    return render_template("report.html", selected=selected)

@app.route("/track")
@login_required
def track():
    with db() as conn:
        complaints = conn.execute("SELECT * FROM complaints WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("track.html", complaints=complaints)

@app.route("/complaint/<int:complaint_id>")
@login_required
def complaint_detail(complaint_id):
    with db() as conn:
        complaint = conn.execute("SELECT * FROM complaints WHERE id=? AND user_id=?", (complaint_id, session["user_id"])).fetchone()
        if not complaint:
            abort(404)
        history = conn.execute("SELECT * FROM complaint_history WHERE complaint_id=? ORDER BY id DESC", (complaint_id,)).fetchall()
    return render_template("complaint_detail.html", complaint=complaint, history=history)

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as conn:
            admin = conn.execute("SELECT * FROM admins WHERE email=?", (email,)).fetchone()
        if admin and verify_password(password, admin["password_hash"]):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["name"]
            session.permanent = True
            target = request.args.get("next", "")
            if target.startswith("/") and not target.startswith("//"):
                return redirect(target)
            return redirect(url_for("admin_dashboard"))
        flash("Admin email or password is incorrect.", "error")
    return render_template("admin_login.html")

@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    query = """SELECT c.*, u.name AS citizen_name, u.email AS citizen_email
               FROM complaints c JOIN users u ON u.id=c.user_id WHERE 1=1"""
    params = []
    if search:
        query += " AND (c.complaint_code LIKE ? OR c.title LIKE ? OR c.location LIKE ? OR u.name LIKE ? OR u.email LIKE ?)"
        params += [f"%{search}%"] * 5
    if status in STATUSES:
        query += " AND c.status=?"; params.append(status)
    if category in CATEGORIES:
        query += " AND c.category=?"; params.append(category)
    query += " ORDER BY c.id DESC"
    with db() as conn:
        complaints = conn.execute(query, params).fetchall()
        counts = {
            "total": conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0],
            "pending": conn.execute("SELECT COUNT(*) FROM complaints WHERE status IN ('Submitted','Under Review','Assigned')").fetchone()[0],
            "progress": conn.execute("SELECT COUNT(*) FROM complaints WHERE status='In Progress'").fetchone()[0],
            "resolved": conn.execute("SELECT COUNT(*) FROM complaints WHERE status='Resolved'").fetchone()[0],
        }
    return render_template("admin_dashboard.html", complaints=complaints, counts=counts, search=search, selected_status=status, selected_category=category)

@app.route("/admin/complaint/<int:complaint_id>", methods=["GET", "POST"])
@admin_required
def admin_complaint(complaint_id):
    if request.method == "POST":
        status = request.form.get("status", "")
        department = request.form.get("department", "").strip()
        remarks = request.form.get("remarks", "").strip()[:1500]
        if status not in STATUSES or not department or len(department) > 120:
            flash("Please select a valid status and department.", "error")
            return redirect(url_for("admin_complaint", complaint_id=complaint_id))
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db() as conn:
            complaint = conn.execute("SELECT id FROM complaints WHERE id=?", (complaint_id,)).fetchone()
            if not complaint: abort(404)
            conn.execute("UPDATE complaints SET status=?, department=?, admin_remarks=?, updated_at=? WHERE id=?",
                         (status, department, remarks, now, complaint_id))
            conn.execute("INSERT INTO complaint_history (complaint_id,status,department,remarks,changed_by,created_at) VALUES (?,?,?,?,?,?)",
                         (complaint_id, status, department, remarks, session.get("admin_name","Admin"), now))
            conn.commit()
        flash("Complaint update saved.", "success")
        return redirect(url_for("admin_complaint", complaint_id=complaint_id))
    with db() as conn:
        complaint = conn.execute("""SELECT c.*, u.name AS citizen_name, u.email AS citizen_email
                                    FROM complaints c JOIN users u ON u.id=c.user_id WHERE c.id=?""", (complaint_id,)).fetchone()
        if not complaint: abort(404)
        history = conn.execute("SELECT * FROM complaint_history WHERE complaint_id=? ORDER BY id DESC", (complaint_id,)).fetchall()
    return render_template("admin_complaint.html", complaint=complaint, history=history, departments=DEPARTMENTS)

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    # Uploads are served only to signed-in citizens who own the complaint, or admins.
    if not session.get("user_id") and not session.get("admin_id"):
        abort(403)
    with db() as conn:
        row = conn.execute("SELECT user_id FROM complaints WHERE photo_filename=?", (filename,)).fetchone()
    if not row or (not session.get("admin_id") and row["user_id"] != session.get("user_id")):
        abort(404)
    return send_from_directory(UPLOAD_DIR, filename)

@app.errorhandler(413)
def too_large(_error):
    flash("Upload is too large. Maximum photo size is 5 MB.", "error")
    return redirect(request.referrer or url_for("report"))

@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404

@app.errorhandler(403)
def forbidden(_error):
    return render_template("403.html"), 403

init_db()
ensure_demo_admin()

if __name__ == "__main__":
    # Open both portals before starting the blocking Flask server.
    # The reloader is disabled so this happens exactly once from VS Code Run.
    def open_portals():
        webbrowser.open_new_tab("http://127.0.0.1:5000/")
        webbrowser.open_new_tab("http://127.0.0.1:5000/admin/login")

    threading.Timer(1.5, open_portals).start()
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)
