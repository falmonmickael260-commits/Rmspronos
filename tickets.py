"""Photos de tickets. Les images restent dans la base privée, jamais dans static/."""
from io import BytesIO
import json
import math
import secrets
import threading
import time

from flask import abort, flash, g, redirect, request, Response
from PIL import Image, ImageDraw, ImageOps

MAX_UPLOAD = 8 * 1024 * 1024
MAX_BODY = MAX_UPLOAD + 65536
MAX_BYTES = 160 * 1024 * 1024
_decode = threading.BoundedSemaphore(1)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets(
  id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
  created INTEGER NOT NULL, sport INTEGER NOT NULL, odds INTEGER NOT NULL,
  result TEXT NOT NULL, post INTEGER REFERENCES posts(id),
  state TEXT NOT NULL CHECK(state IN ('private','pending','public','rejected')),
  featured INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 0,
  published INTEGER, photo BLOB NOT NULL, thumb BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS ticket_owner ON tickets(owner,created DESC);
CREATE INDEX IF NOT EXISTS ticket_wall ON tickets(state,featured DESC,published DESC);
"""
FIELDS = """t.id,t.created,t.sport,t.odds,t.result,t.state,t.featured,t.version,
            t.published,u.admin AS team"""
BASE = " FROM tickets t JOIN users u ON u.id=t.owner "
WALL = "t.state='public' AND t.result='Gagné'"


def notify(message):
    flash(message, "ticket")


def gallery(q):
    return q(f"""SELECT {FIELDS} {BASE} WHERE {WALL}
        ORDER BY t.featured DESC, t.published DESC, t.id LIMIT 24""").fetchall()


def collection(q, moderation=False):
    if moderation:
        where, args = "t.state IN ('pending','public')", ()
    else:
        where, args = "t.owner=?", (g.user["id"],)
    return q(f"""SELECT {FIELDS},CASE WHEN ? THEN p.title END AS match_name {BASE}
        LEFT JOIN posts p ON p.id=t.post AND p.draft=0
        WHERE {where} ORDER BY (t.state='pending') DESC,t.featured DESC,t.created DESC,t.id""",
        g.active, *args).fetchall()


def _masks(value):
    try:
        boxes = json.loads(value)
        if not isinstance(boxes, list) or len(boxes) > 24:
            raise ValueError
        for rect in boxes:
            if not isinstance(rect, list) or len(rect) != 4 or any(
                    type(v) not in (int, float) or not 0 <= v <= 1 for v in rect):
                raise ValueError
            if rect[0] >= rect[2] or rect[1] >= rect[3]:
                raise ValueError
        return boxes
    except (ValueError, RecursionError):
        abort(400)


def _encode(img, quality):
    output = BytesIO()
    img.save(output, "WEBP", quality=quality, method=3)
    return output.getvalue()


def prepare(data, boxes):
    """Réencodage opaque après rotation EXIF. Aucune métadonnée ni original conservé."""
    if not _decode.acquire(timeout=4):
        abort(503)
    try:
        try:
            with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
                w,h = source.size
                if min(w,h) < 80 or w*h > 18_000_000 or max(w,h)>10000 or getattr(source, "is_animated", False):
                    raise ValueError
                source.thumbnail((1600,1600), Image.Resampling.LANCZOS)
                upright = ImageOps.exif_transpose(source)
                image = Image.new("RGB", upright.size, "white")
                if upright.has_transparency_data:
                    layer = upright.convert("RGBA")
                    image.paste(layer, mask=layer.getchannel("A"))
                else:
                    image.paste(upright)
            draw = ImageDraw.Draw(image)
            for x1,y1,x2,y2 in boxes:
                # Déborder légèrement pour masquer aussi les pixels de bord.
                draw.rectangle((int(x1*image.width)-2, int(y1*image.height)-2,
                                math.ceil(x2*image.width)+2, math.ceil(y2*image.height)+2), fill="#101010")
            full = _encode(image, 86)
            image.thumbnail((440,540), Image.Resampling.LANCZOS)
            return full, _encode(image, 79)
        except (ValueError, OSError, Image.DecompressionBombError, SyntaxError, EOFError, OverflowError):
            raise ValueError("Photo illisible ou trop grande. Utilise une image fixe JPEG, PNG ou WebP de 18 Mpx maximum.") from None
    finally:
        _decode.release()


def register(app, db, q, sports, units):
    @app.get("/tickets/<key>/<size>")
    def ticket_image(key, size):
        if size not in ("photo","thumb"):
            abort(404)
        uid = g.user["id"] if g.user else -1
        row = q(f"""SELECT t.{size} AS data FROM tickets t WHERE t.id=? AND
             (({WALL}) OR t.owner=? OR (? AND t.state='pending'))""", key, uid, g.admin).fetchone()
        if not row:
            abort(404)
        return Response(row["data"], mimetype="image/webp", headers={
            "Cross-Origin-Resource-Policy":"same-origin", "X-Robots-Tag":"noindex, noimageindex"})

    @app.post("/tickets")
    def ticket_upload():
        if not g.active:
            abort(403)
        form = request.form
        uid = g.user["id"]
        try:
            sport = sports.index(form.get("sport"))
            odds = units(form.get("odds",""),999999)
            result = form.get("result")
            if odds < 100 or result not in ("Gagné","Perdu","Annulé"):
                raise ValueError
        except ValueError:
            abort(400)
        share = form.get("share") == "yes"
        if share and (result != "Gagné" or not form.get("checked")):
            abort(400)
        upload = request.files.get("photo")
        if not upload:
            abort(400)
        data = upload.read(MAX_UPLOAD+1)
        if len(data)>MAX_UPLOAD:
            abort(413)
        try:
            full, thumb = prepare(data, _masks(form.get("masks","[]")))
        except ValueError as exc:
            notify(str(exc))
            return redirect("/compte#tickets")
        state = ("public" if g.admin else "pending") if share else "private"
        now = int(time.time())
        with db():
            q("BEGIN IMMEDIATE")
            post = form.get("post") or None
            if post and not q("SELECT id FROM posts WHERE id=? AND sport=? AND draft=0",post,sport).fetchone():
                notify("Le pronostic doit être publié et correspondre au sport du ticket.")
                return redirect("/compte#tickets")
            if q("SELECT count(*) FROM tickets WHERE owner=?",uid).fetchone()[0] >= (60 if g.admin else 12):
                notify("Ta galerie est pleine. Supprime un ticket pour en ajouter un autre.")
                return redirect("/compte#tickets")
            used = q("SELECT coalesce(sum(length(photo)+length(thumb)),0) FROM tickets").fetchone()[0]
            if used + len(full) + len(thumb) > MAX_BYTES:
                notify("L’espace photo est plein. Contacte l’équipe.")
                return redirect("/compte#tickets")
            q("""INSERT INTO tickets(id,owner,created,sport,odds,result,post,state,published,photo,thumb)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",secrets.token_urlsafe(18),uid,now,sport,odds,result,post,state,
              now if state=="public" else None,full,thumb)
        notify({"private":"Ticket enregistré dans tes photos privées.",
               "pending":"Ticket envoyé à la modération.",
               "public":"Ticket de l’équipe publié sur le mur."}[state])
        return redirect("/compte#tickets")

    @app.post("/tickets/<key>")
    def ticket_manage(key):
        if not g.user:
            abort(403)
        f = request.form
        action = f.get("action")
        mine = action in ("delete","withdraw","share")
        target = "/compte#tickets" if mine else "/admin?view=tickets"
        with db():
            q("BEGIN IMMEDIATE")
            row = q("SELECT owner,state,version,result FROM tickets WHERE id=?",key).fetchone()
            if not row or (mine and row["owner"] != g.user["id"]):
                abort(404)
            if not mine and not g.admin:
                abort(403)
            # Le propriétaire peut retirer son accord même si un modérateur
            # vient de publier ou de mettre la photo en avant dans un autre onglet.
            if action not in ("withdraw", "delete") and str(row["version"]) != f.get("version"):
                notify("Ce ticket a changé. Vérifie son état avant de réessayer.")
                return redirect(target)
            state = row["state"]
            if action == "delete":
                q("DELETE FROM tickets WHERE id=?",key)
                notify("Photo supprimée.")
                return redirect(target)
            if action == "withdraw":
                if state not in ("pending","public"):
                    notify("Ce ticket est déjà privé.")
                    return redirect(target)
                state = "private"
            elif action == "share" and state == "private" and g.active and f.get("checked") and row["result"]=="Gagné":
                state = "public" if g.admin else "pending"
            elif action == "reject" and state in ("pending","public"):
                state = "rejected"
            elif action == "approve" and state == "pending" and row["result"]=="Gagné" and f.get("checked"):
                boxes = _masks(f.get("masks","[]"))
                if boxes:
                    full,thumb = prepare(q("SELECT photo FROM tickets WHERE id=?",key).fetchone()[0],boxes)
                    q("UPDATE tickets SET photo=?,thumb=? WHERE id=?",full,thumb,key)
                state = "public"
            elif action == "feature" and state == "public":
                q("UPDATE tickets SET featured=1-featured,version=version+1 WHERE id=?",key)
                notify("Mise en avant actualisée.")
                return redirect(target)
            else:
                abort(400)
            q("""UPDATE tickets SET state=?,published=?,featured=?,version=version+1 WHERE id=?""",
                state,int(time.time()) if state=="public" else None,
                int(state=="public" and action=="approve" and bool(f.get("featured"))),key)
            notify({"private":"Le ticket est de nouveau privé.", "rejected":"Ticket écarté du mur.",
                   "pending":"Ticket envoyé à la modération.", "public":"Ticket publié sur le mur."}[state])
        return redirect(target)
