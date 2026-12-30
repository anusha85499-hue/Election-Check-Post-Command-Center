"""Election Check Post Command Centre
Shivamogga District Police - demonstration system.

Run:  python app.py      (starts the web application on http://127.0.0.1:5000)

The system starts empty. If database/checkpost.db does not exist it is created
with the four login accounts and nothing else, so every count reads zero until
something is added. "python seed.py" is optional and is never run on start.

All data in this application is fictional demonstration data.
"""
import base64
import csv
import io
import os
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash

from db import ACCOUNTS, DEMO_PASSWORD, close_db, create_empty_database, execute, query, query_one
from district import SHIVAMOGGA_BOUNDS, SHIVAMOGGA_DISTRICT

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE_DIR = os.path.join(BASE_DIR, "database")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads", "vehicle_checks")
os.makedirs(DATABASE_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "election-check-post-command-centre-demo-key"),
    DATABASE=os.path.join(DATABASE_DIR, "checkpost.db"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PER_PAGE=10,
    MAX_CONTENT_LENGTH=16 * 1024 * 1024,
)

POST_STATUSES = ["Active", "Inactive", "Maintenance"]
DUTY_STATUSES = ["On Duty", "Off Duty", "Leave"]
REPORT_CATEGORIES = ["Daily Status Report", "Maintenance Report", "General Update", "Incident Report"]
REPORT_STATUSES = ["Pending", "Submitted", "Reviewed"]
ALERT_TYPES = ["Inactive Check Post", "Pending Report", "Maintenance", "Unassigned Officer", "System Update"]
PRIORITIES = ["Critical", "High", "Medium", "Low"]
DESIGNATIONS = ["Police Constable", "Head Constable", "Assistant Sub-Inspector",
                "Police Sub-Inspector", "Circle Inspector", "Deputy Superintendent of Police"]
VEHICLE_TYPES = ["Two-wheeler", "Car / Jeep", "Auto-rickshaw", "Goods lorry",
                 "Bus / Minibus", "Tractor", "Other"]

# ---------------------------------------------------------------------------
# Roles and the permission matrix
#
#   SP and Dy.SP  whole district, every management page, report review, field work
#   PSI           whole district read, report review only (no management)
#   Check post    own post, own reports, own vehicle checks and their alerts
#
# These flags are checked on the server for every page and every action, not
# only in the templates.
# ---------------------------------------------------------------------------
ROLE_INFO = {
    "sp": {"label": "SP", "title": "Superintendent of Police", "blurb": "Whole district",
           "district": True, "manage": True, "review": True, "field": True},
    "dysp": {"label": "Dy.SP", "title": "Deputy Superintendent of Police", "blurb": "Whole district",
             "district": True, "manage": True, "review": True, "field": True},
    "psi": {"label": "PSI", "title": "Police Sub-Inspector", "blurb": "District read and review",
            "district": True, "manage": False, "review": True, "field": False},
    "officer": {"label": "Check Post Officer", "title": "Check Post Officer", "blurb": "Own check post only",
                "district": False, "manage": False, "review": False, "field": True},
}
CAPABILITIES = ("district", "manage", "review", "field")
ROLE_ORDER = ["sp", "dysp", "psi", "officer"]

app.teardown_appcontext(close_db)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def current_user():
    if "user_id" not in session:
        return None
    return query_one("SELECT * FROM users WHERE id = ?", (session["user_id"],))


def role_of(user=None):
    if user is not None:
        return user["role"]
    return session.get("role")


def can(capability, user=None):
    """Is the signed-in role allowed this capability?"""
    role = role_of(user)
    info = ROLE_INFO.get(role)
    return bool(info and info.get(capability))


def role_label(role=None):
    info = ROLE_INFO.get(role or session.get("role"))
    return info["label"] if info else "Signed out"


def role_title(role=None):
    info = ROLE_INFO.get(role or session.get("role"))
    return info["title"] if info else "Signed out"


def log_activity(action_type, description, check_post_id=None, actor=None):
    execute(
        """INSERT INTO activity_logs (actor, action_type, description, check_post_id, created_at)
           VALUES (?,?,?,?,?)""",
        (actor or session.get("full_name") or "System", action_type, description,
         check_post_id, now_str()),
    )


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def csrf_protect():
    if request.method != "POST":
        return
    if request.endpoint == "login":
        return
    token = session.get("_csrf")
    if not token or token != request.form.get("_csrf"):
        abort(400, description="Your form session expired. Please reload the page and try again.")


app.jinja_env.globals["csrf_token"] = csrf_token


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*allowed):
    """Allow the listed roles, or any role holding the listed capabilities.

    Both forms are accepted so a page can say role_required("manage") for the
    SP and Dy.SP management pages, role_required("district") for district read
    pages and role_required("officer") for the check post officer's own pages.
    """
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login"))
            role = session.get("role")
            if role not in ROLE_INFO:
                abort(403)
            permitted = False
            for token in allowed:
                if token in CAPABILITIES:
                    permitted = permitted or ROLE_INFO[role][token]
                else:
                    permitted = permitted or role == token
            if not permitted:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def int_arg(name, default=1):
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


def officer_post_id():
    """The check post the signed-in check post officer is assigned to."""
    officer_id = session.get("officer_id")
    if not officer_id:
        return None
    row = query_one("SELECT check_post_id FROM officers WHERE id = ?", (officer_id,))
    return row["check_post_id"] if row else None


def my_officer():
    officer_id = session.get("officer_id")
    if not officer_id:
        return None
    return query_one("SELECT * FROM officers WHERE id = ?", (officer_id,))


def link_officer_accounts():
    """Join the check post officer login to its officer record by name.

    The first officer an SP or Dy.SP really adds with the same name becomes the
    officer login's record, so no seeded officer is needed for that.
    """
    accounts = query("SELECT * FROM users WHERE role = 'officer'")
    for account in accounts:
        existing = None
        if account["officer_id"]:
            existing = query_one("SELECT id FROM officers WHERE id = ?", (account["officer_id"],))
        if existing:
            continue
        match = query_one(
            "SELECT id FROM officers WHERE lower(trim(name)) = lower(trim(?))",
            (account["full_name"],),
        )
        execute("UPDATE users SET officer_id = ? WHERE id = ?",
                (match["id"] if match else None, account["id"]))


