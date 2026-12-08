#!/usr/bin/env python3
"""
Hobbywiki-bot (GitHub Actions-versie)
=====================================
Draait elke paar minuten in GitHub Actions. Haalt nieuwe Telegram-berichten op,
zet ze als Markdown in docs/, en stopt dan weer. De workflow slaat de wijzigingen
op en publiceert de website.

- Alleen standaardbibliotheek van Python: niets te installeren.
- Geheugen (waar de bot gebleven was, laatst gebruikte pagina) staat in bot/status.json.

Instellingen (in GitHub → Settings → Secrets and variables → Actions):
  Secret   TELEGRAM_TOKEN          token van @BotFather
  Variable TOEGESTANE_CHATS        groep-ID('s), bv. -100123456789
  Variable TOEGESTANE_GEBRUIKERS   persoonlijke ID('s), optioneel
  Variable STANDAARD_PAGINA        optioneel, standaard "Algemeen"
"""

import hashlib
import json
import os
import posixpath
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone


# --------------------------------------------------------------------------
# Instellingen
# --------------------------------------------------------------------------

def _lijst(waarde):
    uit = set()
    for deel in re.split(r"[,\s;]+", waarde or ""):
        if deel.strip():
            try:
                uit.add(int(deel))
            except ValueError:
                print(f"Let op: '{deel}' is geen geldig Telegram-ID.", flush=True)
    return uit


TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
TOEGESTANE_GEBRUIKERS = _lijst(os.environ.get("TOEGESTANE_GEBRUIKERS", ""))
TOEGESTANE_CHATS = _lijst(os.environ.get("TOEGESTANE_CHATS", ""))
STANDAARD_PAGINA = (os.environ.get("STANDAARD_PAGINA") or "Algemeen").strip()
TIJDZONE = os.environ.get("TIJDZONE", "Europe/Amsterdam")
REPO = os.environ.get("GITHUB_REPOSITORY", "gebruiker/hobbywiki")
SITE_URL = os.environ.get("SITE_URL", "").strip()

ROOT = os.environ.get("WIKI_MAP", os.getcwd())
DOCS = os.path.join(ROOT, "docs")
STATUS_BESTAND = os.path.join(ROOT, "bot", "status.json")
MAANDEN = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def log(*delen):
    print(*delen, flush=True)


def site_url():
    if SITE_URL:
        return SITE_URL.rstrip("/") + "/"
    eigenaar, _, repo = REPO.partition("/")
    eigenaar = eigenaar.lower()
    if repo.lower() == f"{eigenaar}.github.io":
        return f"https://{eigenaar}.github.io/"
    return f"https://{eigenaar}.github.io/{repo}/"


# --------------------------------------------------------------------------
# Hulpfuncties
# --------------------------------------------------------------------------

def nu_lokaal():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(TIJDZONE))
    except Exception:  # noodoplossing: Nederlandse zomertijd
        utc = datetime.now(timezone.utc)

        def laatste_zondag(maand):
            d = datetime(utc.year, maand, 31, 1, tzinfo=timezone.utc)
            return d - timedelta(days=(d.weekday() + 1) % 7)

        uren = 2 if laatste_zondag(3) <= utc < laatste_zondag(10) else 1
        return utc.astimezone(timezone(timedelta(hours=uren)))


def tijd_van(msg):
    """Tijdstip waarop het bericht verstuurd is (niet wanneer de bot het verwerkt)."""
    lokaal = nu_lokaal()
    if msg.get("date"):
        return datetime.fromtimestamp(msg["date"], timezone.utc).astimezone(lokaal.tzinfo)
    return lokaal


def datum_tekst(dt):
    return f"{dt.day} {MAANDEN[dt.month - 1]} {dt.year}, {dt:%H:%M}"


def _ascii_slug(tekst):
    tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", tekst).strip("-")


def standaard_slug():
    return _ascii_slug(STANDAARD_PAGINA) or "algemeen"


def maak_slug(tekst):
    s = _ascii_slug(tekst)
    return s if s and s != "index" else standaard_slug()


