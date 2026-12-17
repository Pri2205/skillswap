import os
import re
import secrets

from dotenv import load_dotenv
from flask import (Flask, abort, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()          # .env file se secrets padhta hai (local par)

import db              # load_dotenv ke BAAD import karna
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
        return render_template("login.html", form={}, notice="")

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