def paginate(sql, count_sql, args, page, per_page):
    total = query_one(count_sql, args)["n"]
    pages = max((total + per_page - 1) // per_page, 1)
    page = min(max(page, 1), pages)
    rows = query(sql + " LIMIT ? OFFSET ?", tuple(args) + (per_page, (page - 1) * per_page))
    return rows, {"page": page, "pages": pages, "total": total, "per_page": per_page}


# ---------------------------------------------------------------------------
# Template filters
# ---------------------------------------------------------------------------
@app.template_filter("dt")
def fmt_datetime(value):
    if not value:
        return "-"
    try:
        return datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S").strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return str(value)


@app.template_filter("d")
def fmt_date(value):
    if not value:
        return "-"
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return str(value)


@app.template_filter("ago")
def time_ago(value):
    if not value:
        return "-"
    try:
        then = datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return str(value)
    seconds = (datetime.now() - then).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} hr ago"
    days = int(seconds // 86400)
    return f"{days} day{'s' if days > 1 else ''} ago"


@app.template_filter("status_class")
def status_class(value):
    return {
        "Active": "success", "Inactive": "danger", "Maintenance": "warning",
        "On Duty": "success", "Off Duty": "secondary", "Leave": "warning",
        "Pending": "warning", "Submitted": "info", "Reviewed": "success",
        "Critical": "danger", "High": "warning", "Medium": "info", "Low": "secondary",
    }.get(value, "secondary")


@app.template_filter("vcode")
def vehicle_code(value):
    """VC-0001 style record number, derived from the row id."""
    return f"VC-{int(value or 0):04d}"


@app.template_filter("filesize")
def file_size(value):
    size = int(value or 0)
    if not size:
        return "-"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    form = {"username": "", "role": "sp"}
    if request.method == "POST":
        form["username"] = (request.form.get("username") or "").strip()
        form["role"] = (request.form.get("role") or "").strip()
        password = request.form.get("password") or ""
        user = query_one("SELECT * FROM users WHERE lower(username) = lower(?)", (form["username"],))
        if not user or not check_password_hash(user["password_hash"], password):
            error = "Incorrect username or password. Use one of the four demonstration logins listed below."
        elif user["role"] != form["role"]:
            error = (f"Wrong role selected. {user['username']} signs in as "
                     f"{ROLE_INFO[user['role']]['label']} ({ROLE_INFO[user['role']]['title']}), not as "
                     f"{ROLE_INFO.get(form['role'], {}).get('label', 'that role')}. "
                     f"Select {ROLE_INFO[user['role']]['label']} and sign in again.")
        else:
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["full_name"] = user["full_name"]
            session["role"] = user["role"]
            session["officer_id"] = user["officer_id"]
            csrf_token()
            # Signing in is not written to the activity timeline: the log starts
            # empty and records operational work only.
            return redirect(url_for("dashboard"))
    accounts = query("SELECT * FROM users ORDER BY id")
    accounts = sorted(accounts, key=lambda r: ROLE_ORDER.index(r["role"])
                      if r["role"] in ROLE_ORDER else 99)
    return render_template("login.html", error=error, form=form, accounts=accounts,
                           role_info=ROLE_INFO, role_order=ROLE_ORDER,
                           demo_password=DEMO_PASSWORD)


@app.route("/logout")
def logout():
    name = session.get("full_name")
    session.clear()
    flash(f"{name} signed out." if name else "You are signed out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboards
# ---------------------------------------------------------------------------
def district_stats():
    return query_one("""
        SELECT
          (SELECT COUNT(*) FROM check_posts)                          AS total_posts,
          (SELECT COUNT(*) FROM check_posts WHERE status='Active')    AS active_posts,
          (SELECT COUNT(*) FROM check_posts WHERE status='Inactive')  AS inactive_posts,
          (SELECT COUNT(*) FROM check_posts WHERE status='Maintenance') AS maintenance_posts,
          (SELECT COUNT(*) FROM officers)                             AS total_officers,
          (SELECT COUNT(*) FROM officers WHERE duty_status='On Duty') AS on_duty,
          (SELECT COUNT(*) FROM officers WHERE check_post_id IS NULL) AS unassigned_officers,
          (SELECT COUNT(*) FROM reports)                              AS total_reports,
          (SELECT COUNT(*) FROM reports WHERE status='Pending')       AS pending_reports,
          (SELECT COUNT(*) FROM reports WHERE status='Reviewed')      AS reviewed_reports,
          (SELECT COUNT(*) FROM alerts)                               AS total_alerts,
          (SELECT COUNT(*) FROM alerts WHERE is_read=0)               AS unread_alerts,
          (SELECT COUNT(*) FROM alerts WHERE is_read=0 AND priority='Critical') AS critical_alerts,
          (SELECT COUNT(*) FROM vehicle_checks)                       AS vehicle_checks,
          (SELECT COUNT(*) FROM vehicle_checks WHERE substr(checked_at,1,10)=?) AS vehicles_today,
          (SELECT COUNT(*) FROM vehicle_checks WHERE photo_path IS NOT NULL) AS vehicle_photos
    """, (today_str(),))


@app.route("/dashboard")
@login_required
def dashboard():
    if session.get("role") == "officer":
        return redirect(url_for("officer_dashboard"))

    stats = district_stats()
    recent_activity = query("""
        SELECT * FROM activity_logs ORDER BY created_at DESC, id DESC LIMIT 8
    """)
    latest_alerts = query("""
        SELECT * FROM alerts WHERE is_read = 0
        ORDER BY CASE priority WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
                               WHEN 'Medium' THEN 3 ELSE 4 END, created_at DESC
        LIMIT 5
    """)
    posts = query("""
        SELECT cp.*,
               (SELECT GROUP_CONCAT(o.name, ', ') FROM officers o WHERE o.check_post_id = cp.id) AS officer_names
        FROM check_posts cp ORDER BY cp.code
    """)
    recent_checks = query("""
        SELECT v.*, cp.code AS post_code, cp.name AS post_name, o.name AS officer_name
        FROM vehicle_checks v
        JOIN check_posts cp ON cp.id = v.check_post_id
        JOIN officers o ON o.id = v.officer_id
        ORDER BY v.checked_at DESC, v.id DESC LIMIT 5
    """)
    return render_template("dashboard_senior.html", stats=stats, recent_activity=recent_activity,
                           latest_alerts=latest_alerts, posts=posts, days=14,
                           recent_checks=recent_checks)


@app.route("/officer/dashboard")
@role_required("officer")
def officer_dashboard():
    post_id = officer_post_id()
    post = None
    if post_id:
        post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    officer_id = session.get("officer_id") or 0
    my_stats = query_one("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN status='Pending' THEN 1 ELSE 0 END)   AS pending,
               SUM(CASE WHEN status='Submitted' THEN 1 ELSE 0 END) AS submitted,
               SUM(CASE WHEN status='Reviewed' THEN 1 ELSE 0 END)  AS reviewed
        FROM reports WHERE officer_id = ?
    """, (officer_id,))
    my_reports = query("""
        SELECT r.*, cp.name AS post_name FROM reports r
        JOIN check_posts cp ON cp.id = r.check_post_id
        WHERE r.officer_id = ? ORDER BY r.report_date DESC, r.id DESC LIMIT 6
    """, (officer_id,))
    alerts = query("""
        SELECT * FROM alerts WHERE check_post_id IS ? OR check_post_id IS NULL
        ORDER BY is_read ASC, created_at DESC LIMIT 5
    """, (post_id,))
    my_checks = query("""
        SELECT v.*, cp.code AS post_code, cp.name AS post_name, o.name AS officer_name
        FROM vehicle_checks v
        JOIN check_posts cp ON cp.id = v.check_post_id
        JOIN officers o ON o.id = v.officer_id
        WHERE v.officer_id = ? OR v.check_post_id IS ?
        ORDER BY v.checked_at DESC, v.id DESC LIMIT 6
    """, (officer_id, post_id))
    checks_today = query_one("""
        SELECT COUNT(*) AS n FROM vehicle_checks
        WHERE (officer_id = ? OR check_post_id IS ?) AND substr(checked_at,1,10) = ?
    """, (officer_id, post_id, today_str()))["n"]
    return render_template("dashboard_officer.html", post=post, my_stats=my_stats,
                           my_reports=my_reports, alerts=alerts, my_checks=my_checks,
                           checks_today=checks_today, officer=my_officer())


# ---------------------------------------------------------------------------
# Check post management (SP and Dy.SP manage, PSI reads)
# ---------------------------------------------------------------------------
def station_names():
    return [r["police_station"] for r in
            query("SELECT DISTINCT police_station FROM check_posts ORDER BY police_station")]


def post_options():
    return query("SELECT id, code, name FROM check_posts ORDER BY code")


def read_check_post_form():
    data = {
        "code": (request.form.get("code") or "").strip().upper(),
        "name": (request.form.get("name") or "").strip(),
        "location": (request.form.get("location") or "").strip(),
        "latitude": (request.form.get("latitude") or "").strip(),
        "longitude": (request.form.get("longitude") or "").strip(),
        "police_station": (request.form.get("police_station") or "").strip(),
        "contact_number": (request.form.get("contact_number") or "").strip(),
        "status": (request.form.get("status") or "").strip(),
        "notes": (request.form.get("notes") or "").strip(),
    }
    errors = []
    if not data["code"]:
        errors.append("Check post ID is required, for example CP-13.")
    if not data["name"]:
        errors.append("Check post name is required.")
    if not data["location"]:
        errors.append("Location description is required.")
    if not data["police_station"]:
        errors.append("Police station jurisdiction is required.")
    if data["status"] not in POST_STATUSES:
        errors.append("Status must be Active, Inactive or Maintenance.")
    try:
        lat = float(data["latitude"])
        if not -90 <= lat <= 90:
            errors.append("Latitude must be between -90 and 90.")
    except ValueError:
        errors.append("Latitude must be a number, for example 13.9299.")
    try:
        lon = float(data["longitude"])
        if not -180 <= lon <= 180:
            errors.append("Longitude must be between -180 and 180.")
    except ValueError:
        errors.append("Longitude must be a number, for example 75.5681.")
    if data["contact_number"] and len(data["contact_number"]) < 6:
        errors.append("Contact number looks too short.")
    return data, errors


def alert_for_status(post, new_status):
    """Raise an alert when a post goes inactive or needs maintenance."""
    if new_status == "Inactive":
        execute("""INSERT INTO alerts (alert_type, message, priority, check_post_id, is_read, created_at)
                   VALUES (?,?,?,?,0,?)""",
                ("Inactive Check Post",
                 f"{post['code']} {post['name']} was marked inactive.", "High", post["id"], now_str()))
    elif new_status == "Maintenance":
        execute("""INSERT INTO alerts (alert_type, message, priority, check_post_id, is_read, created_at)
                   VALUES (?,?,?,?,0,?)""",
                ("Maintenance",
                 f"{post['code']} {post['name']} was marked under maintenance.", "Medium", post["id"], now_str()))


@app.route("/check-posts")
@role_required("district")
def check_posts():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    station = (request.args.get("station") or "").strip()
    page = int_arg("page", 1)

    where, args = ["1=1"], []
    if q:
        where.append("""(cp.code LIKE ? OR cp.name LIKE ? OR cp.location LIKE ?
                         OR cp.police_station LIKE ? OR cp.contact_number LIKE ?
                         OR EXISTS (SELECT 1 FROM officers o WHERE o.check_post_id = cp.id AND o.name LIKE ?))""")
        args += [f"%{q}%"] * 6
    if status:
        where.append("cp.status = ?")
        args.append(status)
    if station:
        where.append("cp.police_station = ?")
        args.append(station)
    clause = " AND ".join(where)

    rows, pager = paginate(
        f"""SELECT cp.*,
                   (SELECT GROUP_CONCAT(o.name, ', ') FROM officers o WHERE o.check_post_id = cp.id) AS officer_names,
                   (SELECT COUNT(*) FROM officers o WHERE o.check_post_id = cp.id) AS officer_count,
                   (SELECT COUNT(*) FROM reports r WHERE r.check_post_id = cp.id) AS report_count,
                   (SELECT COUNT(*) FROM vehicle_checks v WHERE v.check_post_id = cp.id) AS check_count
            FROM check_posts cp WHERE {clause} ORDER BY cp.code""",
        f"SELECT COUNT(*) AS n FROM check_posts cp WHERE {clause}",
        args, page, app.config["PER_PAGE"])

    return render_template("check_posts.html", posts=rows, pager=pager, q=q, status=status,
                           station=station, stations=station_names(), statuses=POST_STATUSES,
                           manage=can("manage"))


@app.route("/check-posts/add", methods=["GET", "POST"])
@role_required("manage")
def check_post_add():
    form = {"status": "Active"}
    if request.method == "POST":
        form, errors = read_check_post_form()
        if not errors and query_one("SELECT id FROM check_posts WHERE code = ?", (form["code"],)):
            errors.append(f"Check post ID {form['code']} is already in use.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            post_id = execute("""INSERT INTO check_posts
                (code, name, location, latitude, longitude, police_station, contact_number,
                 status, notes, last_updated, is_demo) VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
                (form["code"], form["name"], form["location"], float(form["latitude"]),
                 float(form["longitude"]), form["police_station"], form["contact_number"],
                 form["status"], form["notes"], now_str()))
            log_activity("checkpost_created", f"New check post {form['code']} {form['name']} registered", post_id)
            alert_for_status({"id": post_id, "code": form["code"], "name": form["name"]}, form["status"])
            flash(f"Check post {form['code']} added.", "success")
            return redirect(url_for("check_post_view", post_id=post_id))
    return render_template("check_post_form.html", mode="add", form=form,
                           statuses=POST_STATUSES, stations=station_names())


@app.route("/check-posts/<int:post_id>")
@role_required("district")
def check_post_view(post_id):
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    if not post:
        abort(404)
    officers = query("SELECT * FROM officers WHERE check_post_id = ? ORDER BY name", (post_id,))
    reports = query("""SELECT r.*, o.name AS officer_name FROM reports r
                       JOIN officers o ON o.id = r.officer_id
                       WHERE r.check_post_id = ? ORDER BY r.report_date DESC, r.id DESC LIMIT 10""", (post_id,))
    alerts = query("SELECT * FROM alerts WHERE check_post_id = ? ORDER BY created_at DESC LIMIT 5", (post_id,))
    checks = query("""SELECT v.*, o.name AS officer_name FROM vehicle_checks v
                      JOIN officers o ON o.id = v.officer_id
                      WHERE v.check_post_id = ? ORDER BY v.checked_at DESC, v.id DESC LIMIT 5""", (post_id,))
    return render_template("check_post_view.html", post=post, officers=officers,
                           reports=reports, alerts=alerts, checks=checks, manage=can("manage"))


@app.route("/check-posts/<int:post_id>/edit", methods=["GET", "POST"])
@role_required("manage")
def check_post_edit(post_id):
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    if not post:
        abort(404)
    form = dict(post)
    if request.method == "POST":
        form, errors = read_check_post_form()
        clash = query_one("SELECT id FROM check_posts WHERE code = ? AND id <> ?", (form["code"], post_id))
        if clash:
            errors.append(f"Check post ID {form['code']} is already in use.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            execute("""UPDATE check_posts SET code=?, name=?, location=?, latitude=?, longitude=?,
                       police_station=?, contact_number=?, status=?, notes=?, last_updated=?
                       WHERE id=?""",
                    (form["code"], form["name"], form["location"], float(form["latitude"]),
                     float(form["longitude"]), form["police_station"], form["contact_number"],
                     form["status"], form["notes"], now_str(), post_id))
            if form["status"] != post["status"]:
                log_activity("checkpost_status",
                             f"{form['code']} {form['name']} status changed to {form['status']}", post_id)
                alert_for_status({"id": post_id, "code": form["code"], "name": form["name"]}, form["status"])
            else:
                log_activity("checkpost_updated", f"Check post {form['code']} {form['name']} details updated", post_id)
            flash("Check post updated.", "success")
            return redirect(url_for("check_post_view", post_id=post_id))
    return render_template("check_post_form.html", mode="edit", form=form, post=post,
                           statuses=POST_STATUSES, stations=station_names())


@app.route("/check-posts/<int:post_id>/delete", methods=["POST"])
@role_required("manage")
def check_post_delete(post_id):
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    if not post:
        abort(404)
    for row in query("SELECT photo_path FROM vehicle_checks WHERE check_post_id = ?", (post_id,)):
        delete_photo(row["photo_path"])
    execute("DELETE FROM check_posts WHERE id = ?", (post_id,))
    log_activity("checkpost_deleted", f"Check post {post['code']} {post['name']} removed", None)
    flash(f"Check post {post['code']} deleted. Officers assigned to it are now unassigned.", "success")
    return redirect(url_for("check_posts"))


# ---------------------------------------------------------------------------
# Officer management (SP and Dy.SP manage, PSI reads)
# ---------------------------------------------------------------------------
def read_officer_form():
    data = {
        "code": (request.form.get("code") or "").strip().upper(),
        "name": (request.form.get("name") or "").strip(),
        "designation": (request.form.get("designation") or "").strip(),
        "police_station": (request.form.get("police_station") or "").strip(),
        "contact_number": (request.form.get("contact_number") or "").strip(),
        "duty_status": (request.form.get("duty_status") or "").strip(),
        "check_post_id": (request.form.get("check_post_id") or "").strip(),
    }
    errors = []
    if not data["code"]:
        errors.append("Officer ID is required, for example OFF-15.")
    if not data["name"]:
        errors.append("Officer name is required.")
    if not data["designation"]:
        errors.append("Designation is required.")
    if not data["police_station"]:
        errors.append("Police station is required.")
    if data["duty_status"] not in DUTY_STATUSES:
        errors.append("Duty status must be On Duty, Off Duty or Leave.")
    if data["contact_number"] and (not data["contact_number"].isdigit() or len(data["contact_number"]) != 10):
        errors.append("Contact number should be 10 digits.")
    return data, errors


@app.route("/officers")
@role_required("district")
def officers():
    q = (request.args.get("q") or "").strip()
    duty = (request.args.get("duty") or "").strip()
    station = (request.args.get("station") or "").strip()
    assigned = (request.args.get("assigned") or "").strip()
    page = int_arg("page", 1)

    where, args = ["1=1"], []
    if q:
        where.append("(o.code LIKE ? OR o.name LIKE ? OR o.police_station LIKE ? OR o.contact_number LIKE ? OR cp.code LIKE ?)")
        args += [f"%{q}%"] * 5
    if duty:
        where.append("o.duty_status = ?")
        args.append(duty)
    if station:
        where.append("o.police_station = ?")
        args.append(station)
    if assigned == "yes":
        where.append("o.check_post_id IS NOT NULL")
    elif assigned == "no":
        where.append("o.check_post_id IS NULL")
    clause = " AND ".join(where)

    rows, pager = paginate(
        f"""SELECT o.*, cp.code AS post_code, cp.name AS post_name
            FROM officers o LEFT JOIN check_posts cp ON cp.id = o.check_post_id
            WHERE {clause} ORDER BY o.code""",
        f"""SELECT COUNT(*) AS n FROM officers o
            LEFT JOIN check_posts cp ON cp.id = o.check_post_id WHERE {clause}""",
        args, page, app.config["PER_PAGE"])

    stations = [r["police_station"] for r in
                query("SELECT DISTINCT police_station FROM officers ORDER BY police_station")]
    return render_template("officers.html", officers=rows, pager=pager, q=q, duty=duty,
                           station=station, assigned=assigned, stations=stations,
                           duties=DUTY_STATUSES, manage=can("manage"))


@app.route("/officers/add", methods=["GET", "POST"])
@role_required("manage")
def officer_add():
    form = {"duty_status": "On Duty"}
    if request.method == "POST":
        form, errors = read_officer_form()
        if not errors and query_one("SELECT id FROM officers WHERE code = ?", (form["code"],)):
            errors.append(f"Officer ID {form['code']} is already in use.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            post_id = int(form["check_post_id"]) if form["check_post_id"].isdigit() else None
            officer_id = execute("""INSERT INTO officers
                (code, name, designation, police_station, contact_number, duty_status, check_post_id, created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (form["code"], form["name"], form["designation"], form["police_station"],
                 form["contact_number"], form["duty_status"], post_id, now_str()))
            link_officer_accounts()
            log_activity("officer_added", f"{form['name']} ({form['code']}) added to the district roll", post_id)
            if post_id:
                log_activity("officer_assigned", f"{form['name']} ({form['code']}) assigned to check post", post_id)
            flash(f"Officer {form['name']} added.", "success")
            return redirect(url_for("officer_view", officer_id=officer_id))
    return render_template("officer_form.html", mode="add", form=form, post_list=post_options(),
                           duties=DUTY_STATUSES, designations=DESIGNATIONS, stations=station_names())


@app.route("/officers/<int:officer_id>")
@role_required("district")
def officer_view(officer_id):
    officer = query_one("""SELECT o.*, cp.code AS post_code, cp.name AS post_name
                           FROM officers o LEFT JOIN check_posts cp ON cp.id = o.check_post_id
                           WHERE o.id = ?""", (officer_id,))
    if not officer:
        abort(404)
    reports = query("""SELECT r.*, cp.name AS post_name FROM reports r
                       JOIN check_posts cp ON cp.id = r.check_post_id
                       WHERE r.officer_id = ? ORDER BY r.report_date DESC LIMIT 10""", (officer_id,))
    checks = query("""SELECT v.*, cp.code AS post_code FROM vehicle_checks v
                      JOIN check_posts cp ON cp.id = v.check_post_id
                      WHERE v.officer_id = ? ORDER BY v.checked_at DESC, v.id DESC LIMIT 5""", (officer_id,))
    return render_template("officer_view.html", officer=officer, reports=reports, checks=checks,
                           manage=can("manage"))


@app.route("/officers/<int:officer_id>/edit", methods=["GET", "POST"])
@role_required("manage")
def officer_edit(officer_id):
    officer = query_one("SELECT * FROM officers WHERE id = ?", (officer_id,))
    if not officer:
        abort(404)
    form = dict(officer)
    form["check_post_id"] = str(officer["check_post_id"] or "")
    if request.method == "POST":
        form, errors = read_officer_form()
        clash = query_one("SELECT id FROM officers WHERE code = ? AND id <> ?", (form["code"], officer_id))
        if clash:
            errors.append(f"Officer ID {form['code']} is already in use.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            new_post = int(form["check_post_id"]) if form["check_post_id"].isdigit() else None
            execute("""UPDATE officers SET code=?, name=?, designation=?, police_station=?,
                       contact_number=?, duty_status=?, check_post_id=? WHERE id=?""",
                    (form["code"], form["name"], form["designation"], form["police_station"],
                     form["contact_number"], form["duty_status"], new_post, officer_id))
            link_officer_accounts()
            if new_post != officer["check_post_id"]:
                log_activity("officer_assigned", f"{form['name']} ({form['code']}) assignment changed", new_post)
            else:
                log_activity("officer_updated", f"Officer record {form['code']} updated", new_post)
            flash("Officer record updated.", "success")
            return redirect(url_for("officer_view", officer_id=officer_id))
    return render_template("officer_form.html", mode="edit", form=form, officer=officer,
                           post_list=post_options(), duties=DUTY_STATUSES,
                           designations=DESIGNATIONS, stations=station_names())


@app.route("/officers/<int:officer_id>/assign", methods=["GET", "POST"])
@role_required("manage")
def officer_assign(officer_id):
    officer = query_one("""SELECT o.*, cp.code AS post_code, cp.name AS post_name
                           FROM officers o LEFT JOIN check_posts cp ON cp.id = o.check_post_id
                           WHERE o.id = ?""", (officer_id,))
    if not officer:
        abort(404)
    if request.method == "POST":
        raw = (request.form.get("check_post_id") or "").strip()
        post_id = int(raw) if raw.isdigit() else None
        execute("UPDATE officers SET check_post_id = ? WHERE id = ?", (post_id, officer_id))
        link_officer_accounts()
        if post_id:
            post = query_one("SELECT code, name FROM check_posts WHERE id = ?", (post_id,))
            log_activity("officer_assigned",
                         f"{officer['name']} ({officer['code']}) assigned to {post['code']} {post['name']}", post_id)
            flash(f"{officer['name']} assigned to {post['code']} {post['name']}.", "success")
        else:
            log_activity("officer_updated", f"{officer['name']} ({officer['code']}) unassigned from check post", None)
            flash(f"{officer['name']} is now unassigned.", "info")
        return redirect(url_for("officer_view", officer_id=officer_id))
    return render_template("officer_assign.html", officer=officer, post_list=post_options())


@app.route("/officers/<int:officer_id>/delete", methods=["POST"])
@role_required("manage")
def officer_delete(officer_id):
    officer = query_one("SELECT * FROM officers WHERE id = ?", (officer_id,))
    if not officer:
        abort(404)
    for row in query("SELECT photo_path FROM vehicle_checks WHERE officer_id = ?", (officer_id,)):
        delete_photo(row["photo_path"])
    execute("DELETE FROM officers WHERE id = ?", (officer_id,))
    link_officer_accounts()
    log_activity("officer_removed", f"Officer {officer['name']} ({officer['code']}) removed from the roll", None)
    flash(f"Officer {officer['name']} removed. Their reports and vehicle checks were removed with them.", "success")
    return redirect(url_for("officers"))


# ---------------------------------------------------------------------------
# Vehicle checks
#
# The photo arrives as a compressed JPEG data URL from the browser (the page
# resizes it to 1280 pixels before sending). The bytes are written to
# static/uploads/vehicle_checks/ and only the path, size and pixel dimensions
# are kept in SQLite - never the image itself.
# ---------------------------------------------------------------------------
def image_size(data):
    """Read the pixel size of a JPEG or PNG without any third party library."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            return width, height
        if data[:2] == b"\xff\xd8":
            index = 2
            while index < len(data) - 9:
                if data[index] != 0xFF:
                    index += 1
                    continue
                marker = data[index + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    height = int.from_bytes(data[index + 5:index + 7], "big")
                    width = int.from_bytes(data[index + 7:index + 9], "big")
                    return width, height
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    index += 2
                    continue
                length = int.from_bytes(data[index + 2:index + 4], "big")
                index += 2 + max(length, 2)
    except (IndexError, ValueError):
        pass
    return 0, 0


def save_vehicle_photo(data_url):
    """Write the uploaded photo to disk. Returns (relative path, bytes, w, h)."""
    if not data_url:
        return None, 0, 0, 0
    match = re.match(r"^data:image/(jpeg|jpg|png|webp);base64,(.+)$", data_url, re.S)
    if not match:
        raise ValueError("The photo could not be read. Take the photo again.")
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception:
        raise ValueError("The photo could not be read. Take the photo again.")
    if not raw:
        raise ValueError("The photo was empty. Take it again.")
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("That photo is larger than 8 MB even after compression. Try a smaller one.")
    extension = "png" if match.group(1) == "png" else ("webp" if match.group(1) == "webp" else "jpg")
    name = "vc-{}-{}.{}".format(datetime.now().strftime("%Y%m%d%H%M%S%f"), secrets.token_hex(4), extension)
    full_path = os.path.join(UPLOAD_DIR, name)
    with open(full_path, "wb") as handle:
        handle.write(raw)
    width, height = image_size(raw)
    return f"uploads/vehicle_checks/{name}", len(raw), width, height


def delete_photo(relative_path):
    if not relative_path:
        return
    target = os.path.join(BASE_DIR, "static", relative_path.replace("/", os.sep))
    try:
        if os.path.isfile(target) and os.path.abspath(target).startswith(UPLOAD_DIR):
            os.remove(target)
    except OSError:
        pass


def parse_checked_at(value):
    value = (value or "").strip().replace("T", " ")
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value, pattern).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def vehicle_rows(where, args, page, per_page=None):
    per_page = per_page or app.config["PER_PAGE"]
    base = """FROM vehicle_checks v
              JOIN check_posts cp ON cp.id = v.check_post_id
              JOIN officers o ON o.id = v.officer_id
              WHERE """ + where
    rows, pager = paginate(
        f"""SELECT v.*, cp.code AS post_code, cp.name AS post_name,
                   o.name AS officer_name, o.code AS officer_code {base}
            ORDER BY v.checked_at DESC, v.id DESC""",
        f"SELECT COUNT(*) AS n {base}", args, page, per_page)
    return rows, pager


@app.route("/vehicle-checks")
@login_required
def vehicle_checks():
    q = (request.args.get("q") or "").strip()
    post = (request.args.get("post") or "").strip()
    vtype = (request.args.get("type") or "").strip()
    officer = (request.args.get("officer") or "").strip()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    page = int_arg("page", 1)

    where, args = ["1=1"], []
    if session.get("role") == "officer":
        where.append("(v.officer_id = ? OR v.check_post_id IS ?)")
        args += [session.get("officer_id") or 0, officer_post_id()]
    if q:
        where.append("""(v.vehicle_number LIKE ? OR v.vehicle_type LIKE ? OR v.remarks LIKE ?
                         OR cp.code LIKE ? OR cp.name LIKE ? OR o.name LIKE ?)""")
        args += [f"%{q}%"] * 6
    if post:
        where.append("v.check_post_id = ?")
        args.append(post)
    if vtype:
        where.append("v.vehicle_type = ?")
        args.append(vtype)
    if officer:
        where.append("v.officer_id = ?")
        args.append(officer)
    if date_from:
        where.append("substr(v.checked_at,1,10) >= ?")
        args.append(date_from)
    if date_to:
        where.append("substr(v.checked_at,1,10) <= ?")
        args.append(date_to)
    clause = " AND ".join(where)

    rows, pager = vehicle_rows(clause, args, page)
    total = query_one("SELECT COUNT(*) AS n FROM vehicle_checks")["n"]
    return render_template("vehicle_checks.html", checks=rows, pager=pager, q=q, post=post,
                           vtype=vtype, officer=officer, date_from=date_from, date_to=date_to,
                           posts=post_options(),
                           officers=query("SELECT id, name, code FROM officers ORDER BY name"),
                           types=VEHICLE_TYPES, total=total, can_add=can("field"),
                           manage=can("manage"))


@app.route("/vehicle-checks/add", methods=["GET", "POST"])
@role_required("field")
def vehicle_check_add():
    officer = my_officer()
    post_id = officer_post_id()
    blocked = None
    if session.get("role") == "officer":
        if not officer:
            blocked = ("Your officer record is not on the district roll yet",
                       "A vehicle check is filed by an officer against a check post, and "
                       f"{session.get('full_name')} is not listed as an officer yet. Ask an SP or Dy.SP to add "
                       "you under Officers with this exact name, then assign you to a check post.")
        elif not post_id:
            blocked = ("No check post assigned yet",
                       "A vehicle check has to be filed against a check post. Ask an SP or Dy.SP to assign "
                       "you to one, then come back to this page.")
    elif not query_one("SELECT COUNT(*) AS n FROM check_posts")["n"]:
        blocked = ("No check post registered yet",
                   "A vehicle check belongs to a check post. Add the first check post, then come back here.")
    elif not query_one("SELECT COUNT(*) AS n FROM officers")["n"]:
        blocked = ("No officer on the district roll yet",
                   "A vehicle check records which officer carried it out. Add the officer first, then come back here.")

    form = {"checked_at": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "check_post_id": str(post_id or ""),
            "officer_id": str((officer or {})["id"] if officer else "")}
    if request.method == "POST" and not blocked:
        form = {key: (request.form.get(key) or "").strip() for key in
                ("check_post_id", "vehicle_number", "vehicle_type", "officer_id", "checked_at", "remarks")}
        form["vehicle_number"] = re.sub(r"\s+", " ", form["vehicle_number"].upper())
        errors = []
        if session.get("role") == "officer":
            form["check_post_id"] = str(post_id)
            form["officer_id"] = str(officer["id"])
        if not form["check_post_id"].isdigit():
            errors.append("Choose the check post this vehicle was checked at.")
        if len(re.sub(r"[^A-Z0-9]", "", form["vehicle_number"])) < 4:
            errors.append("Enter the vehicle number, for example KA 14 AB 1234.")
        if form["vehicle_type"] not in VEHICLE_TYPES:
            errors.append("Choose the vehicle type.")
        if not form["officer_id"].isdigit():
            errors.append("Choose the officer who carried out the check.")
        checked_at = parse_checked_at(form["checked_at"])
        if not checked_at:
            errors.append("Enter the date and time of the check.")
        if form["check_post_id"].isdigit() and not query_one(
                "SELECT id FROM check_posts WHERE id = ?", (int(form["check_post_id"]),)):
            errors.append("That check post does not exist any more.")
        if form["officer_id"].isdigit() and not query_one(
                "SELECT id FROM officers WHERE id = ?", (int(form["officer_id"]),)):
            errors.append("That officer is not on the district roll.")
        if errors:
            for message in errors:
                flash(message, "danger")
        else:
            try:
                photo_path, photo_bytes, width, height = save_vehicle_photo(request.form.get("photo_data"))
            except ValueError as problem:
                flash(str(problem), "danger")
                photo_path = None
            if photo_path or not request.form.get("photo_data"):
                check_id = execute(
                    """INSERT INTO vehicle_checks (check_post_id, officer_id, vehicle_number, vehicle_type,
                           checked_at, remarks, photo_path, photo_bytes, photo_width, photo_height,
                           created_by, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (int(form["check_post_id"]), int(form["officer_id"]), form["vehicle_number"],
                     form["vehicle_type"], checked_at, form["remarks"] or None, photo_path,
                     photo_bytes, width, height, session.get("username"), now_str()))
                post = query_one("SELECT code, name FROM check_posts WHERE id = ?", (int(form["check_post_id"]),))
                log_activity("vehicle_check",
                             f"Vehicle {form['vehicle_number']} ({form['vehicle_type']}) checked at "
                             f"{post['code']} {post['name']}", check_post_id=int(form["check_post_id"]))
                flash(f"Vehicle check for {form['vehicle_number']} saved.", "success")
                return redirect(url_for("vehicle_check_view", check_id=check_id))

    return render_template("vehicle_check_form.html", form=form, posts=post_options(),
                           officers=query("SELECT id, name, code FROM officers ORDER BY name"),
                           types=VEHICLE_TYPES, blocked=blocked, officer=officer,
                           my_post=query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,)) if post_id else None,
                           is_officer=session.get("role") == "officer")


@app.route("/vehicle-checks/<int:check_id>")
@login_required
def vehicle_check_view(check_id):
    row = query_one("""SELECT v.*, cp.code AS post_code, cp.name AS post_name, cp.police_station,
                              o.name AS officer_name, o.code AS officer_code, o.designation
                       FROM vehicle_checks v
                       JOIN check_posts cp ON cp.id = v.check_post_id
                       JOIN officers o ON o.id = v.officer_id
                       WHERE v.id = ?""", (check_id,))
    if not row:
        abort(404)
    if session.get("role") == "officer":
        mine = row["officer_id"] == (session.get("officer_id") or 0) or row["check_post_id"] == officer_post_id()
        if not mine:
            abort(403)
    return render_template("vehicle_check_view.html", check=row,
                           can_delete=can("manage") or (
                               session.get("role") == "officer"
                               and row["officer_id"] == (session.get("officer_id") or 0)))


@app.route("/vehicle-checks/<int:check_id>/delete", methods=["POST"])
@login_required
def vehicle_check_delete(check_id):
    row = query_one("SELECT * FROM vehicle_checks WHERE id = ?", (check_id,))
    if not row:
        abort(404)
    allowed = can("manage") or (session.get("role") == "officer"
                                and row["officer_id"] == (session.get("officer_id") or 0))
    if not allowed:
        abort(403)
    delete_photo(row["photo_path"])
    execute("DELETE FROM vehicle_checks WHERE id = ?", (check_id,))
    log_activity("vehicle_check_deleted",
                 f"Vehicle check VC-{check_id:04d} for {row['vehicle_number']} deleted", row["check_post_id"])
    flash(f"Vehicle check for {row['vehicle_number']} deleted.", "success")
    return redirect(url_for("vehicle_checks"))


# ---------------------------------------------------------------------------
# Report management
# ---------------------------------------------------------------------------
def next_report_code():
    row = query_one("SELECT COALESCE(MAX(CAST(substr(code, 5) AS INTEGER)), 0) AS n FROM reports")
    return f"RPT-{row['n'] + 1:04d}"


def report_detail(report_id):
    return query_one("""SELECT r.*, cp.code AS post_code, cp.name AS post_name,
                               cp.police_station, o.name AS officer_name, o.code AS officer_code
                        FROM reports r
                        JOIN check_posts cp ON cp.id = r.check_post_id
                        JOIN officers o ON o.id = r.officer_id
                        WHERE r.id = ?""", (report_id,))


@app.route("/reports")
@role_required("district")
def reports():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    status = (request.args.get("status") or "").strip()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    page = int_arg("page", 1)

    where, args = ["1=1"], []
    if q:
        where.append("(r.code LIKE ? OR r.description LIKE ? OR cp.name LIKE ? OR o.name LIKE ?)")
        args += [f"%{q}%"] * 4
    if category:
        where.append("r.category = ?")
        args.append(category)
    if status:
        where.append("r.status = ?")
        args.append(status)
    if date_from:
        where.append("r.report_date >= ?")
        args.append(date_from)
    if date_to:
        where.append("r.report_date <= ?")
        args.append(date_to)
    clause = " AND ".join(where)

    base = f"""FROM reports r
               JOIN check_posts cp ON cp.id = r.check_post_id
               JOIN officers o ON o.id = r.officer_id
               WHERE {clause}"""
    rows, pager = paginate(
        f"""SELECT r.*, cp.name AS post_name, cp.code AS post_code, o.name AS officer_name {base}
            ORDER BY r.report_date DESC, r.id DESC""",
        f"SELECT COUNT(*) AS n {base}", args, page, app.config["PER_PAGE"])

    counts = query_one("""SELECT
        SUM(CASE WHEN status='Pending' THEN 1 ELSE 0 END) AS pending,
        SUM(CASE WHEN status='Submitted' THEN 1 ELSE 0 END) AS submitted,
        SUM(CASE WHEN status='Reviewed' THEN 1 ELSE 0 END) AS reviewed,
        COUNT(*) AS total FROM reports""")
    return render_template("reports.html", reports=rows, pager=pager, q=q, category=category,
                           status=status, date_from=date_from, date_to=date_to,
                           categories=REPORT_CATEGORIES, statuses=REPORT_STATUSES, counts=counts)


@app.route("/reports/export.csv")
@role_required("district")
def reports_export():
    rows = query("""SELECT r.code, r.report_date, cp.code AS post_code, cp.name AS post_name,
                           o.name AS officer_name, r.category, r.status, r.description,
                           r.reviewed_by, r.reviewed_at
                    FROM reports r
                    JOIN check_posts cp ON cp.id = r.check_post_id
                    JOIN officers o ON o.id = r.officer_id
                    ORDER BY r.report_date DESC, r.id DESC""")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Report ID", "Report Date", "Check Post ID", "Check Post", "Officer",
                     "Category", "Status", "Description", "Reviewed By", "Reviewed At"])
    for r in rows:
        writer.writerow([r["code"], r["report_date"], r["post_code"], r["post_name"],
                         r["officer_name"], r["category"], r["status"], r["description"],
                         r["reviewed_by"] or "", r["reviewed_at"] or ""])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=reports_export.csv"})


