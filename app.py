"""RmsPronos — application Flask et stockage SQLite."""

import calendar
import getpass
import gzip
import hashlib
import ipaddress
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import (
    Flask, Response, abort, flash, g, redirect, render_template, request, session,
)
from flask.sessions import SecureCookieSessionInterface
from werkzeug.exceptions import HTTPException, ServiceUnavailable, TooManyRequests
from werkzeug.security import check_password_hash, generate_password_hash

import news
import tickets
import verification


os.umask(0o077)
sports = ["Foot", "Tennis", "Basket", "Hockey"]
cats = ["Branche montante", "Paris fun", "Paris safe", "Paris ultra safe"]
slugs = ["montante", "fun", "safe", "ultra-safe"]
zone = ZoneInfo("Europe/Paris")
RESULTS = ("Gagné", "Perdu", "Annulé")
PENDING = "En attente"
PUBLIC_PATHS = ("/", "/actualites", "/rubriques", "/abonnements")
CACHEABLE = ("static", "sitemap", "robots")
SESSION_SECONDS = 8 * 3600
LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?")


def validate_site_url(value):
    """L’origine publique vient de la configuration, sans chemin ni identifiants."""
    if not value:
        return ""
    origin = value.removesuffix("/").lower()
    parts = urlsplit(origin)
    if not (
        re.fullmatch(r"https?://(?:[a-z0-9.-]+|\[::1\])(?::[0-9]{1,5})?", origin)
        and parts.hostname and not parts.hostname.startswith(".")
        and parts.port != 0
        and (parts.scheme == "https" or LOCAL_HOST.fullmatch(parts.netloc))
    ):
        raise ValueError("SITE_URL doit indiquer une origine HTTPS sans chemin.")
    return origin


class SessionInterface(SecureCookieSessionInterface):
    def save_session(self, app, session, response):
        # Une requête de police ou d’image en vol ne doit jamais recréer
        # le cookie d’un membre qui vient de se déconnecter.
        if request.endpoint not in CACHEABLE:
            super().save_session(app, session, response)


app = Flask(__name__)
app.session_interface = SessionInterface()
origin = validate_site_url(os.getenv("SITE_URL", "").strip())
secret = os.getenv("SECRET_KEY") or secrets.token_hex(32)
if len(secret) < 32:
    raise ValueError("SECRET_KEY doit contenir au moins 32 caractères aléatoires.")
