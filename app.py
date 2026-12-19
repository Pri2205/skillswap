import functools
import hashlib
import os
import random
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()          # .env file se secrets padhta hai (local par)

import db              # load_dotenv ke BAAD import karna
import mailer
import milestones
from characters import CHARACTERS, CHARACTER_IDS

app = Flask(__name__, static_folder="Static")
app.secret_key = os.environ.get("SECRET_KEY", "")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY set nahi hai (.env file check karo)")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("RENDER") == "true",   # Render par https
)

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
SIGNUP_POINTS = 500
RESET_MINUTES = 30            # reset link kitni der chalega
RESET_MAX_PER_HOUR = 3        # ek account ke liye ghante mein kitni baar link maang sakte hain


# ---------- chhote helpers ----------
@app.context_processor
def inject_globals():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return {
        "csrf_token": session["csrf_token"],
        "current_user": session.get("user_name"),
        "current_character": session.get("character"),
    }


def check_csrf():
    sent = request.form.get("csrf_token", "")
    if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
        abort(400)


def make_referral_code():
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # confusing letters nahi
    return "SS" + "".join(secrets.choice(letters) for _ in range(6))


def log_in(user):
    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    session["character"] = user.get("character")
    session["csrf_token"] = secrets.token_hex(16)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def now_utc():
    return datetime.now(timezone.utc)


def send_reset_email(name, email, link):
    """Background mein chalta hai, taaki page ruke nahi."""
    try:
        if not mailer.is_configured():
            if app.debug:
                print(f"\n[RESET LINK] {email}\n{link}\n")     # sirf laptop par
            else:
                print("[MAIL] email setup nahi hai (BREVO_API_KEY ya MAIL_USER/MAIL_PASSWORD)")
            return
        subject, text, html = mailer.reset_email(name, link, RESET_MINUTES)
        mailer.send_mail(email, subject, text, html)
    except Exception as exc:
        print(f"[MAIL] reset email nahi gayi: {exc}")


# ---------- database ready karo ----------
try:
    db.init_db()
except db.DBError as exc:
    print(f"[DB] Table setup nahi hua: {exc}")


