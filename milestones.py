"""
milestones.py  -  mahine ke time ka hisaab (Silver / Gold / Platinum / Diamond)

Saari settings yahin hain. Kuch badalna ho (hours, points, daily limit) to sirf yahan badlo.
Din aur mahina India time (IST) ke hisaab se ginte hain.
"""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

DAILY_CAP_SECONDS = 24 * 60 * 60     # ek din mein 24 ghante se zyada ho hi nahi sakta (asli limit nahi)

TIERS = [
    {"id": "silver",   "name": "Silver",   "hours": 5,  "points": 200},
    {"id": "gold",     "name": "Gold",     "hours": 15, "points": 500},
    {"id": "platinum", "name": "Platinum", "hours": 25, "points": 800},
    {"id": "diamond",  "name": "Diamond",  "hours": 45, "points": 1400},
]
TOP_SECONDS = TIERS[-1]["hours"] * 3600


def ist_now():
    return datetime.now(IST)


def month_info(now):
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return {
        "month": start.strftime("%Y-%m"),
        "start": start.strftime("%Y-%m-%d"),
        "next": nxt.strftime("%Y-%m-%d"),
        "reset_text": f"{nxt.day} {nxt.strftime('%B')}",
    }


def fmt_duration(seconds):
    seconds = int(max(seconds, 0))
    hours, minutes = seconds // 3600, (seconds % 3600) // 60
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes} min"


def progress(seconds):
    """Is mahine ke seconds se poora status banata hai (page aur JS dono yahi use karte hain)."""
    seconds = int(max(seconds, 0))
    tiers, current, nxt = [], None, None
    for t in TIERS:
        reached = seconds >= t["hours"] * 3600
        tiers.append({**t, "reached": reached, "pos": round(t["hours"] * 3600 / TOP_SECONDS * 100, 2)})
        if reached:
            current = t
        elif nxt is None:
            nxt = t
    if nxt:
        next_text = f"{fmt_duration(nxt['hours'] * 3600 - seconds)} to {nxt['name']} (+{nxt['points']} SkillPoints)"
    else:
        next_text = "All milestones earned this month. See you on the 1st!"
    return {
        "seconds": seconds,
        "time_text": fmt_duration(seconds),
        "fill": round(min(seconds / TOP_SECONDS * 100, 100), 2),
        "tiers": tiers,
        "current": current,
        "current_name": current["name"] if current else "Getting started",
        "next": nxt,
        "next_text": next_text,
        "reached_ids": [t["id"] for t in tiers if t["reached"]],
    }