@app.route("/reports/<int:report_id>")
@login_required
def report_view(report_id):
    report = report_detail(report_id)
    if not report:
        abort(404)
    if session.get("role") == "officer" and report["officer_id"] != session.get("officer_id"):
        abort(403)
    return render_template("report_view.html", report=report, statuses=REPORT_STATUSES,
                           can_review=can("review"))


@app.route("/reports/<int:report_id>/print")
@login_required
def report_print(report_id):
    report = report_detail(report_id)
    if not report:
        abort(404)
    if session.get("role") == "officer" and report["officer_id"] != session.get("officer_id"):
        abort(403)
    return render_template("report_print.html", report=report)


@app.route("/reports/<int:report_id>/review", methods=["POST"])
@role_required("review")
def report_review(report_id):
    report = query_one("SELECT * FROM reports WHERE id = ?", (report_id,))
    if not report:
        abort(404)
    status = (request.form.get("status") or "").strip()
    notes = (request.form.get("review_notes") or "").strip()
    if status not in REPORT_STATUSES:
        flash("Choose a valid report status.", "danger")
        return redirect(url_for("report_view", report_id=report_id))
    reviewed_by = session.get("full_name") if status == "Reviewed" else None
    reviewed_at = now_str() if status == "Reviewed" else None
    execute("""UPDATE reports SET status=?, review_notes=?, reviewed_by=?, reviewed_at=? WHERE id=?""",
            (status, notes or None, reviewed_by, reviewed_at, report_id))
    log_activity("report_reviewed", f"Report {report['code']} marked {status}", report["check_post_id"])
    flash(f"Report {report['code']} updated to {status}.", "success")
    return redirect(url_for("report_view", report_id=report_id))