# ---------- login ke baad ke pages ke helpers ----------
def login_required(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        if not session.get("character"):
            return redirect(url_for("choose_character"))
        return view(*args, **kwargs)
    return wrapper


def month_seconds(user_id, info):
    row = db.one(
        "SELECT COALESCE(SUM(seconds), 0) AS total FROM activity_log "
        "WHERE user_id = ? AND day >= ? AND day < ?",
        [user_id, info["start"], info["next"]],
    )
    return int(row["total"]) if row else 0


def dash_context(user_id):
    """Navbar + milestone ke liye data. DB down ho to bhi page khule."""
    info = milestones.month_info(milestones.ist_now())
    skillpoints, seconds = None, 0
    counts = {"learn": 0, "teach": 0}
    try:
        row = db.one("SELECT skillpoints FROM users WHERE id = ?", [user_id])
        skillpoints = row["skillpoints"] if row else None
        seconds = month_seconds(user_id, info)
        for r in db.execute("SELECT kind, COUNT(*) AS n FROM user_skills WHERE user_id = ? GROUP BY kind",
                            [user_id])["rows"]:
            counts[r["kind"]] = r["n"]
    except db.DBError as exc:
        print(f"[DB] dash_context failed: {exc}")
    return {"skillpoints": skillpoints, "ms": milestones.progress(seconds), "counts": counts,
            "reset_text": info["reset_text"]}


def render_dash(template, page, status=200, **ctx):
    data = dash_context(session["user_id"])
    data.update(ctx)
    return render_template(template, page=page, **data), status


def award_milestones(user_id, info, total_seconds):
    """Naye tiers ka reward ek hi baar deta hai. Return: unlocked tiers ki list."""
    unlocked = []
    for tier in milestones.TIERS:
        if total_seconds < tier["hours"] * 3600:
            continue
        try:
            db.execute(
                "INSERT INTO milestone_claims (user_id, month, tier, points) VALUES (?, ?, ?, ?)",
                [user_id, info["month"], tier["id"], tier["points"]],
            )
        except db.UniqueError:
            continue                            # is mahine ka yeh reward mil chuka
        db.execute("UPDATE users SET skillpoints = skillpoints + ? WHERE id = ?",
                   [tier["points"], user_id])
        db.execute("INSERT INTO points_ledger (user_id, amount, reason) VALUES (?, ?, ?)",
                   [user_id, tier["points"], f"{tier['name']} milestone ({info['month']})"])
        unlocked.append({"id": tier["id"], "name": tier["name"], "points": tier["points"]})
    return unlocked


# ---------- pages ----------
@app.route("/")
def home():
    if session.get("user_id") and session.get("character"):
        return redirect(url_for("app_home"))
    skillpoints = None
    if session.get("user_id"):
        try:
            row = db.one("SELECT skillpoints FROM users WHERE id = ?", [session["user_id"]])
            if row:
                skillpoints = row["skillpoints"] if isinstance(row, dict) else row[0]
        except Exception:
            skillpoints = None      # DB down ho to bhi homepage khule
    return render_template("home.html", skillpoints=skillpoints)


@app.route("/faq")
def faq():
    return render_template("faq.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html", form={}, notice="")

    check_csrf()
    form = request.form
    name = " ".join(form.get("name", "").split())
    email = form.get("email", "").strip().lower()
    phone = form.get("phone", "").strip()
    password = form.get("password", "")
    confirm = form.get("confirm", "")
    referral = form.get("referral", "").strip().upper()

    error = None
    if len(name) < 2:
        error = "Please enter your full name."
    elif not EMAIL_RE.match(email):
        error = "Please enter a valid email address."
    elif not PHONE_RE.match(phone):
        error = "Phone number must be 10 digits and start with 6, 7, 8 or 9."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif password != confirm:
        error = "Passwords do not match."

    referrer_id = None
    if not error and referral:
        try:
            referrer = db.one("SELECT id FROM users WHERE referral_code = ?", [referral])
        except db.DBError:
            referrer = None
        if referrer:
            referrer_id = referrer["id"]
        else:
            error = "That referral code is not valid. Leave it empty if you don't have one."

    if error:
        return render_template("register.html", form=form, notice=error), 400

    password_hash = generate_password_hash(password)
    try:
        for _ in range(5):                      # referral code takra jaye to dobara
            try:
                result = db.execute(
                    "INSERT INTO users (name, email, phone, password_hash, skillpoints, "
                    "referral_code, referred_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [name, email, phone, password_hash, SIGNUP_POINTS,
                     make_referral_code(), referrer_id],
                )
                break
            except db.UniqueError as exc:
                if exc.column == "email":
                    return render_template(
                        "register.html", form=form,
                        notice="An account with this email already exists. Try signing in."), 409
                if exc.column == "phone":
                    return render_template(
                        "register.html", form=form,
                        notice="An account with this phone number already exists. Try signing in."), 409
                # referral_code takraya -> loop dobara chalega
        else:
            raise db.DBError("referral code nahi ban paya")
    except db.DBError as exc:
        print(f"[DB] register failed: {exc}")
        return render_template(
            "register.html", form=form,
            notice="Something went wrong on our side. Please try again in a minute."), 500

    try:
        db.execute("INSERT INTO points_ledger (user_id, amount, reason) VALUES (?, ?, ?)",
                   [result["last_id"], SIGNUP_POINTS, "Welcome bonus"])
    except db.DBError as exc:
        print(f"[DB] ledger insert failed: {exc}")

    log_in({"id": result["last_id"], "name": name})
    return redirect(url_for("choose_character"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        notice = "Password updated. Please sign in with your new password." if request.args.get("reset") else ""
        return render_template("login.html", form={}, notice=notice)

    check_csrf()
    identifier = request.form.get("identifier", "").strip()
    password = request.form.get("password", "")

    try:
        if "@" in identifier:
            user = db.one("SELECT * FROM users WHERE email = ?", [identifier.lower()])
        else:
            user = db.one("SELECT * FROM users WHERE phone = ?", [identifier])
    except db.DBError as exc:
        print(f"[DB] login failed: {exc}")
        return render_template(
            "login.html", form=request.form,
            notice="Something went wrong on our side. Please try again in a minute."), 500

    if not user or not check_password_hash(user["password_hash"], password):
        return render_template(
            "login.html", form=request.form,
            notice="Incorrect email / phone or password."), 401

    log_in(user)
    if not user.get("character"):
        return redirect(url_for("choose_character"))
    return redirect(url_for("app_home"))


# ---------- forgot / reset password ----------
@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "GET":
        return render_template("forgot.html", form={}, notice="", sent=False)

    check_csrf()
    email = request.form.get("email", "").strip().lower()
    if not EMAIL_RE.match(email):
        return render_template("forgot.html", form=request.form,
                               notice="Please enter the email you signed up with.", sent=False), 400

    try:
        user = db.one("SELECT id, name, email FROM users WHERE email = ?", [email])
        if user:
            hour_ago = (now_utc() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
            recent = db.one("SELECT COUNT(*) AS n FROM password_resets "
                            "WHERE user_id = ? AND created_at > ?", [user["id"], hour_ago])
            if recent and recent["n"] >= RESET_MAX_PER_HOUR:
                user = None            # bahut baar maanga: chup-chaap email nahi bhejte
        if user:
            # purane links band karo (row rakhte hain taaki ginti ho sake)
            db.execute("UPDATE password_resets SET expires_at = '2000-01-01T00:00:00+00:00' "
                       "WHERE user_id = ?", [user["id"]])
            db.execute("DELETE FROM password_resets WHERE created_at < ?",
                       [(now_utc() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")])
            token = secrets.token_urlsafe(32)
            expires = (now_utc() + timedelta(minutes=RESET_MINUTES)).isoformat()
            db.execute("INSERT INTO password_resets (user_id, token_hash, expires_at, created_at) "
                       "VALUES (?, ?, ?, ?)",
                       [user["id"], hash_token(token), expires,
                        now_utc().strftime("%Y-%m-%d %H:%M:%S")])
            base = os.environ.get("SITE_URL", "").strip().rstrip("/") or request.url_root.rstrip("/")
            link = f"{base}/reset/{token}"
            threading.Thread(target=send_reset_email,
                             args=(user["name"], user["email"], link), daemon=True).start()
    except db.DBError as exc:
        print(f"[DB] forgot failed: {exc}")
        return render_template("forgot.html", form=request.form,
                               notice="Something went wrong on our side. Please try again in a minute.",
                               sent=False), 500

    # account ho ya na ho, jawab ek jaisa (taaki koi email check na kar sake)
    return render_template("forgot.html", form={}, notice="", sent=True)


def find_reset(token):
    """Token sahi aur expire nahi hua to row, warna None."""
    row = db.one("SELECT id, user_id, expires_at FROM password_resets WHERE token_hash = ?",
                 [hash_token(token)])
    if not row:
        return None
    try:
        if datetime.fromisoformat(row["expires_at"]) < now_utc():
            return None
    except ValueError:
        return None
    return row


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        row = find_reset(token)
    except db.DBError as exc:
        print(f"[DB] reset lookup failed: {exc}")
        return render_template("reset.html", token=token, valid=True, notice=
                               "Something went wrong on our side. Please try again in a minute."), 500
    if not row:
        return render_template("reset.html", token=token, valid=False, notice=""), 400

    if request.method == "GET":
        return render_template("reset.html", token=token, valid=True, notice="")

    check_csrf()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    if len(password) < 8:
        return render_template("reset.html", token=token, valid=True,
                               notice="Password must be at least 8 characters."), 400
    if password != confirm:
        return render_template("reset.html", token=token, valid=True,
                               notice="Passwords do not match."), 400

    try:
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                   [generate_password_hash(password), row["user_id"]])
        db.execute("DELETE FROM password_resets WHERE user_id = ?", [row["user_id"]])
    except db.DBError as exc:
        print(f"[DB] reset failed: {exc}")
        return render_template("reset.html", token=token, valid=True, notice=
                               "Something went wrong on our side. Please try again in a minute."), 500
    return redirect(url_for("login", reset=1))


@app.route("/choose-character", methods=["GET", "POST"])
def choose_character():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()
        choice = request.form.get("character", "")
        if choice not in CHARACTER_IDS:
            return render_template("choose_character.html", characters=CHARACTERS,
                                   selected=session.get("character"),
                                   notice="Please pick one of the characters."), 400
        try:
            db.execute("UPDATE users SET character = ? WHERE id = ?", [choice, user_id])
        except db.DBError as exc:
            print(f"[DB] choose_character failed: {exc}")
            return render_template("choose_character.html", characters=CHARACTERS,
                                   selected=session.get("character"),
                                   notice="Something went wrong on our side. Please try again."), 500
        session["character"] = choice
        return redirect(url_for("app_home"))

    return render_template("choose_character.html", characters=CHARACTERS,
                           selected=session.get("character"), notice="")


@app.route("/change-character", methods=["GET", "POST"])
def change_character():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    def page(notice="", status=200):
        return render_template("change_character.html", characters=CHARACTERS,
                               selected=session.get("character"), notice=notice), status

    if request.method == "POST":
        check_csrf()
        choice = request.form.get("character", "")
        if choice not in CHARACTER_IDS:
            return page("Please pick one of the characters.", 400)
        try:
            db.execute("UPDATE users SET character = ? WHERE id = ?", [choice, user_id])
        except db.DBError as exc:
            print(f"[DB] change_character failed: {exc}")
            return page("Something went wrong on our side. Please try again.", 500)
        session["character"] = choice
        return redirect(url_for("app_home"))

    return page()


# ---------- login ke baad ke pages ----------
@app.route("/home")
@login_required
def app_home():
    return render_dash("dashboard.html", "home")


@app.route("/milestones")
@login_required
def milestones_page():
    return render_dash("milestones.html", "milestones")


@app.route("/skillpoints")
@login_required
def skillpoints_page():
    entries = []
    try:
        rows = db.execute(
            "SELECT amount, reason, created_at FROM points_ledger "
            "WHERE user_id = ? ORDER BY id DESC LIMIT 30", [session["user_id"]])["rows"]
        for r in rows:
            try:
                when = datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=timezone.utc).astimezone(milestones.IST).strftime("%d %b %Y")
            except ValueError:
                when = r["created_at"]
            entries.append({"when": when, "reason": r["reason"], "amount": r["amount"]})
    except db.DBError as exc:
        print(f"[DB] skillpoints failed: {exc}")
    return render_dash("skillpoints.html", "skillpoints", entries=entries)


@app.route("/settings")
@login_required
def settings_page():
    info = {"name": session.get("user_name"), "email": "-", "phone": "-",
            "referral_code": "-", "joined": "-"}
    try:
        u = db.one("SELECT name, email, phone, referral_code, created_at FROM users WHERE id = ?",
                   [session["user_id"]])
        if u:
            info.update(name=u["name"], email=u["email"],
                        phone="XXXXXX" + u["phone"][-4:], referral_code=u["referral_code"])
            try:
                info["joined"] = datetime.strptime(u["created_at"], "%Y-%m-%d %H:%M:%S").strftime("%d %B %Y")
            except ValueError:
                pass
    except db.DBError as exc:
        print(f"[DB] settings failed: {exc}")
    return render_dash("settings.html", "settings", info=info)


def _soon(path, endpoint, page, title, text):
    @login_required
    def view():
        return render_dash("coming_soon.html", page, title=title, text=text)
    app.add_url_rule(path, endpoint, view)


_soon("/history", "history", "history", "History", "Lectures you have watched will be listed here.")
_soon("/downloads", "downloads", "downloads", "Downloads", "Study material you download will be kept here.")
_soon("/tests", "tests", "tests", "My Tests", "Your mock tests and scores will appear here.")
_soon("/requests", "requests", "requests", "Requests", "Recorded lectures and session requests sent to you will show here.")


# ---------- skills: explore / learning / teaching ----------
SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &+#.\-]{1,38}[A-Za-z0-9+#.]$")
CATEGORIES = ("academic", "non-academic")
MATERIAL_KINDS = [            # (id, naam, section ka heading)
    ("lecture", "Lecture (recorded)", "Lectures"),
    ("notes", "Study notes / PDF", "Study notes"),
    ("project", "Project", "Projects"),
    ("demo", "Demo video", "Demo videos"),
    ("interview", "Interview prep", "Interview prep"),
]


def my_skill_keys(user_id):
    rows = db.execute("SELECT skill_id, kind FROM user_skills WHERE user_id = ?", [user_id])["rows"]
    return {f"{r['kind']}:{r['skill_id']}" for r in rows}


def find_or_create_skill(name, category):
    name = " ".join(name.split())
    if not SKILL_NAME_RE.match(name):
        return None
    row = db.one("SELECT id FROM skills WHERE name = ? COLLATE NOCASE", [name])
    if row:
        return row["id"]
    if category not in CATEGORIES:
        category = "non-academic"
    try:
        return db.execute("INSERT INTO skills (name, category) VALUES (?, ?)", [name, category])["last_id"]
    except db.UniqueError:
        row = db.one("SELECT id FROM skills WHERE name = ? COLLATE NOCASE", [name])
        return row["id"] if row else None


def recommended_skills(user_id, my_keys, limit=6):
    """Roz badalne wali list: jo category user zyada dekh raha hai, uske skills upar aate hain."""
    mine = {int(k.split(":")[1]) for k in my_keys}
    rows = db.execute(
        "SELECT s.id, s.name, s.category FROM skills s ORDER BY s.id")["rows"]
    counts = {"academic": 0, "non-academic": 0}
    by_id = {r["id"]: r for r in rows}
    for sid in mine:
        if sid in by_id:
            counts[by_id[sid]["category"]] += 1
    pref = None
    if counts["academic"] != counts["non-academic"]:
        pref = "academic" if counts["academic"] > counts["non-academic"] else "non-academic"
    rng = random.Random(f"{user_id}-{milestones.ist_now().strftime('%Y-%m-%d')}")
    pool = [r for r in rows if r["id"] not in mine]
    scored = sorted(pool, key=lambda r: rng.random() + (0.6 if r["category"] == pref else 0), reverse=True)
    return scored[:limit], pref


@app.route("/explore")
@login_required
def explore():
    uid = session["user_id"]
    q = request.args.get("q", "").strip()[:40]
    results, trending, recommended, pref, my = [], [], [], None, set()
    try:
        my = my_skill_keys(uid)
        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            results = db.execute(
                "SELECT id, name, category FROM skills WHERE name LIKE ? ESCAPE '\\' "
                "ORDER BY popularity DESC, name LIMIT 20", [like])["rows"]
        trending = db.execute(
            "SELECT s.id, s.name, s.category, COUNT(us.user_id) AS n FROM skills s "
            "LEFT JOIN user_skills us ON us.skill_id = s.id "
            "GROUP BY s.id ORDER BY n DESC, s.popularity DESC LIMIT 8")["rows"]
        recommended, pref = recommended_skills(uid, my)
    except db.DBError as exc:
        print(f"[DB] explore failed: {exc}")
    return render_dash("explore.html", "explore", q=q, results=results, trending=trending,
                       recommended=recommended, pref=pref, my=my)


def skills_page(kind, template, page, **extra):
    uid = session["user_id"]
    mine, names = [], []
    try:
        mine = db.execute(
            "SELECT s.id, s.name, s.category FROM user_skills us JOIN skills s ON s.id = us.skill_id "
            "WHERE us.user_id = ? AND us.kind = ? ORDER BY us.created_at DESC, s.name",
            [uid, kind])["rows"]
        names = [r["name"] for r in db.execute("SELECT name FROM skills ORDER BY name")["rows"]]
    except db.DBError as exc:
        print(f"[DB] {page} failed: {exc}")
    return mine, names


@app.route("/learning")
@login_required
def learning():
    mine, names = skills_page("learn", "learning.html", "learning")
    return render_dash("learning.html", "learning", mine=mine, names=names)


@app.route("/teaching")
@login_required
def teaching():
    mine, names = skills_page("teach", "teaching.html", "teaching")
    items = []
    try:
        items = db.execute(
            "SELECT m.id, m.kind, m.title, m.url, m.description, s.name AS skill FROM materials m "
            "JOIN skills s ON s.id = m.skill_id WHERE m.user_id = ? ORDER BY m.id DESC",
            [session["user_id"]])["rows"]
    except db.DBError as exc:
        print(f"[DB] materials failed: {exc}")
    sections = [{"id": k, "label": h, "items": [i for i in items if i["kind"] == k]}
                for k, _n, h in MATERIAL_KINDS]
    return render_dash("teaching.html", "teaching", mine=mine, names=names, items=items,
                       sections=sections, kinds=MATERIAL_KINDS, total=len(items),
                       notice=request.args.get("msg", ""))


@app.route("/api/my-skills", methods=["POST"])
def api_my_skills():
    uid = session.get("user_id")
    if not uid:
        return jsonify(ok=False, error="Please sign in again."), 401
    sent = request.headers.get("X-CSRF-Token", "")
    if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
        return jsonify(ok=False, error="Please refresh the page."), 400
    data = request.get_json(silent=True) or {}
    kind, op = data.get("kind"), data.get("op")
    if kind not in ("learn", "teach") or op not in ("add", "remove"):
        return jsonify(ok=False, error="Invalid request."), 400
    try:
        if data.get("skill_id") is not None:
            try:
                skill_id = int(data["skill_id"])
            except (TypeError, ValueError):
                return jsonify(ok=False, error="Invalid skill."), 400
            row = db.one("SELECT id, name FROM skills WHERE id = ?", [skill_id])
        else:
            if op == "remove":
                return jsonify(ok=False, error="Invalid request."), 400
            sid = find_or_create_skill(str(data.get("name", "")), data.get("category"))
            row = db.one("SELECT id, name FROM skills WHERE id = ?", [sid]) if sid else None
            if not row:
                return jsonify(ok=False, error="Skill name must be 3-40 characters (letters, numbers, spaces, & + # . -)."), 400
        if not row:
            return jsonify(ok=False, error="Skill not found."), 404
        if op == "add":
            db.execute("INSERT OR IGNORE INTO user_skills (user_id, skill_id, kind) VALUES (?, ?, ?)",
                       [uid, row["id"], kind])
        else:
            db.execute("DELETE FROM user_skills WHERE user_id = ? AND skill_id = ? AND kind = ?",
                       [uid, row["id"], kind])
            if kind == "teach":     # jo skill sikhana band kiya, uska content bhi hat jaye
                db.execute("DELETE FROM materials WHERE user_id = ? AND skill_id = ?", [uid, row["id"]])
    except db.DBError as exc:
        print(f"[DB] my-skills failed: {exc}")
        return jsonify(ok=False, error="Something went wrong. Please try again."), 503
    return jsonify(ok=True, name=row["name"], kind=kind, op=op)


@app.route("/teaching/material", methods=["POST"])
@login_required
def add_material():
    check_csrf()
    uid = session["user_id"]
    title = " ".join(request.form.get("title", "").split())[:80]
    url = request.form.get("url", "").strip()[:500]
    desc = request.form.get("description", "").strip()[:300]
    kind = request.form.get("kind", "lecture")
    if kind not in {k for k, _n, _h in MATERIAL_KINDS}:
        kind = "lecture"
    try:
        skill_id = int(request.form.get("skill_id", ""))
    except ValueError:
        skill_id = 0
    if len(title) < 3:
        return redirect(url_for("teaching", msg="Please give the content a title (at least 3 letters)."))
    if not re.match(r"^https?://[^\s]+\.[^\s]+$", url, re.I):
        return redirect(url_for("teaching", msg="Please paste a full link that starts with http:// or https://"))
    try:
        owns = db.one("SELECT 1 AS ok FROM user_skills WHERE user_id = ? AND skill_id = ? AND kind = 'teach'",
                      [uid, skill_id])
        if not owns:
            return redirect(url_for("teaching", msg="Add that skill to My Teaching first."))
        db.execute("INSERT INTO materials (user_id, skill_id, kind, title, url, description) VALUES (?, ?, ?, ?, ?, ?)",
                   [uid, skill_id, kind, title, url, desc])
    except db.DBError as exc:
        print(f"[DB] add_material failed: {exc}")
        return redirect(url_for("teaching", msg="Something went wrong. Please try again."))
    return redirect(url_for("teaching", msg="Content added."))


@app.route("/teaching/material/<int:material_id>/delete", methods=["POST"])
@login_required
def delete_material(material_id):
    check_csrf()
    try:
        db.execute("DELETE FROM materials WHERE id = ? AND user_id = ?", [material_id, session["user_id"]])
    except db.DBError as exc:
        print(f"[DB] delete_material failed: {exc}")
    return redirect(url_for("teaching", msg="Content removed."))


@app.route("/api/ping", methods=["POST"])
def api_ping():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify(ok=False), 401
    sent = request.headers.get("X-CSRF-Token", "")
    if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
        return jsonify(ok=False), 400

    now = datetime.now(timezone.utc).timestamp()
    last = session.get("last_ping")
    session["last_ping"] = now
    gap = now - last if last else 0
    add = int(min(gap, 45)) if 5 <= gap <= 90 else 0

    info = milestones.month_info(milestones.ist_now())
    day = milestones.ist_now().strftime("%Y-%m-%d")
    try:
        if add:
            today = db.one("SELECT seconds FROM activity_log WHERE user_id = ? AND day = ?",
                           [user_id, day])
            used = today["seconds"] if today else 0
            add = max(0, min(add, milestones.DAILY_CAP_SECONDS - used))
            if add:
                db.execute(
                    "INSERT INTO activity_log (user_id, day, seconds) VALUES (?, ?, ?) "
                    "ON CONFLICT(user_id, day) DO UPDATE SET seconds = seconds + excluded.seconds",
                    [user_id, day, add])
        total = month_seconds(user_id, info)
        unlocked = award_milestones(user_id, info, total)
        row = db.one("SELECT skillpoints FROM users WHERE id = ?", [user_id])
    except db.DBError as exc:
        print(f"[DB] ping failed: {exc}")
        return jsonify(ok=False), 503

    p = milestones.progress(total)
    return jsonify(
        ok=True, unlocked=unlocked, points_added=sum(u["points"] for u in unlocked),
        skillpoints=row["skillpoints"] if row else None,
        progress={"time_text": p["time_text"], "fill": p["fill"], "current_name": p["current_name"],
                  "next_text": p["next_text"], "reached_ids": p["reached_ids"]})


# ---- sirf apne laptop par dekhne ke liye (live site par 404 aata hai) ----
@app.route("/preview/choose-character")
def preview_choose_character():
    if not app.debug:
        abort(404)
    return render_template("choose_character.html", characters=CHARACTERS,
                           selected=None, notice="")


@app.route("/logout", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=True)