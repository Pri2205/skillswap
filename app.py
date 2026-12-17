import hashlib
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import (Flask, abort, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()          # .env file se secrets padhta hai (local par)

import db              # load_dotenv ke BAAD import karna
import mailer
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


# ---------- pages ----------
@app.route("/")
def home():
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
    return redirect(url_for("home"))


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
        return redirect(url_for("home"))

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
        return redirect(url_for("home"))

    return page()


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