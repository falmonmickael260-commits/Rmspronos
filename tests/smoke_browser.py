"""Parcours navigateur sur copie jetable du site et base SQLite vierge.

Installer les dépendances du projet puis playwright dans un environnement de test.
Lancer python -m playwright install chromium si Chromium n'est pas installé.
Exécuter python tests/smoke_browser.py depuis la racine du site.
Ajouter --motion pour tester aussi les interactions avec les animations activées.
"""
import json
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
from contextlib import chdir, contextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
ADMIN = "redaction@example.test"
MEMBER = "membre@example.test"
PASSWORD = secrets.token_urlsafe(24)
MAILBOX = {}
VIP = "Test privé"
FREE = "Test public"
PARIS = ZoneInfo("Europe/Paris")


@contextmanager
def temporary_site():
    with tempfile.TemporaryDirectory() as folder, chdir(folder):
        target = Path(folder).resolve()
        for name in ("app.py", "news.py", "tickets.py", "verification.py", "sports_results.py"):
            shutil.copyfile(ROOT / name, target / name)
        # Réserver deux vraies brèves à la simulation locale du flux RSS.
        articles = json.loads((ROOT / "news_seed.json").read_text(encoding="utf-8"))
        (target / "news_seed.json").write_text(json.dumps(articles[2:]), encoding="utf-8")
        for name in ("templates", "static"):
            shutil.copytree(ROOT / name, target / name)
        database = target / "test.sqlite"
        os.environ.update(DATABASE=str(database), HTTPS="0", SITE_URL="",
                          NEWS_AUTO="0", NEWS_DB=str(target / "news.sqlite"),
                          NEWS_FEEDS="", SECRET_KEY=secrets.token_hex(32))
        sys.path.insert(0, folder)
        import app
        app.verification.ready = lambda: True
        app.verification.send = lambda email, link: MAILBOX.update({email:link}) or True
        app.app.config["SITE_URL"] = "https://rms.example.test"

        with app.app.app_context():
            if Path(app.q("pragma database_list").fetchone()[2]).resolve() != database:
                raise RuntimeError("La base SQLite active doit être celle du test.")
            app.q("insert into users(email,pw,admin) values(?,?,1)",
                  ADMIN, generate_password_hash(PASSWORD))
            app.db().commit()
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", 0, app.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port), app, articles[:2]
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


def journal(page):
    page.goto("/rubriques")
    page.locator(".menu-open").tap()
    page.locator("#menu nav a[href='/actualites']").tap()
    expect(page).to_have_url("/actualites")
    stories = page.locator("article.story")
    sports = stories.locator(".byline b")
    assert set(sports.all_text_contents()) == {"Foot", "Tennis", "Basket", "Hockey"}
    dates = stories.locator("time").evaluate_all("els => els.map(el => el.dateTime)")
    links = stories.locator("a").evaluate_all("els => els.map(el => el.href)")
    assert len(dates) == len(set(links)) == stories.count()
    assert dates == sorted(dates, reverse=True)
    page.locator("nav a[href='/actualites?sport=Tennis']").tap()
    expect(page).to_have_url("/actualites?sport=Tennis")
    assert set(sports.all_text_contents()) == {"Tennis"}


def moderate(app, admin, guest, articles):
    keep, reject = articles
    items = "".join(
        f"<item><title>{escape(a['title'])}</title><link>{escape(a['url'])}</link></item>"
        for a in (keep, keep, reject)
    )
    feed = f"<rss><channel>{items}</channel></rss>".encode()
    with patch.object(app.news, "_download", return_value=feed), patch.dict(app.news.sports_results.LEAGUES, clear=True):
        count = app.news.refresh()
    assert count == 2, "Un doublon du flux RSS doit être ignoré."
    guest.goto("/actualites")
    expect(guest.locator("main")).not_to_contain_text(keep["title"])
    admin.goto("/admin?view=news")
    reviews = admin.locator("details.review")
    expect(reviews).to_have_count(2)
    item = reviews.filter(has_text=keep["title"])
    item.locator("summary").click()
    for field in ("date", "title", "summary"):
        item.locator(f"[name={field}]").fill(keep[field])
    item.locator("button[value=approve]").click()
    expect(reviews).to_have_count(1)
    reviews.locator("summary").click()
    reviews.locator("button[value=reject]").click()
    expect(reviews).to_have_count(0)
    guest.reload()
    expect(guest.locator("main")).to_contain_text(keep["summary"])
    expect(guest.locator("main")).not_to_contain_text(reject["title"])


def sign_in(page, email):
    registration = email == MEMBER
    if registration:
        page.goto("/")
        page.locator("header a[href='/inscription']").tap()
        expect(page).to_have_url("/inscription")
    else:
        page.goto("/connexion")
    form = page.locator("form:has([name=email])")
    form.locator("[name=email]").fill(email)
    if registration:
        form.locator("[name=adult]").check()
        form.locator("button").click()
        expect(page).to_have_url("/inscription/demande")
        page.goto(MAILBOX[email].removeprefix("https://rms.example.test"))
        expect(page).to_have_url("/inscription/profil")
        form = page.locator("form:has([name=nickname])")
    form.locator("[name=pw]").fill(PASSWORD)
    if registration:
        form.locator(".password button").tap()
        expect(form.locator("[name=pw]")).to_have_attribute("type", "text")
        form.locator(".password button").tap()
        expect(form.locator("[name=pw]")).to_have_attribute("type", "password")
        form.locator("[name=adult]").check()
        form.locator("[name=nickname]").fill("Alex")
    form.locator("button:not([type=button])").click()
    expect(page).to_have_url("/compte" if registration else "/admin")


