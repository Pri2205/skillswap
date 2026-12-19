"""
db.py  -  Turso database helper (HTTP wala, koi extra install nahi chahiye)

Turso ka "pipeline" API use karta hai, isliye Windows, Linux aur Render
teeno par bina kisi dikkat ke chalta hai (sirf `requests` chahiye).
"""
import os
import requests

_session = requests.Session()


class DBError(Exception):
    """Database se kuch galat aaya."""


class UniqueError(DBError):
    """UNIQUE rule toota (jaise same email dobara)."""
    def __init__(self, message, column):
        super().__init__(message)
        self.column = column


def _endpoint():
    url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    if not url:
        raise DBError("TURSO_DATABASE_URL set nahi hai (.env file check karo)")
    url = url.replace("libsql://", "https://").rstrip("/")
    return url + "/v2/pipeline"


def _arg(value):
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": str(int(value))}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    return {"type": "text", "value": str(value)}


def _cell(cell):
    kind = cell.get("type")
    if kind == "null":
        return None
    if kind == "integer":
        return int(cell["value"])
    if kind == "float":
        return float(cell["value"])
    return cell.get("value")


def execute(sql, args=()):
    """
    Ek SQL chalata hai.
    Return: {"rows": [ {column: value, ...}, ... ], "last_id": int|None, "changed": int}
    """
    token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    body = {
        "requests": [
            {"type": "execute",
             "stmt": {"sql": sql, "args": [_arg(a) for a in args]}},
            {"type": "close"},
        ]
    }
    try:
        resp = _session.post(
            _endpoint(),
            json=body,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
    except requests.RequestException as exc:
        raise DBError(f"Database tak pahunch nahi paye: {exc}") from exc

    if resp.status_code == 401:
        raise DBError("Turso token galat hai (TURSO_AUTH_TOKEN check karo)")
    if resp.status_code != 200:
        raise DBError(f"Turso error {resp.status_code}: {resp.text[:200]}")

    first = resp.json()["results"][0]
    if first["type"] == "error":
        message = first["error"].get("message", "database error")
        if "UNIQUE constraint failed" in message:
            column = message.rsplit(".", 1)[-1].strip()
            raise UniqueError(message, column)
        raise DBError(message)

    result = first["response"]["result"]
    names = [c["name"] for c in result.get("cols", [])]
    rows = [dict(zip(names, (_cell(c) for c in row))) for row in result.get("rows", [])]
    last_id = result.get("last_insert_rowid")
    return {
        "rows": rows,
        "last_id": int(last_id) if last_id is not None else None,
        "changed": result.get("affected_row_count", 0),
    }


def one(sql, args=()):
    rows = execute(sql, args)["rows"]
    return rows[0] if rows else None


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        name          TEXT    NOT NULL,
        email         TEXT    NOT NULL UNIQUE,
        phone         TEXT    NOT NULL UNIQUE,
        password_hash TEXT    NOT NULL,
        skillpoints   INTEGER NOT NULL DEFAULT 500,
        referral_code TEXT    NOT NULL UNIQUE,
        referred_by   INTEGER,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS password_resets (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER NOT NULL,
        token_hash  TEXT    NOT NULL UNIQUE,
        expires_at  TEXT    NOT NULL,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS activity_log (
        user_id  INTEGER NOT NULL,
        day      TEXT    NOT NULL,
        seconds  INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS milestone_claims (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER NOT NULL,
        month      TEXT    NOT NULL,
        tier       TEXT    NOT NULL,
        points     INTEGER NOT NULL,
        claimed_at TEXT    NOT NULL DEFAULT (datetime('now')),
        UNIQUE (user_id, month, tier)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT    NOT NULL UNIQUE COLLATE NOCASE,
        category   TEXT    NOT NULL DEFAULT 'non-academic',
        popularity INTEGER NOT NULL DEFAULT 0,
        created_at TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_skills (
        user_id    INTEGER NOT NULL,
        skill_id   INTEGER NOT NULL,
        kind       TEXT    NOT NULL,
        created_at TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, skill_id, kind)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS materials (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER NOT NULL,
        skill_id    INTEGER NOT NULL,
        kind        TEXT    NOT NULL DEFAULT 'lecture',
        title       TEXT    NOT NULL,
        url         TEXT    NOT NULL,
        description TEXT    NOT NULL DEFAULT '',
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS points_ledger (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER NOT NULL,
        amount     INTEGER NOT NULL,
        reason     TEXT    NOT NULL,
        created_at TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
]


def init_db():
    """Tables nahi bani to bana deta hai (baar baar chalane se kuch nahi bigadta)."""
    for statement in SCHEMA:
        execute(statement)
    # purani table mein 'character' column nahi hota -> ek baar jod do
    columns = [row["name"] for row in execute("PRAGMA table_info(users)")["rows"]]
    if "character" not in columns:
        execute("ALTER TABLE users ADD COLUMN character TEXT")
    mcols = [row["name"] for row in execute("PRAGMA table_info(materials)")["rows"]]
    if "kind" not in mcols:
        execute("ALTER TABLE materials ADD COLUMN kind TEXT NOT NULL DEFAULT 'lecture'")
    for col in ("learn_skills", "teach_skills"):
        if col not in columns:
            execute(f"ALTER TABLE users ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
    remove_skills()
    seed_skills()
    try:
        sync_user_skills()
    except DBError as exc:
        print(f"[DB] skills columns sync nahi hue: {exc}")


# Shuru ke skills (popularity = trending mein kaun upar dikhe, jab tak users nahi aate)
SEED_SKILLS = [
    ("Python Programming", "academic", 95), ("Data Structures", "academic", 90),
    ("SQL & Databases", "academic", 85), ("Web Development", "academic", 88),
    ("Machine Learning", "academic", 80), ("Java Programming", "academic", 70),
    ("C++ Programming", "academic", 68), ("Operating Systems", "academic", 55),
    ("Computer Networks", "academic", 50), ("Mathematics", "academic", 75),
    ("Statistics", "academic", 65), ("Physics", "academic", 60),
    ("Chemistry", "academic", 45), ("Economics", "academic", 52),
    ("Accountancy", "academic", 48), ("English Grammar", "academic", 58),
    ("Guitar", "non-academic", 92), ("Singing", "non-academic", 84),
    ("Drawing & Sketching", "non-academic", 78), ("Photography", "non-academic", 76),
    ("Video Editing", "non-academic", 86), ("Graphic Design", "non-academic", 72),
    ("Public Speaking", "non-academic", 66), ("Spoken English", "non-academic", 82),
    ("Cooking", "non-academic", 62), ("Digital Marketing", "non-academic", 64),
    ("Content Writing", "non-academic", 54), ("Yoga", "non-academic", 49),
    ("Chess", "non-academic", 56), ("Dance", "non-academic", 60),
]


# Jo skills poori tarah hatani hain unka naam yahan likho (seedhe database se bhi hat jayengi)
REMOVED_SKILLS = []


def sync_user_skills(user_id=None):
    """users table ke learn_skills / teach_skills columns mein skills ke naam likhta hai
    (comma se alag), taaki database mein user ke naam ke saamne unki skills dikhein."""
    if user_id:
        ids = [user_id]
    else:
        ids = [r["id"] for r in execute("SELECT id FROM users")["rows"]]
    for uid in ids:
        rows = execute(
            "SELECT us.kind AS kind, s.name AS name FROM user_skills us "
            "JOIN skills s ON s.id = us.skill_id WHERE us.user_id = ? ORDER BY s.name", [uid])["rows"]
        learn = ", ".join(r["name"] for r in rows if r["kind"] == "learn")
        teach = ", ".join(r["name"] for r in rows if r["kind"] == "teach")
        execute("UPDATE users SET learn_skills = ?, teach_skills = ? WHERE id = ?", [learn, teach, uid])


# Jo skills poori tarah hatani hain unka naam yahan likho (seedhe database se bhi hat jayengi)
REMOVED_SKILLS = []


def sync_user_skills(user_id=None):
    """users table ke learn_skills / teach_skills columns mein skills ke naam likhta hai
    (comma se alag), taaki database mein user ke naam ke saamne unki skills dikhein."""
    where = "WHERE id = ?" if user_id else ""
    args = [user_id] if user_id else []
    for col, kind in (("learn_skills", "learn"), ("teach_skills", "teach")):
        execute(
            f"UPDATE users SET {col} = COALESCE((SELECT group_concat(name, ', ') FROM ("
            f"SELECT s.name AS name FROM user_skills us JOIN skills s ON s.id = us.skill_id "
            f"WHERE us.user_id = users.id AND us.kind = '{kind}' ORDER BY s.name)), '') {where}",
            args)


def remove_skills():
    for name in REMOVED_SKILLS:
        ids = "(SELECT id FROM skills WHERE name = ? COLLATE NOCASE)"
        execute(f"DELETE FROM user_skills WHERE skill_id IN {ids}", [name])
        execute(f"DELETE FROM materials WHERE skill_id IN {ids}", [name])
        execute("DELETE FROM skills WHERE name = ? COLLATE NOCASE", [name])


def seed_skills():
    for name, category, popularity in SEED_SKILLS:
        if name in REMOVED_SKILLS:
            continue
        execute("INSERT OR IGNORE INTO skills (name, category, popularity) VALUES (?, ?, ?)",
                [name, category, popularity])