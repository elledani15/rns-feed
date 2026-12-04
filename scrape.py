"""
RNS feed: legge con un browser vero (Playwright) le pagine elenco dei comunicati
regolamentati europei e salva il testo in feed/latest.txt (e feed/AAAA-MM-GG.txt).
Il workflow fa il commit nel repository; il task "Rights issue Europa" di Claude
legge il file da raw.githubusercontent.com.
"""

import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

LONDON = ZoneInfo("Europe/London")

# Pagine elenco da leggere. "pages": quante pagine successive leggere (solo investegate).
SOURCES = [
    {"name": "Investegate (RNS e altri, UK)",
     "url": "https://www.investegate.co.uk/today-announcements/?page={p}", "pages": 6},
    {"name": "London Stock Exchange News Explorer",
     "url": "https://www.londonstockexchange.com/news?tab=news-explorer", "pages": 1},
    {"name": "Euronext company news",
     "url": "https://live.euronext.com/en/products/equities/company-news", "pages": 1},
    {"name": "Cision (nordici ed Europa)",
     "url": "https://news.cision.com/", "pages": 1},
    {"name": "EQS News",
     "url": "https://www.eqs-news.com/", "pages": 1},
    {"name": "MFN (nordici)",
     "url": "https://mfn.se/all/s", "pages": 1},
]

# Parole che fanno finire una riga nella sezione "righe segnalate" in cima alla mail.
KEYWORDS = re.compile(
    r"rights issue|rights offering|equity raise|capital raise|fundrais|placing|open offer|"
    r"recapitali|issue of equity|subscription|prospectus|general meeting|trading (update|statement)|"
    r"capital increase|kapitalerh|bezugsrecht|augmentation de capital|droit pr[ée]f[ée]rentiel|"
    r"aumento di capitale|ampliaci[óo]n de capital|claimemissie|f[öo]retr[äa]desemission|"
    r"fortrinnsrett|fortegningsret|merkint[äa]oikeus|emisja",
    re.IGNORECASE,
)

COOKIE_BUTTONS = [
    "Reject all", "Reject All", "Decline", "Only necessary", "Necessary only",
    "Necessary cookies only", "Use necessary cookies only", "Deny",
    "Refuse all", "Tout refuser", "Alle ablehnen", "Rifiuta tutto",
    "Accept all", "Accept All", "I accept", "OK",
]


def dismiss_cookies(page):
    """Chiude il banner dei cookie, preferendo il rifiuto dei non essenziali."""
    for label in COOKIE_BUTTONS:
        try:
            btn = page.get_by_role("button", name=label, exact=True)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=2000)
                page.wait_for_timeout(800)
                return
        except Exception:
            continue


def clean(text):
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    out, prev = [], None
    for l in lines:
        if l and l != prev:
            out.append(l)
        prev = l
    return "\n".join(out)


def read_page(page, url):
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    dismiss_cookies(page)
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(4000)  # tempo per le liste caricate in JavaScript
    return clean(page.inner_text("body"))


def main():
    now = datetime.now(LONDON)
    force = "--force" in sys.argv
    # Il workflow parte più volte (ora solare e legale, ritardi di GitHub): gira tra le 07:00 e le 08:59 di Londra.
    if not force and now.hour not in (7, 8):
        print(f"Ora di Londra {now:%H:%M}: fuori dalla finestra 07-08, esco.")
        return

    sections, flagged, status = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(
            locale="en-GB",
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
            viewport={"width": 1400, "height": 2200},
        )
        for src in SOURCES:
            texts = []
            for p in range(1, src["pages"] + 1):
                url = src["url"].format(p=p)
                text = None
                for attempt in range(2):  # un secondo tentativo se la pagina non si apre
                    page = ctx.new_page()  # pagina nuova per ogni sito: un errore non blocca gli altri
                    try:
                        text = read_page(page, url)
                        break
                    except Exception as e:
                        text = f"ERRORE: {e}"
                    finally:
                        page.close()
                texts.append(f"--- {url} ---\n" + text)
            body = "\n\n".join(texts)
            ok = "ERRORE" not in body and len(body) > 1500
            status.append(f"{src['name']}: {'OK' if ok else 'PROBLEMA'} ({len(body)} caratteri)")
            lines = body.splitlines()
            for i, line in enumerate(lines):
                if KEYWORDS.search(line) and len(line) < 300:
                    # aggiunge le due righe precedenti (di solito ora e società)
                    ctx_lines = " | ".join(lines[max(0, i - 2):i + 1])
                    flagged.append(f"[{src['name']}] {ctx_lines}")
            sections.append(f"===== {src['name']} =====\n{body}")
        browser.close()

    full_text = "\n\n".join(sections)
    stamp = now.strftime("%Y-%m-%d")
    header = (
        f"RNS feed del {now:%d/%m/%Y}, letto alle {now:%H:%M} (Londra).\n\n"
        "STATO FONTI\n" + "\n".join(status) + "\n\n"
        "RIGHE SEGNALATE (parole chiave)\n" + ("\n".join(dict.fromkeys(flagged)) or "nessuna") + "\n\n"
    )

    os.makedirs("feed", exist_ok=True)
    for name in (f"feed/{stamp}.txt", "feed/latest.txt"):
        with open(name, "w", encoding="utf-8") as f:
            f.write(header + "TESTO COMPLETO DEGLI ELENCHI\n\n" + full_text)
    with open("feed/latest_flagged.txt", "w", encoding="utf-8") as f:
        f.write(header)
    print(header[:5000])


if __name__ == "__main__":
    main()