def maak_pad(tag):
    """'Documentatie/F-14_Tomcat' -> 'documentatie/f-14-tomcat'"""
    delen = []
    for deel in tag.split("/"):
        s = _ascii_slug(deel)
        if not s:
            continue
        if s == "index":
            s = "overzicht"
        delen.append(s)
    if not delen:
        return standaard_slug()
    if delen[0] == "afbeeldingen":
        delen[0] = "afbeeldingen-pagina"
    return "/".join(delen)


def alle_paginas():
    """Alle pagina's als pad zonder .md, bv. ['algemeen', 'documentatie/f-14']"""
    uit = []
    for map_, submappen, bestanden in os.walk(DOCS):
        submappen[:] = sorted(m for m in submappen if m != "afbeeldingen" and not m.startswith("."))
        rel = os.path.relpath(map_, DOCS).replace(os.sep, "/")
        for b in sorted(bestanden):
            if b.endswith(".md") and b != "index.md":
                uit.append(b[:-3] if rel == "." else f"{rel}/{b[:-3]}")
    return uit


def zoek_pagina(naam):
    """Bestaande pagina met deze naam, in welke map dan ook (of None).
    Een map met die naam (bv. documentatie/dg-1000/) telt ook: dan is het de index.md daarvan."""
    for pad in alle_paginas():
        if pad.rsplit("/", 1)[-1] == naam:
            return pad
    for map_, submappen, _ in os.walk(DOCS):
        submappen[:] = sorted(m for m in submappen if m != "afbeeldingen" and not m.startswith("."))
        rel = os.path.relpath(map_, DOCS).replace(os.sep, "/")
        if rel != "." and rel.rsplit("/", 1)[-1] == naam:
            return naar_map_index(rel)
    return None


def naar_map_index(slug):
    """Is 'slug' een map in plaats van een pagina (bv. documentatie/dg-1000 met daaronder
    romp- en vleugelpagina's)? Dan gaat het naar de index.md van die map. Zo ontstaat er geen
    losse dg-1000.md naast de map dg-1000/, die dezelfde URL zou krijgen."""
    if not os.path.exists(os.path.join(DOCS, f"{slug}.md")) and os.path.isdir(os.path.join(DOCS, slug)):
        return f"{slug}/index"
    return slug


def maak_titel(tag):
    t = re.sub(r"_+", " ", tag.rstrip("/").rsplit("/", 1)[-1]).strip(" :;,.!?")
    return (t[:1].upper() + t[1:]) if t else STANDAARD_PAGINA


HASHTAGS = re.compile(r"^\s*((?:#[^\s#]+\s+)*#[^\s#]+)\s*(.*)$", re.DOTALL)


def splits_hashtag(tekst):
    """'#modelbouw Tip' -> ('modelbouw', 'Tip')
    '#documentatie #DG-1000 Tekst' of '#documentatie/DG-1000 Tekst' -> ('documentatie/DG-1000', 'Tekst')"""
    m = HASHTAGS.match(tekst or "")
    if not m:
        return None, (tekst or "").strip()
    tags = [t.lstrip("#") for t in m.group(1).split()]
    return "/".join(tags), m.group(2).strip()


def escape_naam(naam):
    return re.sub(r"([\\*_`\[\]<>#])", r"\\\1", naam or "Iemand")


def maak_blok(naam, wanneer, tekst, afbeelding=None):
    delen = [f"\n\n---\n\n**{escape_naam(naam)}** · {wanneer}\n"]
    if afbeelding:
        delen.append(f"\n![foto]({afbeelding}){{ loading=lazy }}\n")
    if tekst:
        delen.append(f"\n{tekst}\n")
    return "".join(delen)


TEKST_EXTENSIES = (".md", ".markdown", ".txt")
MAX_BESTAND = 1024 * 1024  # 1 MB tekst is ruim genoeg voor een wikipagina


def is_tekstbestand(document):
    naam = (document.get("file_name") or "").lower()
    return naam.endswith(TEKST_EXTENSIES)