app.config.update(
    DATABASE=os.getenv("DATABASE", "rms.db"),
    SITE_URL=origin,
    SECRET_KEY=secret,
    SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1" or origin.startswith("https://"),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
    PERMANENT_SESSION_LIFETIME=SESSION_SECONDS,
    MAX_CONTENT_LENGTH=32768,
    MAX_FORM_PARTS=40,
)
if origin:
    app.config["TRUSTED_HOSTS"] = [urlsplit(origin).hostname, "localhost", "127.0.0.1"]


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close(_error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def q(sql, *args):
    return db().execute(sql, args)


def snapshot_before_tickets():
    """Copie locale unique de la base V5, avant création de la galerie sur Railway."""
    path = Path(app.config["DATABASE"])
    if not os.getenv("RAILWAY_PROJECT_ID") or not path.is_absolute():
        return
    tables = {r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table'")}
    if "users" not in tables or "tickets" in tables:
        return
    snapshot = path.with_suffix(".db.before-tickets")
    if snapshot.exists():
        return
    temp = snapshot.with_name(snapshot.name + "." + secrets.token_hex(6))
    copy = sqlite3.connect(temp)
    try:
        db().backup(copy)
        if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("Copie SQLite invalide")
    finally:
        copy.close()
    temp.replace(snapshot)
    app.logger.warning("Copie SQLite avant galerie vérifiée.")


def init_db():
    """Migrations additives compatibles avec les bases RmsPronos précédentes."""
    snapshot_before_tickets()
    with db() as connection:
        connection.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT, admin INTEGER,
                end INTEGER DEFAULT 0, plan INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS profiles (
                uid INTEGER PRIMARY KEY REFERENCES users(id),
                nickname TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS team_invitations (
                digest TEXT PRIMARY KEY, uid INTEGER UNIQUE NOT NULL REFERENCES users(id),
                activated INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS public_posts (post INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS tracked (
                uid INTEGER, post INTEGER, stake INTEGER, price INTEGER, title TEXT,
                selection TEXT, kick TEXT, personal TEXT, PRIMARY KEY(uid, post)
            );
            CREATE TABLE IF NOT EXISTS balances (
                uid INTEGER PRIMARY KEY, initial INTEGER, balance INTEGER
            );
            CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, post INTEGER UNIQUE);
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY, sport INTEGER, cat INTEGER, title TEXT,
                kick TEXT, body TEXT, author INTEGER, result TEXT DEFAULT 'En attente'
            );
            """ + tickets.SCHEMA + """
            CREATE TABLE IF NOT EXISTS attempts (ip TEXT, t INTEGER);
            CREATE TABLE IF NOT EXISTS revoked_sessions (
                token_hash TEXT PRIMARY KEY, expires INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS attempts_t ON attempts(t);
            CREATE INDEX IF NOT EXISTS attempts_ip ON attempts(ip,t);
            CREATE INDEX IF NOT EXISTS members_plan ON users(plan DESC,email) WHERE admin=0;
        """)
        db().executescript(verification.SCHEMA)
        columns = {row["name"] for row in q("PRAGMA table_info(posts)")}
        for field in (
            "rate INTEGER", "draft INTEGER DEFAULT 0", "selection TEXT DEFAULT ''",
            "odds TEXT DEFAULT ''", "league TEXT DEFAULT ''", "star INTEGER DEFAULT 0",
            "version INTEGER DEFAULT 0",
        ):
            if field.split()[0] not in columns:
                q("ALTER TABLE posts ADD COLUMN " + field)
        q("CREATE INDEX IF NOT EXISTS published_kick ON posts(kick DESC,id DESC) WHERE draft=0")
        q("CREATE INDEX IF NOT EXISTS published_category ON posts(cat,sport,kick DESC) WHERE draft=0")


with app.app_context():
    init_db()


def asset_catalog():
    """Empreintes et textes précompressés une fois au démarrage du serveur."""
    versions, encoded = {}, {}
    root = Path(app.static_folder)
    types = {".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
    for path in root.rglob("*"):
        if path.is_file() and not path.is_symlink():
            name = path.relative_to(root).as_posix()
            with path.open("rb") as stream:
                versions[name] = hashlib.file_digest(stream, "sha256").hexdigest()[:16]
            if path.suffix in types and 512 <= path.stat().st_size <= 1024 * 1024:
                encoded[name] = (gzip.compress(path.read_bytes(), 6, mtime=0), types[path.suffix])
    return versions, encoded


VERSIONS, COMPRESSED = asset_catalog()


@app.template_global()
def asset(filename):
    path = "/static/" + quote(filename)
    return path + "?v=" + VERSIONS[filename] if filename in VERSIONS else path


def compressed_asset():
    name = request.view_args["filename"]
    if (name in COMPRESSED and request.method in ("GET", "HEAD")
            and request.accept_encodings.best_match(["gzip", "identity"]) == "gzip"):
        data, mime = COMPRESSED[name]
        response = Response(data, mimetype=mime)
        response.headers["Content-Encoding"] = "gzip"
        response.add_etag()
        return response.make_conditional(request, accept_ranges=True, complete_length=len(data))


def site_url():
    if app.config["SITE_URL"]:
        return app.config["SITE_URL"]
    # En local, le serveur de développement peut écouter sur un port aléatoire.
    if LOCAL_HOST.fullmatch(request.host):
        return request.scheme + "://" + request.host
    return ""


def session_digest():
    return hashlib.sha256(session.get("token", "").encode()).hexdigest()


@app.before_request
def before():
    g.user = g.bank = g.stats = None
    g.admin = g.active = False
    if request.routing_exception or request.method == "OPTIONS":
        return
    if request.endpoint == "static":
        return compressed_asset()
    if request.endpoint in CACHEABLE or request.path == "/actualites/fil":
        return
    if session.get("uid"):
        g.user = q("""
            SELECT id,email,admin,end,plan FROM users WHERE id=?
            AND NOT EXISTS (SELECT 1 FROM revoked_sessions WHERE token_hash=?)
            AND (admin=0 OR ?=1)
        """, session["uid"], session_digest(), bool(session.get("admin_at_login"))).fetchone()
        if not g.user:
            session.clear()
    if request.endpoint == "ticket_upload":
        if not g.user or not (g.user["admin"] or g.user["end"] > time.time()):
            abort(403)
        request.max_content_length = tickets.MAX_BODY
    if request.method == "POST":
        token = session.get("token")
        if not token or not secrets.compare_digest(
            request.form.get("token", "").encode(), token.encode()
        ):
            abort(403)
    if "token" not in session:
        session["token"] = secrets.token_hex(24)
    if g.user:
        g.admin = bool(g.user["admin"])
        g.active = g.admin or g.user["end"] > time.time()
    if (g.active and request.method in ("GET", "HEAD")
            and request.endpoint in ("home", "posts", "account")):
        bank = q("SELECT initial,balance FROM balances WHERE uid=?", g.user["id"]).fetchone()
        if bank:
            g.stats = ledger(g.user["id"])
            g.bank = dict(bank)
            g.bank["balance"] += g.stats["offset"]


@app.after_request
def headers(response):
    h = response.headers
    h.update({
        "Content-Security-Policy": (
            "default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; "
            "frame-src 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "X-Frame-Options": "DENY",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    })
    if app.config["SESSION_COOKIE_SECURE"]:
        h["Strict-Transport-Security"] = "max-age=31536000"
    if request.endpoint in CACHEABLE and response.status_code in (200, 206, 304):
        h["Cache-Control"] = "public, max-age=3600"
        if request.endpoint == "static":
            name = request.view_args["filename"]
            if name in COMPRESSED:
                response.vary.add("Accept-Encoding")
            if name in VERSIONS and request.args.get("v") == VERSIONS[name]:
                h["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        h["Cache-Control"] = "private, no-store"
        h["Content-Language"] = "fr"
        if request.path not in PUBLIC_PATHS or response.status_code != 200:
            h["X-Robots-Tag"] = "noindex, nofollow"
    return response


def fmt(t):
    return datetime.fromtimestamp(t, zone).strftime("%d/%m/%Y à %Hh%M")


def page(title, **context):
    base = site_url()
    public = request.path in PUBLIC_PATHS and title != "Erreur"
    return render_template(
        "page.html", title=title, sports=sports, cats=cats, slugs=slugs, fmt=fmt,
        banner="banner.mp4" in VERSIONS, banner_mobile="banner-mobile.mp4" in VERSIONS,
        site_url=base, canonical=base + request.path if base and public else "", **context,
    )


ERRORS = {
    400: ("Données invalides", "Vérifie les champs du formulaire avant de réessayer."),
    403: ("Accès refusé", "Vérifie tes droits d’accès ou recharge la page si ta session a expiré."),
    404: ("Page introuvable", "Cette adresse est incorrecte ou le contenu a été retiré."),
    405: ("Action indisponible", "Cette page ne permet pas cette action."),
    413: ("Formulaire trop long", "Raccourcis ton texte avant de l’envoyer."),
    429: ("Trop de tentatives", "Attends quelques minutes avant de réessayer."),
    500: ("Erreur interne", "La page n’a pas pu être affichée. Réessaie dans un instant."),
    503: ("Service indisponible", "Le service est temporairement indisponible. Réessaie dans un instant."),
}


@app.errorhandler(HTTPException)
def http_error(error):
    # Conserve notamment Allow (405), Content-Range (416) et Retry-After (429).
    response = error.get_response()
    heading, message = ERRORS.get(error.code, ("Erreur", "La demande n’a pas pu aboutir."))
    if error.code == 413 and request.endpoint == "ticket_upload":
        heading, message = "Photo trop lourde", "Choisis une photo de 8 Mo maximum."
    response.set_data(page("Erreur", error_code=error.code, error_title=heading, error_message=message))
    return response


@app.errorhandler(sqlite3.OperationalError)
def database_error(error):
    app.logger.exception("Base de données indisponible")
    return http_error(ServiceUnavailable(retry_after=5))


@app.get("/robots.txt")
def robots():
    lines = ["User-agent: *", "Allow: /"]
    lines.extend(f"Disallow: /{path}" for path in (
        "admin", "compte", "pronostics", "bankroll", "suivi", "connexion", "inscription", "tickets"
    ))
    base = site_url()
    if base:
        lines.append("Sitemap: " + base + "/sitemap.xml")
    response = Response("\n".join(lines) + "\n", mimetype="text/plain")
    response.add_etag()
    return response.make_conditional(request)


@app.get("/sitemap.xml")
def sitemap():
    base = site_url()
    if not base:
        abort(404)
    urls = "".join(f"<url><loc>{escape(base + path)}</loc></url>" for path in PUBLIC_PATHS)
    response = Response(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + urls + "</urlset>",
        mimetype="application/xml",
    )
    response.add_etag()
    return response.make_conditional(request)


@app.get("/")
def home():
    now = datetime.now(zone)
    today = now.date().isoformat()
    pick = q("""
        SELECT id,kick,sport FROM daily JOIN posts ON posts.id=daily.post
        WHERE day=? AND draft=0 AND result='En attente'
    """, today).fetchone()
    kick = datetime.fromisoformat(pick["kick"]).replace(tzinfo=zone).timestamp() if pick else 0
    free = q("""
        SELECT posts.* FROM posts JOIN public_posts ON posts.id=public_posts.post
        WHERE draft=0 ORDER BY kick DESC,id DESC
    """).fetchall()
    cutoff = now.strftime("%Y-%m-%dT%H:%M")
    settled = "draft=0 AND result IN ('Gagné','Perdu','Annulé') AND kick<>'' AND kick<=?"
    counts = [[0, 0, 0] for _ in range(1 + len(cats))]
    for cat, result, count in q(
        "SELECT cat,result,count(*) FROM posts WHERE " + settled + " GROUP BY cat,result", cutoff
    ):
        idx = RESULTS.index(result)
        counts[0][idx] += count
        counts[cat + 1][idx] += count
    finished = q(
        "SELECT title,sport,cat,kick,result FROM posts WHERE " + settled
        + " AND kick>=? ORDER BY kick DESC,id DESC", cutoff, today + "T00:00",
    ).fetchall()
    return page(
        "Accueil", counts=counts, finished=finished, day=now.strftime("%d/%m/%Y"),
        free=free, public_ids={p["id"] for p in free}, pick=pick,
        kick=int(kick * 1000), now=int(now.timestamp() * 1000), articles=news.digest(news.get_news()),
        news_checked=news.last_check(), wall=tickets.gallery(q),
    )


@app.get("/actualites")
@app.get("/actualites/fil")
def actualites():
    sport = request.args.get("sport", "")
    if sport and sport not in sports:
        abort(404)
    articles = news.get_news()
    if sport:
        articles = [a for a in articles if a["sport"] == sport]
    context = dict(articles=articles, selected_sport=sport, news_checked=news.last_check())
    if request.path.endswith("/fil"):
        home = request.args.get("accueil") == "1"
        if home:
            context["articles"] = news.digest(articles)
        response = Response(render_template("journal.html", home=home, sports=sports, **context),
                            mimetype="text/html")
        response.add_etag()
        return response.make_conditional(request)
    return page("Actualités", **context)


@app.get("/rubriques")
def rub():
    return page("Rubriques")


@app.route("/abonnements", methods=["GET", "POST"])
def plans():
    if request.method == "POST":
        if not g.user:
            return redirect("/inscription")
        if g.admin or request.form.get("plan") not in ("1", "3"):
            abort(400)
        with db():
            q("UPDATE users SET plan=? WHERE id=?", request.form["plan"], g.user["id"])
        return redirect("/compte")
    return page("Abonnements")


def check_limit():
    now = int(time.time())
    ip = request.remote_addr or "local"
    with db():
        q("DELETE FROM attempts WHERE t<=?", now - 600)
        count, oldest = q("SELECT count(*),min(t) FROM attempts WHERE ip=?", ip).fetchone()
        if count >= 15:
            raise TooManyRequests(retry_after=max(1, oldest + 600 - now))
        q("INSERT INTO attempts(ip,t) VALUES(?,?)", ip, now)


def valid_credentials(email, pw):
    return (
        7 <= len(pw) <= 256 and len(email) <= 254 and email.isprintable()
        and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    )


# Coût de vérification comparable pour une adresse inconnue.
DUMMY_HASH = generate_password_hash(secrets.token_hex(32))


@app.route("/connexion", methods=["GET", "POST"])
@app.route("/inscription", methods=["GET", "POST"])
def auth():
    if g.user:
        return redirect("/compte")
    register = request.path == "/inscription"
    if request.method == "POST":
        check_limit()
        email = request.form.get("email", "").strip().lower()
        if register:
            if not verification.valid_email(email) or request.form.get("adult") != "on":
                flash("Vérifie ton adresse e-mail et confirme que tu as au moins 18 ans.")
                return page("Inscription", mail_ready=verification.ready()), 400
            success = verification.enqueue(db(), email)
            session["registration"] = email
            if not success:
                flash("L’envoi est retardé. Réessaie dans quelques minutes.")
            return redirect("/inscription/demande")
        pw = request.form["pw"]
        user = q("SELECT id,pw,admin FROM users WHERE email=?", email).fetchone()
        digest = user["pw"] if user and user["pw"] else DUMMY_HASH
        if len(pw) <= 256 and check_password_hash(digest, pw) and user:
            return sign_in(user["id"], user["admin"])
        flash("Identifiants incorrects.")
    return page("Inscription" if register else "Connexion", mail_ready=verification.ready())


@app.get("/inscription/demande")
def requested():
    if g.user:
        return redirect("/compte")
    if not session.get("registration"):
        return redirect("/inscription")
    return page("Inscription", step="requested", mail_ready=verification.ready(),
                address=session["registration"])


@app.route("/verification", methods=["GET", "POST"])
def verify_email():
    if g.user:
        return redirect("/compte")
    if request.method == "GET":
        return page("Inscription", step="link")
    key = request.form.get("key", "").strip().split("#")[-1]
    if re.fullmatch(r"[a-zA-Z0-9_-]{43}", key):
        session["registration_digest"] = verification.fingerprint(key)
        return redirect("/inscription/profil")
    flash("Lien incomplet. Ouvre le lien reçu par e-mail ou demande un nouvel envoi.")
    return redirect("/inscription")


@app.route("/inscription/profil", methods=["GET", "POST"])
def finish_registration():
    if g.user:
        return redirect("/compte")
    digest = session.get("registration_digest", "")
    record = q("SELECT email FROM registrations WHERE digest=? AND sent>?",
               digest, int(time.time()) - verification.LINK_LIFE).fetchone()
    if not record:
        session.pop("registration_digest", None)
        flash("Ce lien est invalide, expiré ou déjà utilisé. Demande un nouveau lien ou connecte-toi.")
        return redirect("/inscription")
    email = record["email"]
    if request.method == "GET":
        return page("Inscription", step="finish", address=email)
    nickname = profile_name()
    pw = request.form.get("pw", "")
    if nickname is None or not valid_credentials(email, pw) or request.form.get("adult") != "on":
        flash("Vérifie ton pseudo, ton mot de passe (7 à 256 caractères) et la confirmation de majorité.")
        return page("Inscription", step="finish", address=email), 400
    hashed = generate_password_hash(pw)
    with db():
        now = int(time.time())
        used = q("DELETE FROM registrations WHERE digest=? AND email=? AND sent>?",
                 digest, email, now - verification.LINK_LIFE)
        if not used.rowcount:
            flash("Ce lien a expiré ou a déjà servi.")
            return redirect("/inscription")
        user = q("INSERT OR IGNORE INTO users(email,pw,admin) VALUES(?,?,0)", email, hashed)
        if not user.rowcount:
            flash("Un profil existe déjà pour cette adresse. Connecte-toi.")
            return redirect("/connexion")
        uid = user.lastrowid
        q("INSERT INTO verified_emails(uid,verified_at) VALUES(?,?)", uid, now)
        if nickname:
            q("INSERT INTO profiles(uid,nickname) VALUES(?,?)", uid, nickname)
    response = sign_in(uid, False)
    flash("Adresse vérifiée. Bienvenue sur RmsPronos !")
    return response


def valid_invitation(digest):
    now = int(time.time())
    for item in os.getenv("RMS_TEAM_INVITES", "").split(",")[:2]:
        expiry, _, expected = item.partition(":")
        if (re.fullmatch(r"[0-9]{10}", expiry) and int(expiry) > now
                and re.fullmatch(r"[0-9a-f]{64}", expected)
                and secrets.compare_digest(expected, digest)):
            return True
    return False


@app.route("/invitation", methods=["GET", "POST"])
def team_invitation():
    if g.user:
        flash("Déconnecte-toi puis rouvre l’invitation pour activer ton accès.")
        return redirect("/compte")
    if request.method == "GET":
        return page("Inscription", step="invitation")
    check_limit()
    email = request.form.get("email", "").strip().lower()
    code = request.form.get("invite", "").strip().upper().replace("-", "").replace(" ", "")
    digest = verification.fingerprint(email + "\0" + code)
    pw = request.form.get("pw", "")
    if not valid_credentials(email, pw) or request.form.get("adult") != "on":
        flash("Vérifie ton adresse, ton mot de passe (7 à 256 caractères) et la confirmation de majorité.")
        return page("Inscription", step="invitation"), 400
    if not valid_invitation(digest):
        flash("Vérifie l’adresse associée au code. L’invitation peut aussi avoir expiré.")
        return page("Inscription", step="invitation"), 403
    user = q("SELECT id,pw,admin FROM users WHERE email=?", email).fetchone()
    if user:
        if user["admin"]:
            flash("Ce compte a déjà accès à l’administration. Connecte-toi.")
            return redirect("/connexion")
        if not user["pw"] or not check_password_hash(user["pw"], pw):
            flash("Cette adresse a déjà un compte. Utilise son mot de passe actuel.")
            return page("Inscription", step="invitation"), 403
    else:
        hashed = generate_password_hash(pw)
    try:
        with db():
            now = int(time.time())
            if not valid_invitation(digest):
                abort(403)
            if user:
                uid = user["id"]
            else:
                uid = q("INSERT INTO users(email,pw,admin) VALUES(?,?,0)", email, hashed).lastrowid
            # Toute collision annule la transaction entière, y compris l’inscription.
            q("INSERT INTO team_invitations(digest,uid,activated) VALUES(?,?,?)", digest, uid, now)
            q("UPDATE users SET admin=1,plan=0 WHERE id=? AND admin=0", uid)
            q("DELETE FROM registrations WHERE email=?", email)
    except sqlite3.IntegrityError:
        flash("Ce compte ou cette invitation a déjà servi. Connecte-toi pour retrouver ton profil.")
        return redirect("/connexion")
    response = sign_in(uid, True)
    flash("Ton accès administrateur est activé. Bienvenue dans l’équipe !")
    return response


def sign_in(uid, admin):
    session.clear()
    session.permanent = True
    session.update(uid=uid, token=secrets.token_hex(24), admin_at_login=bool(admin))
    return redirect("/admin" if admin else "/compte")


def profile_name():
    name = request.form.get("nickname", "").strip()
    if len(name) > 24 or not name.isprintable():
        return None
    return " ".join(name.split())


@app.post("/compte/profil")
def edit_profile():
    if not g.user:
        abort(403)
    name = profile_name()
    if name is None:
        flash("Choisis un pseudo de 24 caractères maximum, sans caractères de contrôle.")
        return redirect("/compte")
    with db():
        q("""INSERT INTO profiles(uid,nickname) VALUES(?,?)
             ON CONFLICT(uid) DO UPDATE SET nickname=excluded.nickname""", g.user["id"], name)
    flash("Ton profil a été mis à jour.")
    return redirect("/compte")


@app.route("/compte", methods=["GET", "POST"])
def account():
    if request.method == "POST":
        if g.user:
            now = int(time.time())
            with db():
                q("DELETE FROM revoked_sessions WHERE expires<=?", now)
                q("INSERT OR REPLACE INTO revoked_sessions VALUES(?,?)",
                  session_digest(), now + SESSION_SECONDS + 1)
        session.clear()
        return redirect("/")
    if not g.user:
        return redirect("/connexion")
    choices = q("SELECT id,title,sport,kick FROM posts WHERE draft=0 ORDER BY kick DESC,id DESC").fetchall() if g.active else []
    profile = q("SELECT nickname FROM profiles WHERE uid=?", g.user["id"]).fetchone()
    return page("Mon compte", photos=tickets.collection(q), choices=choices,
                nickname=profile["nickname"] if profile else "")


@app.get("/pronostics")
@app.get("/pronostics/<slug>")
def posts(slug=None):
    if slug and slug not in slugs:
        abort(404)
    if not g.active:
        flash("Un abonnement actif est nécessaire pour lire les pronostics.")
        return redirect("/abonnements")
    sport = request.args.get("sport")
    sql = "SELECT * FROM posts WHERE draft=0"
    params = []
    if slug:
        sql += " AND cat=?"
        params.append(slugs.index(slug))
    if sport:
        sql += " AND sport=?"
        params.append(sports.index(sport) if sport in sports else -1)
    rows = q(sql + " ORDER BY kick DESC,id DESC", *params).fetchall()
    return page(cats[slugs.index(slug)] if slug else "Pronostics", rows=rows,
                featured={r[0] for r in q("SELECT post FROM daily")},
                public_ids={r[0] for r in q("SELECT post FROM public_posts")})


def admin_page(view, edit=None, news_error_id=None):
    if view not in ("dashboard", "members", "posts", "write", "news", "tickets"):
        view = "dashboard"
    cat = request.args.get("cat", 0, type=int)
    now = time.time()
    pending = q("SELECT count(*) FROM users WHERE admin=0 AND plan>0").fetchone()[0]
    rows, members = [], []
    featured, public_ids = set(), set()
    published = drafts = active_members = 0

    if view == "dashboard":
        published, drafts = q("""
            SELECT count(*) FILTER(WHERE draft=0),count(*) FILTER(WHERE draft=1) FROM posts
        """).fetchone()
        active_members = q("SELECT count(*) FROM users WHERE admin=0 AND end>?", now).fetchone()[0]
    if view == "members":
        members = q("""
            SELECT id,email,end,plan FROM users WHERE admin=0 ORDER BY plan DESC,email
        """).fetchall()
    if view in ("posts", "dashboard"):
        sql = """
            SELECT p.id,p.cat,p.sport,p.title,p.kick,p.version,p.draft,p.result,u.email AS editor,
                   pub.post AS free,d.post AS featured
            FROM posts p LEFT JOIN users u ON p.author=u.id
            LEFT JOIN public_posts pub ON pub.post=p.id LEFT JOIN daily d ON d.post=p.id
            ORDER BY p.id DESC
        """
        rows = q(sql + (" LIMIT 5" if view == "dashboard" else "")).fetchall()
        featured = {p["id"] for p in rows if p["featured"]}
        public_ids = {p["id"] for p in rows if p["free"]}
    if edit:
        if q("SELECT post FROM daily WHERE post=?", edit["id"]).fetchone():
            featured.add(edit["id"])
        if q("SELECT post FROM public_posts WHERE post=?", edit["id"]).fetchone():
            public_ids.add(edit["id"])
    return page(
        "Administration", public_ids=public_ids, featured=featured, members=members,
        rows=rows, edit=edit, view=view, cat=cat if cat in range(len(cats)) else 0,
        clock=now, pending=pending, drafts=drafts, published=published,
        active_members=active_members, news_error_id=news_error_id,
        photos=tickets.collection(q, True) if view == "tickets" else [],
        to_review=q("SELECT count(*) FROM tickets WHERE state='pending'").fetchone()[0],
        news_drafts=news.get_drafts() if view == "news" else [],
        automatic=news.get_automatic() if view == "news" else [],
        news_checked=news.last_check() if view == "news" else "",
    )


@app.post("/admin/actualites/<int:draft_id>")
def moderate(draft_id):
    if not g.admin:
        abort(403)
    if not 0 < draft_id < 2**63:
        abort(404)
    form = request.form
    try:
        if form.get("action") == "approve":
            news.approve(draft_id, form.get("title", ""), form.get("summary", "").replace("\r\n", "\n"), form.get("date", ""))
            flash("Actualité publiée.")
        elif form.get("action") == "reject":
            news.reject(draft_id)
            flash("Article écarté de la sélection.")
        else:
            abort(400)
    except ValueError as exc:
        flash(str(exc))
        return admin_page("news", news_error_id=draft_id), 400
    return redirect("/admin?view=news")


@app.route("/admin", methods=["GET", "POST"])
def admin():
    if not g.admin:
        abort(403)
    if request.method == "POST":
        with db():
            q("BEGIN IMMEDIATE")
            if "member" in request.form:
                return update_access(request.form)
            return save_post(request.form)
    if request.args.get("edit"):
        edit = q("SELECT * FROM posts WHERE id=?", request.args["edit"]).fetchone()
        if not edit:
            abort(404)
        return admin_page("write", edit)
    return admin_page(request.args.get("view", "dashboard"))


def update_access(form):
    user = q("SELECT id,end FROM users WHERE id=? AND admin=0", form["member"]).fetchone()
    if not user or form.get("months") not in ("0", "1", "3"):
        abort(400)
    months = int(form["months"])
    end = 0
    if months:
        start = datetime.fromtimestamp(max(time.time(), user["end"]), zone)
        years, month = divmod(start.month - 1 + months, 12)
        year = start.year + years
        day = min(start.day, calendar.monthrange(year, month + 1)[1])
        end = int(start.replace(year=year, month=month + 1, day=day).timestamp())
    q("UPDATE users SET end=?,plan=0 WHERE id=?", end, user["id"])
    flash("Accès mis à jour.")
    return redirect("/admin?view=members")


def save_post(form):
    pid = form.get("edit") or form.get("post")
    if pid:
        old = q("SELECT id,version,draft FROM posts WHERE id=?", pid).fetchone()
        if not old:
            abort(404)
        pid = old["id"]
        if str(old["version"]) != form.get("version"):
            flash("Ce pronostic a changé entre-temps. Vérifie la dernière version avant de modifier.")
            return redirect(f"/admin?edit={pid}")
    if "result" in form:
        if not pid or old["draft"] or form["result"] not in (*RESULTS, PENDING):
            abort(400)
        q("UPDATE posts SET result=?,version=version+1 WHERE id=?", form["result"], pid)
        flash("Résultat enregistré.")
    else:
        write_post(form, pid)
    return redirect("/admin?view=posts")


def write_post(form, pid):
    draft = int(form.get("action") == "draft")
    title = form.get("title", "").strip()
    body = form.get("body", "").strip().replace("\r\n", "\n")
    league = form.get("league", "").strip()
    selection = form.get("selection", "").strip()
    kick = form.get("kick", "")
    if (form.get("action", "publish") not in ("publish", "draft")
            or form.get("sport") not in sports or form.get("cat") not in cats
            or not title or len(title) > 150 or len(body) > 6000
            or len(league) > 90 or len(selection) > 180
            or (not draft and (not body or not kick))):
        abort(400)

    odds = form.get("odds", "").strip().replace(",", ".")
    try:
        if kick:
            start = datetime.strptime(kick, "%Y-%m-%dT%H:%M")
            # Refuser une heure locale inexistante au passage à l’heure d’été.
            paris = datetime.fromtimestamp(start.replace(tzinfo=zone).timestamp(), zone)
            if paris.strftime("%Y-%m-%dT%H:%M") != kick:
                abort(400)
        if odds and (not re.fullmatch(r"[0-9]{1,4}([.][0-9]{1,2})?", odds)
                     or units(odds, 999999) < 100):
            abort(400)
        rate = units(form["rate"], 10000) if form.get("rate", "").strip() else None
    except (ValueError, OverflowError):
        abort(400)

    featured = int(bool(form.get("daily")))
    args = (sports.index(form["sport"]), cats.index(form["cat"]), title, kick, body,
            g.user["id"], draft, selection, odds, league, featured, rate)
    if pid:
        q("""
            UPDATE posts SET sport=?,cat=?,title=?,kick=?,body=?,author=?,draft=?,selection=?,
            odds=?,league=?,star=?,rate=?,version=version+1 WHERE id=?
        """, *args, pid)
    else:
        pid = q("""
            INSERT INTO posts(sport,cat,title,kick,body,author,draft,selection,odds,league,star,rate)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """, *args).lastrowid

    if form.get("public"):
        q("INSERT OR IGNORE INTO public_posts VALUES(?)", pid)
    else:
        q("DELETE FROM public_posts WHERE post=?", pid)
    q("DELETE FROM daily WHERE post=?", pid)
    if featured and not draft:
        day = kick[:10]
        q("""
            UPDATE posts SET star=0,version=version+1
            WHERE id IN (SELECT post FROM daily WHERE day=?)
        """, day)
        q("INSERT OR REPLACE INTO daily VALUES(?,?)", day, pid)
    if draft:
        flash("Brouillon enregistré.")
    elif form.get("public"):
        flash("Prono publié sur l’accueil.")
    else:
        flash("Prono publié dans l’espace VIP.")


def units(raw, limit):
    """Produire des centimes ou centièmes, sans passer par les flottants."""
    raw = raw.strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,7}([.][0-9]{1,2})?", raw):
        raise ValueError
    whole, _, fraction = raw.partition(".")
    value = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if value > limit:
        raise ValueError
    return value


@app.template_filter("amount")
def amount(value):
    if value is None:
        return ""
    if value < 0:
        return "−" + amount(-value)
    return f"{value // 100},{value % 100:02d}"


@app.template_filter("percent")
def percent(value):
    return amount(value).rstrip("0").rstrip(",")


def ledger(uid):
    """Recalculer le disponible à partir du suivi et des corrections de résultat."""
    rows = q("""
        SELECT t.*,coalesce(t.personal,p.result) AS status FROM tracked t
        JOIN posts p ON p.id=t.post WHERE t.uid=? ORDER BY t.rowid DESC
    """, uid)
    bets = {}
    wins = losses = pending = profit = refunds = 0
    for row in rows:
        item = dict(row)
        status, stake = item["status"], item["stake"]
        change = 0
        if status == "Gagné":
            wins += 1
            change = (stake * (item["price"] - 100) + 50) // 100
        elif status == "Perdu":
            losses += 1
            change = -stake
        elif status == PENDING:
            pending += stake
        else:
            refunds += 1
        item["change"] = change
        profit += change
        bets[item["post"]] = item
    total = wins + losses
    return dict(
        bets=bets, wins=wins, losses=losses, pending=pending, profit=profit,
        refunds=refunds, rate=round(100 * wins / total, 1) if total else None,
        offset=profit - pending,
    )


@app.route("/bankroll", methods=["GET", "POST"])
def bankroll():
    if not g.user:
        return redirect("/connexion")
    if not g.active:
        return redirect("/abonnements")
    if request.method == "POST":
        uid = g.user["id"]
        with db():
            q("BEGIN IMMEDIATE")
            if request.form.get("remove"):
                q("DELETE FROM tracked WHERE uid=?", uid)
                q("DELETE FROM balances WHERE uid=?", uid)
                flash("Bankroll supprimée.")
            else:
                try:
                    balance = units(request.form.get("balance", ""), 999999999)
                except ValueError:
                    flash("Saisis un montant positif ou nul avec deux décimales au maximum.")
                    return redirect("/compte#bankroll")
                q("""
                    INSERT INTO balances(uid,initial,balance) VALUES(?,?,?)
                    ON CONFLICT(uid) DO UPDATE SET balance=excluded.balance
                """, uid, balance, balance - ledger(uid)["offset"])
                flash("Bankroll enregistrée.")
    return redirect("/compte#bankroll")


@app.post("/suivi/<int:pid>")
def follow(pid):
    if not g.active:
        abort(403)
    if not 0 < pid < 2**63:
        abort(404)
    uid = g.user["id"]
    form = request.form
    # Une soumission concurrente doit relire le solde après toute réservation.
    with db():
        q("BEGIN IMMEDIATE")
        bank = q("SELECT balance FROM balances WHERE uid=?", uid).fetchone()
        if not bank:
            return redirect("/compte#bankroll")
        if form.get("action") == "remove":
            q("DELETE FROM tracked WHERE uid=? AND post=?", uid, pid)
            flash("Suivi supprimé et solde recalculé.")
        elif form.get("action") == "status":
            status = form.get("status", "")
            if status not in ("", *RESULTS, PENDING):
                abort(400)
            if not q("UPDATE tracked SET personal=? WHERE uid=? AND post=?",
                     status or None, uid, pid).rowcount:
                abort(404)
            flash("Résultat personnel enregistré." if status else "Suivi automatique réactivé.")
        else:
            post = q("""
                SELECT title,selection,kick,result FROM posts WHERE id=? AND draft=0
            """, pid).fetchone()
            if not post:
                abort(404)
            data = ledger(uid)
            if pid in data["bets"]:
                return redirect("/compte#suivi")
            if post["result"] != PENDING:
                flash("Ce pronostic est déjà clôturé.")
                return redirect("/compte")
            try:
                stake = units(form.get("stake", ""), 999999999)
                price = units(form.get("price", ""), 999999)
                if not stake or price < 100:
                    raise ValueError
            except ValueError:
                flash("Vérifie la mise et la cote décimale (minimum 1,00).")
                return redirect("/pronostics")
            if stake > bank["balance"] + data["offset"]:
                flash("Cette mise dépasse ton solde disponible.")
                return redirect("/compte")
            q("""
                INSERT INTO tracked(uid,post,stake,price,title,selection,kick)
                VALUES(?,?,?,?,?,?,?)
            """, uid, pid, stake, price, post["title"], post["selection"], post["kick"])
            flash("Pari enregistré. La mise est réservée.")
    return redirect("/compte#suivi")


def create_admin():
    email = input("Adresse e-mail : ").strip().lower()
    password = getpass.getpass("Mot de passe : ")
    if not valid_credentials(email, password):
        sys.exit("Adresse invalide ou mot de passe hors limite (7 à 256 caractères).")
    try:
        with app.app_context(), db():
            q("INSERT INTO users(email,pw,admin) VALUES(?,?,1)", email, generate_password_hash(password))
    except sqlite3.IntegrityError:
        sys.exit("Cette adresse est déjà utilisée. Choisis une autre adresse.")
    print("Compte administrateur créé.")


tickets.register(app, db, q, sports, units)


def run():
    from waitress import serve

    # Les en-têtes ajoutés par un navigateur ne doivent jamais suffire à
    # changer l’adresse utilisée par la limite des tentatives de connexion.
    proxy = os.getenv("TRUSTED_PROXY")
    options = {}
    if proxy:
        options.update(
            trusted_proxy=str(ipaddress.ip_address(proxy)), trusted_proxy_count=1,
            trusted_proxy_headers={"x-forwarded-for"},
        )
    news.start()
    verification.start(app, db)
    serve(
        app, host=os.getenv("BIND_HOST", "0.0.0.0"), port=int(os.getenv("PORT", "3000")),
        url_scheme="https" if app.config["SESSION_COOKIE_SECURE"] else "http",
        max_request_body_size=tickets.MAX_BODY, **options,
    )


if __name__ == "__main__":
    if "admin" in sys.argv:
        create_admin()
    else:
        run()