def activate(admin, months):
    admin.goto("/admin?view=members")
    admin.locator("#search").fill(MEMBER)
    entry = admin.locator("article").filter(has_text=MEMBER)
    if months == "3":
        expect(entry.locator("[name=months]")).to_have_value(months)
    entry.locator("[name=months]").select_option(months)
    entry.locator("form button").click()
    expect(entry).to_contain_text("Actif")


def dashboard(admin, counts):
    admin.goto("/admin")
    expect(admin.locator(".metrics strong")).to_have_text(counts)


def budget(member, amount):
    member.locator("#balance").fill(amount)
    member.locator("form:has(#balance) button").click()
    expect(member.locator("#balance")).to_have_value(amount)


def subscribe(admin, member):
    sign_in(member, MEMBER)
    expect(member.locator(".profile-owner strong")).to_have_text("Alex")
    expect(member.locator(".identity")).to_contain_text("Profil gratuit")
    member.locator(".edit-name summary").tap()
    member.locator(".edit-name input[name=nickname]").fill("Alex RMS")
    member.locator(".edit-name button").tap()
    expect(member.locator(".profile-owner strong")).to_have_text("Alex RMS")
    member.goto("/abonnements")
    member.locator("[name=plan][value='3']").tap()
    expect(member).to_have_url("/compte")
    expect(member.locator("#bankroll")).to_have_count(0)
    member.goto("/pronostics")
    expect(member).to_have_url("/abonnements")
    assert member.request.get("/admin").status == 403
    sign_in(admin, ADMIN)
    dashboard(admin, ["0", "0", "0", "1"])
    activate(admin, "3")
    member.goto("/compte")
    remaining = int(member.locator("body").get_attribute("data-end")) - time.time()
    assert 88 < remaining / 86400 < 93, "La durée activée doit être de trois mois."
    budget(member, "100,03")
    member.locator("#portion").fill("12,5")
    expect(member.locator("#stake")).to_contain_text("12,50")
    expect(member.locator("#remaining")).to_contain_text("87,53")


def publish(admin, member, guest):
    admin.goto("/admin?view=write&cat=1")
    form = admin.locator("#compose")
    expect(form.locator("[name=cat]:checked")).to_have_value("Paris fun")
    form.locator("[name=sport][value=Tennis]").check()
    form.locator("[name=title]").fill(VIP)
    form.locator("[value=draft]").click()
    entry = admin.locator(".entry").filter(has_text=VIP)
    expect(entry).to_contain_text("Brouillon")
    dashboard(admin, ["0", "1", "1", "0"])
    admin.goto("/admin?view=posts")
    member.goto("/pronostics")
    expect(member.locator("main")).not_to_contain_text(VIP)
    admin.locator("#state").select_option("Brouillon")
    entry.locator("a[href*='edit=']").click()
    today = datetime.now(PARIS).date().isoformat()
    for field, value in {
        "kick": today + "T00:00", "league": "Test", "selection": "Choix privé",
        "odds": "1.85", "rate": "12,5", "body": "Analyse privée de test",
    }.items():
        form.locator(f"[name={field}]").fill(value)
    expect(form.locator("#price")).to_contain_text("1,85")
    expect(form.locator("#analysis")).to_contain_text("Analyse privée de test")
    expect(form.locator("[name=public]")).not_to_be_checked()
    form.locator("[value=publish]").click()
    expect(entry).to_contain_text("VIP")
    admin.goto("/admin?view=write&cat=2")
    form.locator("[name=title]").fill(FREE)
    form.locator("[name=kick]").fill(today + "T23:59")
    form.locator("[name=body]").fill("Analyse publique de test")
    form.locator("[name=public]").check()
    form.locator("[name=daily]").check()
    form.locator("[value=publish]").click()
    guest.goto("/")
    expect(guest.locator("#public")).to_contain_text("Analyse publique de test")
    expect(guest.locator("main")).not_to_contain_text(VIP)
    now = datetime.now(PARIS)
    if now.date().isoformat() == today and (now.hour, now.minute) < (23, 59):
        expect(guest.locator("#daily [role=timer]")).to_be_visible()
    admin.locator("#search").fill(FREE)
    expect(entry).to_be_hidden()
    admin.locator(".entry").filter(has_text=FREE).locator("a[href*='edit=']").click()
    form.locator("[name=kick]").fill(today + "T00:00")
    form.locator("[name=daily]").uncheck()
    form.locator("[value=publish]").click()
    dashboard(admin, ["2", "0", "1", "0"])
    admin.goto("/admin?view=posts")