def decodeer(data):
    """Bytes -> tekst. Eerst UTF-8 (met of zonder BOM), anders Windows-1252
    (zo slaat Kladblok/Word op een Nederlandse Windows-laptop vaak op)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        tekst = data.decode("utf-16")
    else:
        try:
            tekst = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            tekst = data.decode("cp1252", "replace")
    return tekst.replace("\r\n", "\n").replace("\r", "\n").strip("\n")


KOP = re.compile(r"^(#{1,6})(\s)")
CODEBLOK = re.compile(r"^\s*(```|~~~)")


def koppen_omlaag(tekst):
    """'# Kop' -> '## Kop' enz. (maximaal ######). Code-blokken blijven ongemoeid."""
    uit, in_code = [], False
    for regel in tekst.split("\n"):
        if CODEBLOK.match(regel):
            in_code = not in_code
        elif not in_code:
            m = KOP.match(regel)
            if m and len(m.group(1)) < 6:
                regel = "#" + regel
        uit.append(regel)
    return "\n".join(uit)


def eerste_kop(tekst):
    """Titel uit een '# Kop' op de eerste regel, plus de rest van de tekst."""
    eerste, _, rest = tekst.partition("\n")
    if eerste.startswith("# "):
        return eerste[2:].strip(), rest.strip("\n")
    return None, tekst


def sleutel(gebruiker):
    """Telegram-ID niet leesbaar opslaan in de (openbare) repository."""
    return hashlib.sha256(f"hobbywiki-{gebruiker}".encode()).hexdigest()[:16]


def lees_tekst(pad):
    try:
        with open(pad, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def schrijf_tekst(pad, tekst):
    os.makedirs(os.path.dirname(pad), exist_ok=True)
    with open(pad, "w", encoding="utf-8") as f:
        f.write(tekst)


# --------------------------------------------------------------------------
# Telegram
# --------------------------------------------------------------------------

class TelegramFout(Exception):
    pass


def http(methode, url, data=None, timeout=60, ruw=False):
    body, headers = None, {}
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=methode, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            inhoud = r.read()
            return r.status, (inhoud if ruw else (json.loads(inhoud) if inhoud else None))
    except urllib.error.HTTPError as e:
        inhoud = e.read()
        try:
            return e.code, json.loads(inhoud)
        except Exception:
            return e.code, inhoud.decode("utf-8", "replace")


def tg(methode, **params):
    status, res = http("POST", f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{methode}", data=params)
    if status != 200 or not isinstance(res, dict) or not res.get("ok"):
        raise TelegramFout(f"{methode}: {status} {res}")
    return res["result"]


def tg_download(file_id):
    info = tg("getFile", file_id=file_id)
    status, inhoud = http("GET", f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{info['file_path']}",
                          timeout=120, ruw=True)
    if status != 200:
        raise TelegramFout(f"Download mislukt: {status}")
    return inhoud, (os.path.splitext(info["file_path"])[1].lower() or ".jpg")


def antwoord(msg, tekst):
    try:
        tg("sendMessage", chat_id=msg["chat"]["id"], text=tekst,
           reply_to_message_id=msg["message_id"], disable_web_page_preview=True,
           allow_sending_without_reply=True)
    except Exception as e:
        log("Kon geen antwoord sturen:", e)


def bevestig(msg, tekst):
    if msg["chat"]["type"] != "private":
        try:
            tg("setMessageReaction", chat_id=msg["chat"]["id"], message_id=msg["message_id"],
               reaction=[{"type": "emoji", "emoji": "👍"}])
            return
        except Exception:
            pass
    antwoord(msg, tekst)


# --------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------

def laad_status():
    try:
        with open(STATUS_BESTAND, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("offset", 0)
    s.setdefault("onderwerp", {})
    s.setdefault("laatste", {})
    return s


def bewaar_status(s):
    schrijf_tekst(STATUS_BESTAND, json.dumps(s, ensure_ascii=False, indent=1) + "\n")


# --------------------------------------------------------------------------
# Berichten verwerken
# --------------------------------------------------------------------------

HELP = """📒 Hobbywiki-bot

Zo voeg je iets toe:
• #onderwerp + je tekst → komt op de pagina 'Onderwerp'
   Voorbeeld: #modelbouw Nieuwe lijm werkt goed op hout
• Zonder # → op de pagina die jij het laatst gebruikte
• Foto's: stuur een foto, eventueel met #onderwerp in het bijschrift
• Uitgewerkte tekst: stuur een .md- of .txt-bestand, met #onderwerp als bijschrift.
   Nieuwe pagina → het bestand wordt de pagina. Bestaande pagina → het komt eronder.
• Alleen #onderwerp sturen = naar die pagina wisselen
• Meerdere woorden: #3d_printen
• In een map/kopje: #documentatie #f14 (of #documentatie/f14), daarna is #f14 genoeg

Opdrachten:
/pagina – op welke pagina je nu schrijft
/paginas – alle pagina's
/link – adres van de wiki
/ongedaan – je laatste toevoeging weghalen
/id – je Telegram-ID tonen

ℹ️ De bot kijkt elke paar minuten. Een antwoord of 👍 kan dus even duren."""


def is_toegestaan(msg):
    gebruiker = (msg.get("from") or {}).get("id")
    return gebruiker in TOEGESTANE_GEBRUIKERS or msg["chat"]["id"] in TOEGESTANE_CHATS


def id_tekst(msg):
    t = f"Jouw Telegram-ID: {(msg.get('from') or {}).get('id')}"
    if msg["chat"]["type"] != "private":
        t += f"\nID van deze groep: {msg['chat']['id']}"
    return t


def pagina_url(slug):
    if slug == "index" or slug.endswith("/index"):
        slug = slug[:-len("index")].rstrip("/")
    return site_url() + (f"{slug}/" if slug else "")


def huidige_pagina(status, gebruiker):
    p = status["onderwerp"].get(sleutel(gebruiker))
    if not p:
        return standaard_slug(), STANDAARD_PAGINA
    slug = naar_map_index(p["slug"])
    if slug != p["slug"]:
        # De pagina is intussen een map geworden: onthoud voortaan de index.
        p = status["onderwerp"][sleutel(gebruiker)] = {"slug": slug, "titel": pagina_titel(slug)}
    return p["slug"], p["titel"]


def pagina_titel(slug):
    eerste = (lees_tekst(os.path.join(DOCS, f"{slug}.md")) or "").split("\n", 1)[0]
    return eerste[2:].strip() if eerste.startswith("# ") else maak_titel(slug)


def verwerk(status, update):
    """Verwerkt één Telegram-update. Geeft True terug als de wiki-inhoud veranderd is."""
    msg = update.get("message")
    if not msg or "chat" not in msg:
        return False
    privé = msg["chat"]["type"] == "private"
    gebruiker = (msg.get("from") or {}).get("id")
    tekst = msg.get("text")
    commando = tekst.split()[0].split("@")[0].lower() if tekst and tekst.startswith("/") else None

    if commando == "/id":
        antwoord(msg, id_tekst(msg))
        return False

    if not is_toegestaan(msg):
        if privé or commando:
            antwoord(msg, "⛔ Je hebt (nog) geen toegang tot deze wiki.\n\n" + id_tekst(msg) +
                     "\n\nVraag de beheerder om dit ID toe te voegen.")
        return False

    # ---- Opdrachten -------------------------------------------------------
    if commando in ("/start", "/help", "/hulp"):
        antwoord(msg, HELP)
        return False
    if commando == "/link":
        antwoord(msg, f"🌐 {site_url()}")
        return False
    if commando == "/pagina":
        slug, titel = huidige_pagina(status, gebruiker)
        antwoord(msg, f"Je schrijft nu op: {titel}\n{pagina_url(slug)}")
        return False
    if commando == "/paginas":
        namen = alle_paginas()
        if not namen:
            antwoord(msg, "Er zijn nog geen pagina's. Begin met bijvoorbeeld: #modelbouw Eerste notitie")
        else:
            def label(n):
                mappen = [maak_titel(m) for m in n.split("/")[:-1]]
                return " › ".join(mappen + [pagina_titel(n)])
            antwoord(msg, "📚 Pagina's:\n" + "\n".join(f"• {label(n)} – {pagina_url(n)}" for n in namen))
        return False
    if commando == "/ongedaan":
        laatste = status["laatste"].pop(sleutel(gebruiker), None)
        pad = os.path.join(ROOT, laatste["pad"]) if laatste else None
        oud = lees_tekst(pad) if pad else None
        if not laatste or oud is None or laatste["blok"] not in oud:
            antwoord(msg, "Ik kon je laatste toevoeging niet (meer) vinden.")
            return False
        i = oud.rfind(laatste["blok"])
        rest = oud[:i] + oud[i + len(laatste["blok"]):]
        if laatste.get("nieuwe_pagina"):
            if rest.strip():
                # Na het bestand is er nog iets toegevoegd: dat blijft staan.
                titel = laatste.get("titel") or pagina_titel(laatste["pad"][5:-3])
                schrijf_tekst(pad, f"# {titel}\n" + rest)
            else:
                os.remove(pad)
        else:
            schrijf_tekst(pad, rest)
        if laatste.get("afbeelding"):
            try:
                os.remove(os.path.join(ROOT, laatste["afbeelding"]))
            except FileNotFoundError:
                pass
        antwoord(msg, "↩️ Je laatste toevoeging is weggehaald.")
        return True
    if commando:
        antwoord(msg, "Die opdracht ken ik niet. Typ /help voor uitleg.")
        return False

    # ---- Inhoud -----------------------------------------------------------
    ruwe_tekst = msg.get("text") or msg.get("caption") or ""
    tag, inhoud = splits_hashtag(ruwe_tekst)

    foto_id = bestand = None
    document = msg.get("document") or {}
    if msg.get("photo"):
        foto_id = max(msg["photo"], key=lambda p: p.get("file_size", 0) or p.get("width", 0))["file_id"]
    elif (document.get("mime_type") or "").startswith("image/"):
        foto_id = document["file_id"]
    elif document:
        if not is_tekstbestand(document):
            antwoord(msg, "📎 Dit soort bestand kan ik niet opslaan. Stuur een .md- of .txt-bestand, "
                          "een foto of gewone tekst.")
            return False
        if (document.get("file_size") or 0) > MAX_BESTAND:
            antwoord(msg, "📎 Dit bestand is te groot (maximaal 1 MB).")
            return False
        bestand = document

    if not ruwe_tekst and not foto_id and not bestand:
        if privé:
            antwoord(msg, "Ik kan alleen tekst, foto's en .md/.txt-bestanden opslaan.")
        return False

    if tag:
        if "/" in tag:
            slug = naar_map_index(maak_pad(tag))
        else:
            slug = zoek_pagina(maak_slug(tag)) or maak_slug(tag)
        titel = pagina_titel(slug) if os.path.exists(os.path.join(DOCS, f"{slug}.md")) else maak_titel(tag)
        status["onderwerp"][sleutel(gebruiker)] = {"slug": slug, "titel": titel}
    else:
        slug, titel = huidige_pagina(status, gebruiker)

    if tag and not inhoud and not foto_id and not bestand:
        antwoord(msg, f"📄 Je volgende berichten gaan naar: {titel}")
        return False

    wanneer = tijd_van(msg)
    afbeelding_rel = afbeelding_repo = None
    if foto_id:
        data, ext = tg_download(foto_id)
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        in_docs = f"afbeeldingen/{slug}/{wanneer:%Y%m%d-%H%M%S}-{msg['message_id']}{ext}"
        afbeelding_rel = posixpath.relpath(in_docs, posixpath.dirname(slug) or ".")
        afbeelding_repo = f"docs/{in_docs}"
        os.makedirs(os.path.dirname(os.path.join(ROOT, afbeelding_repo)), exist_ok=True)
        with open(os.path.join(ROOT, afbeelding_repo), "wb") as f:
            f.write(data)

    afzender = (msg.get("from") or {}).get("first_name") or "Iemand"
    pad_repo = f"docs/{slug}.md"
    pad = os.path.join(ROOT, pad_repo)
    oud = lees_tekst(pad)

    if bestand:
        data, _ = tg_download(bestand["file_id"])
        if len(data) > MAX_BESTAND:
            antwoord(msg, "📎 Dit bestand is te groot (maximaal 1 MB).")
            return False
        bestandstekst = decodeer(data)
        if not bestandstekst.strip():
            antwoord(msg, "📎 Dit bestand is leeg, er is niets opgeslagen.")
            return False
        if oud is None:
            # Nieuwe pagina: het bestand wordt de hele pagina.
            kop, romp = eerste_kop(bestandstekst)
            if kop:
                titel = kop
                status["onderwerp"][sleutel(gebruiker)] = {"slug": slug, "titel": titel}
            delen = [f"# {titel}\n"]
            if inhoud:
                delen.append(f"\n{inhoud}\n")
            if romp.strip():
                delen.append(f"\n{romp}\n")
            delen.append(f"\n---\n\n*Toegevoegd door {escape_naam(afzender)} · {datum_tekst(wanneer)}*\n")
            blok = "".join(delen)
            schrijf_tekst(pad, blok)
            status["laatste"][sleutel(gebruiker)] = {"pad": pad_repo, "blok": blok, "afbeelding": None,
                                                    "nieuwe_pagina": True, "titel": titel}
            log(f"Nieuwe pagina uit bestand: {afzender} → {pad_repo}")
            bevestig(msg, f"✅ Pagina '{titel}' gemaakt. Staat over een paar minuten online:\n{pagina_url(slug)}")
            return True
        # Bestaande pagina: eronder zetten, koppen één niveau omlaag.
        inhoud = "\n\n".join(d for d in (inhoud, koppen_omlaag(bestandstekst)) if d)

    blok = maak_blok(afzender, datum_tekst(wanneer), inhoud, afbeelding_rel)
    if oud is None:
        oud = f"# {titel}\n"
    schrijf_tekst(pad, oud.rstrip("\n") + "\n" + blok)

    status["laatste"][sleutel(gebruiker)] = {"pad": pad_repo, "blok": blok, "afbeelding": afbeelding_repo}
    log(f"Opgeslagen: {afzender} → {pad_repo}" + (" (met foto)" if foto_id else "")
        + (" (uit bestand)" if bestand else ""))
    bevestig(msg, f"✅ Opgeslagen op '{titel}'. Staat over een paar minuten online:\n{pagina_url(slug)}")
    return True


# --------------------------------------------------------------------------
# Eén ronde
# --------------------------------------------------------------------------

def zet_output(naam, waarde):
    bestand = os.environ.get("GITHUB_OUTPUT")
    if bestand:
        with open(bestand, "a", encoding="utf-8") as f:
            f.write(f"{naam}={waarde}\n")
    log(f"{naam}={waarde}")


def main():
    if not TELEGRAM_TOKEN:
        log("FOUT: het secret TELEGRAM_TOKEN ontbreekt. Zie stap 3 van de README.")
        sys.exit(1)
    if not TOEGESTANE_CHATS and not TOEGESTANE_GEBRUIKERS:
        log("Let op: er is nog niemand toegestaan. Stuur /id naar de bot (zie stap 5 van de README).")

    status = laad_status()
    try:
        updates = tg("getUpdates", offset=status["offset"], timeout=0, allowed_updates=["message"])
    except TelegramFout as e:
        log("FOUT: Telegram weigert. Klopt het TELEGRAM_TOKEN?", e)
        sys.exit(1)

    log(f"{len(updates)} nieuwe bericht(en).")
    inhoud_gewijzigd = False
    for update in updates:
        try:
            inhoud_gewijzigd |= bool(verwerk(status, update))
        except Exception as e:
            log("FOUT bij verwerken:", repr(e))
            msg = update.get("message")
            if msg:
                antwoord(msg, "❌ Dit is niet opgeslagen, er ging iets mis. Probeer het nog eens.")
        status["offset"] = update["update_id"] + 1

    if updates:
        bewaar_status(status)
    zet_output("opslaan", "ja" if updates else "nee")
    zet_output("publiceren", "ja" if inhoud_gewijzigd else "nee")


if __name__ == "__main__":
    main()
