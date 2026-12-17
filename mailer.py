"""
mailer.py  -  email bhejne ka kaam.

Teen tareeke (jo setup mila wahi use hota hai):
  1. BREVO_API_KEY + MAIL_FROM  -> Brevo (HTTPS). Render par yahi chalega.
  2. MAIL_USER + MAIL_PASSWORD  -> Gmail SMTP. Sirf laptop par (Render free par SMTP band hai).
  3. Kuch set nahi              -> email nahi jati; laptop par link terminal mein print hota hai.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage

import requests

SITE_NAME = "SkillSwap"


def is_configured():
    return bool(os.environ.get("BREVO_API_KEY") or
                (os.environ.get("MAIL_USER") and os.environ.get("MAIL_PASSWORD")))


def _sender():
    return (os.environ.get("MAIL_FROM") or os.environ.get("MAIL_USER") or "").strip()


def _send_brevo(to, subject, text, html):
    resp = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": os.environ["BREVO_API_KEY"].strip(),
                 "accept": "application/json",
                 "content-type": "application/json"},
        json={"sender": {"name": SITE_NAME, "email": _sender()},
              "to": [{"email": to}],
              "subject": subject,
              "textContent": text,
              "htmlContent": html},
        timeout=15,
    )
    if resp.status_code >= 300:
        raise RuntimeError(f"Brevo error {resp.status_code}: {resp.text[:200]}")


def _send_gmail(to, subject, text, html):
    msg = EmailMessage()
    msg["From"] = f"{SITE_NAME} <{_sender()}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=15) as server:
        server.login(os.environ["MAIL_USER"].strip(), os.environ["MAIL_PASSWORD"].replace(" ", ""))
        server.send_message(msg)


def send_mail(to, subject, text, html):
    """Email bhejta hai. Galti hui to exception uthata hai (caller print karega)."""
    if os.environ.get("BREVO_API_KEY"):
        _send_brevo(to, subject, text, html)
    elif os.environ.get("MAIL_USER") and os.environ.get("MAIL_PASSWORD"):
        _send_gmail(to, subject, text, html)
    else:
        raise RuntimeError("email setup nahi hai")


def reset_email(name, link, minutes):
    text = (f"Hi {name},\n\n"
            f"Someone asked to reset the password of your SkillSwap account.\n"
            f"Use this link to choose a new password (valid for {minutes} minutes):\n\n{link}\n\n"
            f"If this wasn't you, you can ignore this email. Your password will not change.\n\n"
            f"- SkillSwap")
    html = f"""<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;color:#24173F">
  <h2 style="color:#583D96">Reset your password</h2>
  <p>Hi {name},</p>
  <p>Someone asked to reset the password of your SkillSwap account. Click the button to choose a new one. The link works for {minutes} minutes.</p>
  <p style="margin:28px 0"><a href="{link}" style="background:#FFC83D;color:#24173F;padding:12px 26px;border-radius:999px;text-decoration:none;font-weight:bold">Choose a new password</a></p>
  <p style="font-size:13px;color:#5A4B7A">Button not working? Copy this link into your browser:<br>{link}</p>
  <p style="font-size:13px;color:#5A4B7A">If this wasn't you, ignore this email. Your password will not change.</p>
</div>"""
    return "Reset your SkillSwap password", text, html