def follow(member, title, stake, price, expected):
    member.goto("/pronostics/fun?sport=Tennis" if title == VIP else "/pronostics/safe")
    tip = member.locator("article").filter(has_text=title)
    if title == VIP:
        expect(member.locator("main")).not_to_contain_text(FREE)
        expect(tip).to_contain_text("12,50")
        expect(tip.locator("[name=price]")).to_have_value("1,85")
    tip.locator("summary").click()
    tip.locator("[name=stake]").fill(stake)
    tip.locator("[name=price]").fill(price)
    tip.locator("form button").click()
    expect(member.locator("#balance")).to_have_value(expected)


def settle(admin, title, result):
    entry = admin.locator(".entry").filter(has_text=title)
    entry.locator("[name=result]").select_option(result)
    entry.locator("form button").click()
    expect(entry.locator("[name=result]")).to_have_value(result)


def personal(member, status):
    member.locator("#suivi summary").click()
    item = member.locator("#suivi article").filter(has_text=VIP)
    item.locator("[name=status]").select_option(status)
    item.locator("button[value=status]").click()


def results(admin, member, guest):
    follow(member, VIP, "100,04", "1,90", "100,03")
    follow(member, VIP, "10,25", "1,90", "89,78")
    follow(member, FREE, "5", "2", "84,78")
    expect(member.locator("#suivi")).to_contain_text("15,25")
    member.goto("/pronostics")
    expect(member.locator("[name=stake]")).to_have_count(0)
    settle(admin, VIP, "Gagné")
    settle(admin, FREE, "Perdu")
    member.goto("/compte")
    # Gain de 9,225 € arrondi à 9,23 €, perte de 5 €.
    balance = member.locator("#balance")
    expect(balance).to_have_value("104,26")
    half = re.compile(r"50(?:,0)?\s*%")
    expect(member.locator("#suivi")).to_contain_text(half)
    guest.reload()
    expect(guest.locator("#results")).to_contain_text(VIP)
    expect(guest.locator("#results")).to_contain_text(half)
    expect(guest.locator("main")).not_to_contain_text("Analyse privée de test")
    guest.locator("[aria-label='Résultat suivant']").click()
    expect(guest.locator("#results output")).to_contain_text("2 / 2")
    personal(member, "Perdu")
    expect(balance).to_have_value("84,78")
    settle(admin, VIP, "Annulé")
    member.reload()
    expect(balance).to_have_value("84,78")
    guest.reload()
    expect(guest.locator("#results")).not_to_contain_text(half)
    personal(member, "")
    expect(balance).to_have_value("95,03")
    settle(admin, VIP, "Gagné")
    member.reload()
    expect(balance).to_have_value("104,26")
    budget(member, "101,02")
    expect(member.locator("#bankroll")).to_contain_text("100,03")
    member.locator("#suivi summary").click()
    member.locator("#suivi article").filter(has_text=FREE).locator("[value=remove]").click()
    expect(balance).to_have_value("106,02")
    admin.locator(".entry").filter(has_text=FREE).locator("a[href*='edit=']").click()
    admin.locator("#compose [value=draft]").click()
    guest.reload()
    expect(guest.locator("main")).not_to_contain_text(FREE)
    expect(guest.locator("#results")).to_contain_text(re.compile(r"100(?:,0)?\s*%"))


def expiration(app, admin, member):
    with app.app.app_context():
        app.q("update users set end=? where email=?", int(time.time()) + 4, MEMBER)
        app.db().commit()
    member.goto("/pronostics")
    expect(member.locator("main")).to_contain_text("Analyse privée de test")
    expect(member).to_have_url("/abonnements", timeout=8000)
    member.goto("/bankroll")
    expect(member).to_have_url("/abonnements")
    member.goto("/compte")
    expect(member.locator("#bankroll")).to_have_count(0)
    activate(admin, "1")
    member.reload()
    expect(member.locator("#balance")).to_have_value("106,02")
    member.locator("button[name=remove]").click()
    expect(member.locator("#suivi")).to_have_count(0)
    expect(member.locator("#balance")).to_have_value("")
    member.locator(".identity form[action='/compte'] button").tap()
    expect(member).to_have_url("/")
    member.goto("/compte")
    expect(member).to_have_url("/connexion")


def main():
    errors = []
    motion = "no-preference" if "--motion" in sys.argv else "reduce"
    with temporary_site() as (base, app, articles), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))

        def visitor(width):
            page = browser.new_page(base_url=base, viewport={"width": width, "height": 900},
                                    has_touch=width < 1000, reduced_motion=motion,
                                    timezone_id="Europe/Paris", locale="fr-FR")
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
            page.on("dialog", lambda dialog: dialog.accept())
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(base + "/") else route.abort())
            return page

        admin, member, guest = visitor(1440), visitor(390), visitor(768)
        journal(member)
        subscribe(admin, member)
        moderate(app, admin, guest, articles)
        publish(admin, member, guest)
        results(admin, member, guest)
        expiration(app, admin, member)
        browser.close()
    assert not errors, errors
    print("OK • Actualités, inscription, activation, publications, suivi, résultats, corrections et expiration.")


if __name__ == "__main__":
    main()