@app.route("/officer/reports")
@role_required("officer")
def officer_reports():
    page = int_arg("page", 1)
    status = (request.args.get("status") or "").strip()
    where = ["r.officer_id = ?"]
    args = [session.get("officer_id") or 0]
    if status:
        where.append("r.status = ?")
        args.append(status)
    clause = " AND ".join(where)
    base = f"""FROM reports r JOIN check_posts cp ON cp.id = r.check_post_id WHERE {clause}"""
    rows, pager = paginate(
        f"SELECT r.*, cp.name AS post_name, cp.code AS post_code {base} ORDER BY r.report_date DESC, r.id DESC",
        f"SELECT COUNT(*) AS n {base}", args, page, app.config["PER_PAGE"])
    return render_template("officer_reports.html", reports=rows, pager=pager,
                           status=status, statuses=REPORT_STATUSES)


@app.route("/officer/reports/new", methods=["GET", "POST"])
@role_required("officer")
def report_new():
    post_id = officer_post_id()
    if not post_id:
        flash("You are not assigned to a check post yet, so a report cannot be filed. "
              "Ask an SP or Dy.SP to assign you.", "warning")
        return redirect(url_for("officer_dashboard"))
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    form = {"report_date": today_str(), "category": "Daily Status Report", "status": "Submitted"}
    if request.method == "POST":
        form = {
            "report_date": (request.form.get("report_date") or "").strip(),
            "category": (request.form.get("category") or "").strip(),
            "description": (request.form.get("description") or "").strip(),
            "status": (request.form.get("status") or "Submitted").strip(),
        }
        errors = []
        try:
            datetime.strptime(form["report_date"], "%Y-%m-%d")
        except ValueError:
            errors.append("Report date must be a valid date.")
        if form["category"] not in REPORT_CATEGORIES:
            errors.append("Choose a valid report category.")
        if form["status"] not in ("Pending", "Submitted"):
            errors.append("A report can be saved as Pending or submitted.")
        if len(form["description"]) < 15:
            errors.append("Describe what happened in at least 15 characters, so the senior officer can act on it.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            code = next_report_code()
            report_id = execute("""INSERT INTO reports
                (code, check_post_id, officer_id, report_date, category, description, status, created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (code, post_id, session.get("officer_id"), form["report_date"], form["category"],
                 form["description"], form["status"], now_str()))
            log_activity("report_submitted",
                         f"{code} filed for {post['code']} {post['name']} ({form['category']})", post_id)
            flash(f"Report {code} {'saved as pending' if form['status'] == 'Pending' else 'submitted'}.",
                  "success")
            return redirect(url_for("report_view", report_id=report_id))
    return render_template("report_form.html", post=post, form=form,
                           categories=REPORT_CATEGORIES)


@app.route("/officer/check-post")
@role_required("officer")
def officer_check_post():
    post_id = officer_post_id()
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,)) if post_id else None
    officers = query("SELECT * FROM officers WHERE check_post_id = ? ORDER BY name", (post_id,)) if post_id else []
    reports = query("""SELECT r.*, o.name AS officer_name FROM reports r
                       JOIN officers o ON o.id = r.officer_id
                       WHERE r.check_post_id = ? ORDER BY r.report_date DESC LIMIT 8""", (post_id,)) if post_id else []
    checks = query("""SELECT v.*, o.name AS officer_name FROM vehicle_checks v
                      JOIN officers o ON o.id = v.officer_id
                      WHERE v.check_post_id = ? ORDER BY v.checked_at DESC LIMIT 5""", (post_id,)) if post_id else []
    return render_template("officer_check_post.html", post=post, officers=officers,
                           reports=reports, statuses=POST_STATUSES, checks=checks)


@app.route("/officer/check-post/status", methods=["POST"])
@role_required("officer")
def officer_update_status():
    post_id = officer_post_id()
    if not post_id:
        flash("You are not assigned to a check post.", "warning")
        return redirect(url_for("officer_dashboard"))
    status = (request.form.get("status") or "").strip()
    if status not in POST_STATUSES:
        flash("Choose a valid check post status.", "danger")
        return redirect(url_for("officer_check_post"))
    post = query_one("SELECT * FROM check_posts WHERE id = ?", (post_id,))
    execute("UPDATE check_posts SET status = ?, last_updated = ? WHERE id = ?", (status, now_str(), post_id))
    log_activity("checkpost_status", f"{post['code']} {post['name']} status changed to {status}", post_id)
    alert_for_status(post, status)
    flash(f"{post['code']} {post['name']} is now marked {status}.", "success")
    return redirect(url_for("officer_check_post"))


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
@app.route("/alerts")
@login_required
def alerts():
    alert_type = (request.args.get("type") or "").strip()
    priority = (request.args.get("priority") or "").strip()
    read_state = (request.args.get("read") or "").strip()
    page = int_arg("page", 1)

    where, args = ["1=1"], []
    if session.get("role") == "officer":
        where.append("(a.check_post_id IS ? OR a.check_post_id IS NULL)")
        args.append(officer_post_id())
    if alert_type:
        where.append("a.alert_type = ?")
        args.append(alert_type)
    if priority:
        where.append("a.priority = ?")
        args.append(priority)
    if read_state == "unread":
        where.append("a.is_read = 0")
    elif read_state == "read":
        where.append("a.is_read = 1")
    clause = " AND ".join(where)

    base = f"""FROM alerts a LEFT JOIN check_posts cp ON cp.id = a.check_post_id WHERE {clause}"""
    rows, pager = paginate(
        f"""SELECT a.*, cp.code AS post_code, cp.name AS post_name {base}
            ORDER BY a.is_read ASC, CASE a.priority WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
                     WHEN 'Medium' THEN 3 ELSE 4 END, a.created_at DESC""",
        f"SELECT COUNT(*) AS n {base}", args, page, 12)
    scope = "FROM alerts WHERE 1=1"
    scope_args = []
    if session.get("role") == "officer":
        scope = "FROM alerts WHERE (check_post_id IS ? OR check_post_id IS NULL)"
        scope_args = [officer_post_id()]
    counts = query_one(f"""SELECT COUNT(*) AS total,
        SUM(CASE WHEN is_read=0 THEN 1 ELSE 0 END) AS unread,
        SUM(CASE WHEN priority='Critical' AND is_read=0 THEN 1 ELSE 0 END) AS critical {scope}""",
        tuple(scope_args))
    return render_template("alerts.html", alerts=rows, pager=pager, counts=counts,
                           alert_type=alert_type, priority=priority, read_state=read_state,
                           types=ALERT_TYPES, priorities=PRIORITIES,
                           district=can("district"))


@app.route("/alerts/<int:alert_id>/toggle", methods=["POST"])
@login_required
def alert_toggle(alert_id):
    alert = query_one("SELECT * FROM alerts WHERE id = ?", (alert_id,))
    if not alert:
        abort(404)
    if session.get("role") == "officer" and alert["check_post_id"] not in (None, officer_post_id()):
        abort(403)
    new_state = 0 if alert["is_read"] else 1
    execute("UPDATE alerts SET is_read = ? WHERE id = ?", (new_state, alert_id))
    if new_state:
        log_activity("alert_acknowledged", f"Alert acknowledged: {alert['message']}", alert["check_post_id"])
    flash("Alert marked as read." if new_state else "Alert marked as unread.", "success")
    return redirect(request.referrer or url_for("alerts"))


@app.route("/alerts/read-all", methods=["POST"])
@role_required("district")
def alerts_read_all():
    execute("UPDATE alerts SET is_read = 1")
    log_activity("alert_acknowledged", "All alerts marked as read")
    flash("All alerts marked as read.", "success")
    return redirect(url_for("alerts"))


# ---------------------------------------------------------------------------
# GIS map
# ---------------------------------------------------------------------------
def posts_for_map(post_id=None):
    sql = """SELECT cp.*,
                    (SELECT GROUP_CONCAT(o.name, ', ') FROM officers o WHERE o.check_post_id = cp.id) AS officer_names,
                    (SELECT GROUP_CONCAT(o.contact_number, ', ') FROM officers o WHERE o.check_post_id = cp.id) AS officer_contacts,
                    (SELECT COUNT(*) FROM reports r WHERE r.check_post_id = cp.id) AS report_count,
                    (SELECT COUNT(*) FROM vehicle_checks v WHERE v.check_post_id = cp.id) AS check_count
             FROM check_posts cp"""
    args = ()
    if post_id:
        sql += " WHERE cp.id = ?"
        args = (post_id,)
    sql += " ORDER BY cp.code"
    return [dict(r) for r in query(sql, args)]


@app.route("/map")
@role_required("district")
def gis_map():
    stations = station_names()
    status_counts = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM check_posts GROUP BY status")}
    return render_template("map.html", map_data=posts_for_map(), stations=stations,
                           statuses=POST_STATUSES, district=SHIVAMOGGA_DISTRICT,
                           district_bounds=SHIVAMOGGA_BOUNDS,
                           status_counts={s: status_counts.get(s, 0) for s in POST_STATUSES},
                           manage=can("manage"))


# ---------------------------------------------------------------------------
# Analytics, workflow, activity, search
# ---------------------------------------------------------------------------
@app.route("/analytics")
@role_required("district")
def analytics():
    days = min(max(int_arg("days", 30), 7), 90)
    by_station = query("""SELECT police_station,
                                 COUNT(*) AS posts,
                                 SUM(CASE WHEN status='Active' THEN 1 ELSE 0 END) AS active
                          FROM check_posts GROUP BY police_station ORDER BY posts DESC""")
    by_category = query("""SELECT category, COUNT(*) AS n,
                                  SUM(CASE WHEN status='Reviewed' THEN 1 ELSE 0 END) AS reviewed
                           FROM reports GROUP BY category ORDER BY n DESC""")
    top_officers = query("""SELECT o.name, o.code, o.police_station, COUNT(r.id) AS reports
                            FROM officers o LEFT JOIN reports r ON r.officer_id = o.id
                            GROUP BY o.id ORDER BY reports DESC, o.name LIMIT 6""")
    by_vehicle = query("""SELECT vehicle_type, COUNT(*) AS n,
                                 SUM(CASE WHEN photo_path IS NOT NULL THEN 1 ELSE 0 END) AS with_photo
                          FROM vehicle_checks GROUP BY vehicle_type ORDER BY n DESC""")
    return render_template("analytics.html", days=days, by_station=by_station,
                           by_category=by_category, top_officers=top_officers,
                           by_vehicle=by_vehicle)


@app.route("/workflow")
@login_required
def workflow():
    return render_template("workflow.html")


@app.route("/activity")
@role_required("district")
def activity():
    page = int_arg("page", 1)
    action = (request.args.get("action") or "").strip()
    where, args = ["1=1"], []
    if action:
        where.append("a.action_type = ?")
        args.append(action)
    clause = " AND ".join(where)
    base = f"FROM activity_logs a WHERE {clause}"
    rows, pager = paginate(
        f"SELECT a.* FROM activity_logs a WHERE {clause} ORDER BY a.created_at DESC, a.id DESC",
        f"SELECT COUNT(*) AS n {base}", args, page, 20)
    actions = [r["action_type"] for r in query("SELECT DISTINCT action_type FROM activity_logs ORDER BY action_type")]
    return render_template("activity.html", rows=rows, pager=pager, action=action, actions=actions)


@app.route("/search")
@login_required
def search():
    q = (request.args.get("q") or "").strip()
    results = {"check_posts": [], "officers": [], "reports": [], "vehicle_checks": []}
    is_officer = session.get("role") == "officer"
    if q:
        like = f"%{q}%"
        post_clause = ""
        args_post = [like] * 4
        if is_officer:
            post_clause = " AND cp.id = ?"
            args_post.append(officer_post_id())
        results["check_posts"] = query(
            f"""SELECT cp.* FROM check_posts cp
                WHERE (cp.code LIKE ? OR cp.name LIKE ? OR cp.location LIKE ? OR cp.police_station LIKE ?)
                {post_clause} ORDER BY cp.code LIMIT 20""", tuple(args_post))

        if is_officer:
            results["officers"] = query(
                """SELECT o.*, cp.code AS post_code, cp.name AS post_name FROM officers o
                   LEFT JOIN check_posts cp ON cp.id = o.check_post_id
                   WHERE o.check_post_id = ? AND (o.code LIKE ? OR o.name LIKE ?) ORDER BY o.name""",
                (officer_post_id(), like, like))
            results["reports"] = query(
                """SELECT r.*, cp.name AS post_name FROM reports r
                   JOIN check_posts cp ON cp.id = r.check_post_id
                   WHERE r.officer_id = ? AND (r.code LIKE ? OR r.description LIKE ?)
                   ORDER BY r.report_date DESC LIMIT 20""",
                (session.get("officer_id") or 0, like, like))
            results["vehicle_checks"] = query(
                """SELECT v.*, cp.code AS post_code, o.name AS officer_name FROM vehicle_checks v
                   JOIN check_posts cp ON cp.id = v.check_post_id
                   JOIN officers o ON o.id = v.officer_id
                   WHERE (v.officer_id = ? OR v.check_post_id IS ?)
                     AND (v.vehicle_number LIKE ? OR v.vehicle_type LIKE ? OR v.remarks LIKE ?)
                   ORDER BY v.checked_at DESC LIMIT 20""",
                (session.get("officer_id") or 0, officer_post_id(), like, like, like))
        else:
            results["officers"] = query(
                """SELECT o.*, cp.code AS post_code, cp.name AS post_name FROM officers o
                   LEFT JOIN check_posts cp ON cp.id = o.check_post_id
                   WHERE (o.code LIKE ? OR o.name LIKE ? OR o.police_station LIKE ?)
                   ORDER BY o.code LIMIT 20""", (like, like, like))
            results["reports"] = query(
                """SELECT r.*, cp.name AS post_name, o.name AS officer_name FROM reports r
                   JOIN check_posts cp ON cp.id = r.check_post_id
                   JOIN officers o ON o.id = r.officer_id
                   WHERE (r.code LIKE ? OR r.description LIKE ? OR cp.name LIKE ? OR o.name LIKE ?)
                   ORDER BY r.report_date DESC LIMIT 20""", (like, like, like, like))
            results["vehicle_checks"] = query(
                """SELECT v.*, cp.code AS post_code, cp.name AS post_name, o.name AS officer_name
                   FROM vehicle_checks v
                   JOIN check_posts cp ON cp.id = v.check_post_id
                   JOIN officers o ON o.id = v.officer_id
                   WHERE (v.vehicle_number LIKE ? OR v.vehicle_type LIKE ? OR v.remarks LIKE ?
                          OR cp.name LIKE ? OR o.name LIKE ?)
                   ORDER BY v.checked_at DESC LIMIT 20""", (like, like, like, like, like))
    total = sum(len(v) for v in results.values())
    return render_template("search.html", q=q, results=results, total=total)


# ---------------------------------------------------------------------------
# Chart data API (all numbers come from the database)
# ---------------------------------------------------------------------------
@app.route("/api/charts")
@login_required
def api_charts():
    days = min(max(int_arg("days", 14), 7), 90)
    start_date = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    labels = [(datetime.now() - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d") for i in range(days)]

    status_rows = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM check_posts GROUP BY status")}
    post_status = {"labels": POST_STATUSES, "data": [status_rows.get(s, 0) for s in POST_STATUSES]}

    daily_rows = {r["d"]: r["n"] for r in query(
        """SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS n FROM activity_logs
           WHERE substr(created_at, 1, 10) >= ? GROUP BY d""", (start_date,))}
    daily_activity = {"labels": labels, "data": [daily_rows.get(d, 0) for d in labels]}

    officer_dates = [r["d"] for r in query(
        "SELECT substr(created_at, 1, 10) AS d FROM officers ORDER BY d")]
    deployment = [sum(1 for od in officer_dates if od <= d) for d in labels]

    station_rows = query("""SELECT police_station, COUNT(*) AS n FROM check_posts
                            GROUP BY police_station ORDER BY n DESC, police_station""")
    distribution = {"labels": [r["police_station"] for r in station_rows],
                    "data": [r["n"] for r in station_rows]}

    report_rows = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM reports GROUP BY status")}
    report_status = {"labels": REPORT_STATUSES,
                     "data": [report_rows.get(s, 0) for s in REPORT_STATUSES]}

    weeks, week_counts = [], []
    today = datetime.now().date()
    this_monday = today - timedelta(days=today.weekday())
    for i in range(7, -1, -1):
        week_start = this_monday - timedelta(weeks=i)
        week_end = week_start + timedelta(days=6)
        weeks.append(week_start.strftime("%d %b"))
        n = query_one("""SELECT COUNT(*) AS n FROM activity_logs
                         WHERE substr(created_at,1,10) BETWEEN ? AND ?""",
                      (week_start.strftime("%Y-%m-%d"), week_end.strftime("%Y-%m-%d")))["n"]
        week_counts.append(n)

    vehicle_rows = {r["t"]: r["n"] for r in query(
        "SELECT vehicle_type AS t, COUNT(*) AS n FROM vehicle_checks GROUP BY vehicle_type")}

    return jsonify({
        "days": days,
        "post_status": post_status,
        "daily_activity": daily_activity,
        "officer_deployment": {"labels": labels, "data": deployment},
        "post_distribution": distribution,
        "report_status": report_status,
        "weekly_trends": {"labels": weeks, "data": week_counts},
        "vehicle_types": {"labels": [t for t in VEHICLE_TYPES],
                          "data": [vehicle_rows.get(t, 0) for t in VEHICLE_TYPES]},
    })


# ---------------------------------------------------------------------------
# Demonstration reset and shared template values
# ---------------------------------------------------------------------------
@app.route("/demo/reset", methods=["POST"])
@role_required("manage")
def demo_reset():
    for row in query("SELECT photo_path FROM vehicle_checks"):
        delete_photo(row["photo_path"])
    for table in ("vehicle_checks", "activity_logs", "alerts", "reports"):
        execute(f"DELETE FROM {table}")
    execute("UPDATE officers SET check_post_id = NULL")
    execute("DELETE FROM officers")
    execute("DELETE FROM check_posts")
    execute("UPDATE users SET officer_id = NULL")
    flash("Every check post, officer, report, alert and vehicle check was cleared. "
          "The system is empty again and every count reads zero.", "success")
    return redirect(url_for("dashboard"))


@app.context_processor
def inject_globals():
    unread = 0
    if "user_id" in session:
        if session.get("role") == "officer":
            row = query_one("""SELECT COUNT(*) AS n FROM alerts
                               WHERE is_read = 0 AND (check_post_id IS ? OR check_post_id IS NULL)""",
                            (officer_post_id(),))
        else:
            row = query_one("SELECT COUNT(*) AS n FROM alerts WHERE is_read = 0")
        unread = row["n"] if row else 0
    return {
        "unread_alerts": unread,
        "current_year": datetime.now().year,
        "role_info": ROLE_INFO,
        "my_role": session.get("role"),
        "my_role_label": role_label(),
        "my_role_title": role_title(),
        "can_manage": can("manage"),
        "can_review": can("review"),
        "can_field": can("field"),
        "can_district": can("district"),
        "vehicle_types": VEHICLE_TYPES,
    }


# ---------------------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------------------
@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, title="That form could not be processed",
                           message=getattr(error, "description", "Please go back and try again.")), 400


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", code=403, title="Not available for your role",
                           message="This page belongs to a different role. A check post officer can use their own "
                                   "dashboard, their check post, their reports, their vehicle checks and their alerts. "
                                   "District pages belong to the SP, Dy.SP and PSI, and management pages to the SP and Dy.SP."), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, title="Page not found",
                           message="The record or page you asked for does not exist. It may have been deleted."), 404


@app.errorhandler(500)
def server_error(error):
    return render_template("error.html", code=500, title="Something went wrong",
                           message="The application hit an unexpected error. Go back to the dashboard and try again."), 500


# ---------------------------------------------------------------------------
# Start-up
# ---------------------------------------------------------------------------
def ensure_database():
    """Build an empty database if there is none. No sample data is ever added."""
    if not os.path.exists(app.config["DATABASE"]):
        create_empty_database(app.config["DATABASE"])
        print("No database found, so an empty one was created with the four login accounts.")
        print("Nothing else was added: every count starts at zero.")


if __name__ == "__main__":
    ensure_database()
    print("Election Check Post Command Centre")
    print("Open http://127.0.0.1:5000 in your browser. Press CTRL+C to stop.")
    app.run(debug=False, host="127.0.0.1", port=5000)
