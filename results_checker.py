#!/usr/bin/env python3
"""
Controllo esiti tramite The Odds API /scores.
Interroga solo le sport_key con puntate pending nel CSV.
Pensato per il check del lunedì 06:00 UTC (repo Domenica): daysFrom=3.
"""

import os, csv, logging, requests
from datetime import datetime, timezone

API_KEY = os.environ["API_KEY"]
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

CSV_FILE = "bets_log.csv"
DAYS_FROM = 3   # copre venerdì/sabato/domenica con check il lunedì

def send_telegram(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown"
        }, timeout=10)
        if r.status_code != 200:
            logging.error(f"Telegram HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:
        logging.error(f"Telegram exception: {e}")

def read_csv():
    if not os.path.isfile(CSV_FILE):
        return []
    with open(CSV_FILE, "r", newline="", encoding="utf-8") as f:
        return list(csv.reader(f))

def extract_sport_key(campionato_field):
    """'Serie B - Italy - soccer_italy_serie_b' -> 'soccer_italy_serie_b'"""
    if not campionato_field:
        return None
    parts = campionato_field.rsplit(" - ", 1)
    return parts[-1].strip() if len(parts) == 2 else None

def call_scores(sport_key):
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/scores/"
    params = {"apiKey": API_KEY, "daysFrom": DAYS_FROM}
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code != 200:
            logging.warning(f"{sport_key}: HTTP {r.status_code} - {r.text[:200]}")
            return {}
        data = r.json()
        results = {}
        for g in data:
            if not g.get("completed"):
                continue
            scores = g.get("scores") or []
            if len(scores) < 2:
                continue
            home = g["home_team"]
            away = g["away_team"]
            hs = next((int(s["score"]) for s in scores if s["name"] == home), None)
            aws = next((int(s["score"]) for s in scores if s["name"] == away), None)
            if hs is None or aws is None:
                continue
            if hs > aws:
                winner = home
            elif aws > hs:
                winner = away
            else:
                winner = "DRAW"
            results[g["id"]] = {"winner": winner, "score": f"{hs}-{aws}"}
        return results
    except Exception as e:
        logging.error(f"{sport_key}: {e}")
        return {}

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.info("Avvio controllo esiti (The Odds API /scores)...")

    rows = read_csv()
    if not rows:
        logging.info("bets_log.csv assente o vuoto: 0 chiamate API, esco.")
        return

    header = rows[0]
    try:
        idx_id    = header.index("fixture_id")
        idx_camp  = header.index("Campionato")
        idx_score = header.index("Risultato reale")
        idx_esito = header.index("Esito")
        idx_pred  = header.index("Pronostico")
        idx_home  = header.index("Squadra casa")
        idx_away  = header.index("Squadra ospite")
    except ValueError as e:
        logging.error(f"Colonna mancante nel CSV: {e}")
        return

    pending_rows = []
    pending_keys = set()
    for i in range(1, len(rows)):
        row = rows[i]
        if row[idx_esito] == "":
            sk = extract_sport_key(row[idx_camp])
            if sk:
                pending_keys.add(sk)
                pending_rows.append(row)

    if not pending_rows:
        logging.info("Nessuna puntata pending: 0 chiamate API, esco.")
        return

    logging.info(f"Sport keys da interrogare ({len(pending_keys)}): {sorted(pending_keys)}")

    results_by_id = {}
    for sk in sorted(pending_keys):
        res = call_scores(sk)
        logging.info(f"{sk}: {len(res)} esiti completati")
        results_by_id.update(res)

    won = lost = updated = 0
    details = []
    for row in pending_rows:
        fid = row[idx_id]
        if fid not in results_by_id:
            continue
        info = results_by_id[fid]
        row[idx_score] = info["score"]
        pred = row[idx_pred].strip().lower()
        actual = info["winner"].strip().lower()

        if actual == "draw":
            row[idx_esito] = "lost"
            lost += 1
            details.append(f"❌ {row[idx_home]} vs {row[idx_away]} → {info['score']} (pron. {row[idx_pred]})")
        elif pred == actual:
            row[idx_esito] = "won"
            won += 1
            details.append(f"✅ {row[idx_home]} vs {row[idx_away]} → {info['score']} (pron. {row[idx_pred]})")
        else:
            row[idx_esito] = "lost"
            lost += 1
            details.append(f"❌ {row[idx_home]} vs {row[idx_away]} → {info['score']} (pron. {row[idx_pred]})")
        updated += 1

    if updated > 0:
        with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)

        total = won + lost
        acc = (won / total * 100) if total > 0 else 0
        msg = [f"📊 *Esiti aggiornati — {datetime.now(timezone.utc).strftime('%d/%m')}*", ""]
        msg.extend(details)
        msg.append("")
        msg.append(f"✅ Vinte: {won}  ❌ Perse: {lost}")
        msg.append(f"📈 Accuratezza: {acc:.1f}%")
        send_telegram("\n".join(msg))
        logging.info(f"Aggiornati {updated} esiti, messaggio Telegram inviato.")
    else:
        logging.info("Nessun nuovo esito trovato (partite non finite o non presenti in /scores).")

if __name__ == "__main__":
    main()
