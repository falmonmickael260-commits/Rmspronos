"""E-mails transactionnels de création de profil, sans service tiers côté navigateur."""

import hashlib
import http.client
import json
import os
import re
import secrets
import threading
import time
from html import escape

from flask import current_app

LINK_LIFE = 3600
QUEUE_LIFE = 48 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS registrations (
    email TEXT PRIMARY KEY, created INTEGER NOT NULL, sent INTEGER,
    digest TEXT UNIQUE, attempts INTEGER NOT NULL DEFAULT 0, last_try INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS registrations_created ON registrations(created);
CREATE TABLE IF NOT EXISTS verified_emails (
    uid INTEGER PRIMARY KEY REFERENCES users(id), verified_at INTEGER NOT NULL
);
"""


def valid_email(email):
    if not isinstance(email, str) or len(email) > 254 or not email.isascii():
        return False
    local, _, host = email.partition("@")
    return bool(0 < len(local) <= 64 and not local.startswith(".") and not local.endswith(".")
                and ".." not in local and re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
                and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host))


def ready():
    return bool(os.getenv("BREVO_API_KEY", "").strip()
                and valid_email(os.getenv("MAIL_FROM", "").strip().lower())
                and current_app.config["SITE_URL"].startswith("https://"))


def send(email, link):
    subject = "Confirme ton adresse e-mail sur RmsPronos"
    footer = ("Ce lien est valable une heure et ne peut servir qu’une fois. "
              "Si tu n’as pas demandé ce profil, ignore cet e-mail.")
    body = f"""<div lang="fr" style="background:#111;color:#fff;padding:32px;font:16px/1.6 Arial,sans-serif">
    <strong style="font-size:20px">RMS<span style="color:#ff672f">PRONOS</span></strong>
    <h1 style="font-size:26px">Bienvenue sur RmsPronos !</h1>
    <p>Confirme ton adresse pour choisir ton mot de passe et créer ton profil gratuit.</p>
    <a style="display:inline-block;background:#ff642b;color:#111;padding:14px 20px;font-weight:bold;text-decoration:none"
       href="{escape(link)}">Créer mon profil →</a>
    <p>{footer}</p><p style="font-size:13px">Si le bouton ne fonctionne pas, copie ce lien dans ton navigateur.</p>
    <p style="word-break:break-all;color:#eee;font-size:13px">{escape(link)}</p></div>"""
    data = {"sender": {"email": os.environ["MAIL_FROM"].strip(), "name": "RmsPronos"},
            "to": [{"email": email}], "subject": subject, "htmlContent": body,
            "textContent": f"Bienvenue sur RmsPronos !\n\nConfirme ton adresse et crée ton profil\n{link}\n\n{footer}"}
    connection = http.client.HTTPSConnection("api.brevo.com", timeout=8)
    try:
        connection.request("POST", "/v3/smtp/email", json.dumps(data).encode(), headers={
            "api-key": os.environ["BREVO_API_KEY"].strip(), "Content-Type": "application/json",
            "Accept": "application/json",
        })
        status = connection.getresponse().status
        if status == 201:
            return True
        current_app.logger.warning("Envoi de vérification refusé par Brevo (HTTP %s)", status)
    except (OSError, ValueError, http.client.HTTPException):
        current_app.logger.warning("Service d’envoi de vérification indisponible")
    finally:
        connection.close()
    return False


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


def purge(db, now):
    db.execute("""DELETE FROM registrations WHERE (sent IS NULL AND created<=?)
                  OR (sent IS NOT NULL AND sent<=?)""", (now - QUEUE_LIFE, now - LINK_LIFE))


def enqueue(db, email):
    now = int(time.time())
    with db:
        purge(db, now)
        db.execute("""INSERT OR IGNORE INTO registrations(email,created)
                      SELECT ?,? WHERE NOT EXISTS (SELECT 1 FROM users WHERE email=?)""",
                   (email, now, email))
    if ready():
        return dispatch(db, email, resend=True)
    return True


def dispatch(db, email, resend=False):
    """Réserver l'envoi avant le réseau. Un échec conserve le dernier lien valide."""
    now = int(time.time())
    with db:
        claim = db.execute("""UPDATE registrations SET last_try=?,attempts=attempts+1
                 WHERE email=? AND last_try<=? AND attempts<4 AND created>?
                 AND (sent IS NULL OR ?) AND NOT EXISTS (SELECT 1 FROM users WHERE email=?)""",
                 (now, email, now - 60, now - QUEUE_LIFE, resend, email))
        if not claim.rowcount:
            return True
    key = secrets.token_urlsafe(32)
    link = current_app.config["SITE_URL"] + "/verification#" + key
    if not send(email, link):
        return False
    with db:
        db.execute("UPDATE registrations SET digest=?,sent=? WHERE email=? AND last_try=?",
                   (fingerprint(key), int(time.time()), email, now))
    return True


def process_queue(db):
    now = int(time.time())
    with db:
        purge(db, now)
    if not ready():
        return
    pending = db.execute("""SELECT email FROM registrations WHERE sent IS NULL
                         AND last_try<=? AND attempts<4 AND created<=? ORDER BY created LIMIT 20""",
                         (now - 900, now - 10)).fetchall()
    for row in pending:
        if not dispatch(db, row[0]):
            break


def start(app, get_db):
    def worker():
        while True:
            try:
                with app.app_context():
                    process_queue(get_db())
            except Exception:
                app.logger.error("Traitement des inscriptions interrompu, nouvel essai dans une minute")
            time.sleep(60)

    threading.Thread(target=worker, daemon=True, name="inscriptions").start()
