"""Aggiorna data.json con calendario, classifiche e risultati Top 30 della Coppa del Mondo di Sci Alpino FIS."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

SEASON_CODE = "2027"
SEASON_LABEL = "2026/2027"
BASE_URL = "https://www.fis-ski.com"
CALENDAR_URL = (
    f"{BASE_URL}/DB/alpine-skiing/calendar-results.html"
    f"?sectorcode=AL&categorycode=WC&seasoncode={SEASON_CODE}"
)
STANDINGS_URL = (
    f"{BASE_URL}/DB/alpine-skiing/cup-standings.html"
    f"?sectorcode=AL&seasoncode={SEASON_CODE}&cupcode=WC&gendercode={{gender}}"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; CoppaSciPersonalApp/1.0; "
        "+https://github.com/)"
    )
}

ROME_TZ = ZoneInfo("Europe/Rome")
DATA_PATH = Path(__file__).parent / "data.json"
MAX_RACE_RESULTS = 30
MAX_STANDINGS_ROWS = 30
REQUEST_DELAY_SEC = 0.15

DISCIPLINE_MAP = {
    "Downhill": ("DH", "Discesa Libera"),
    "Super G": ("SG", "Super-G"),
    "Giant Slalom": ("GS", "Slalom Gigante"),
    "Slalom": ("SL", "Slalom Speciale"),
    "Alpine Combined": ("AC", "Combinata"),
    "Team Combined": ("TC", "Combinata a Squadre"),
    "Parallel": ("PAR", "Parallelo"),
    "City Event": ("PAR", "City Event"),
    "Team Event": ("TE", "Gara a Squadre"),
}

STANDINGS_DISC_MAP = {
    "ALL": "Generale",
    "DH": "Discesa",
    "SG": "Super-G",
    "GS": "Gigante",
    "SL": "Slalom",
}


def format_athlete_name(raw_name: str) -> str:
    """Converte 'ODERMATT Marco' in 'Marco Odermatt' gestendo anche cognomi composti."""
    parts = raw_name.strip().split()
    if len(parts) < 2:
        return raw_name.strip()
    surname_parts = []
    first_parts = []
    for part in parts:
        # I cognomi FIS sono completamente in MAIUSCOLO
        if not first_parts and part.upper() == part and any(c.isalpha() for c in part):
            surname_parts.append(part.title())
        else:
            first_parts.append(part)
    if surname_parts and first_parts:
        return " ".join(first_parts + surname_parts)
    return raw_name.strip()


def fetch_soup(session: requests.Session, url: str) -> BeautifulSoup:
    resp = session.get(url, timeout=20)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def load_existing_results(path: Path) -> dict[str, list[dict[str, Any]]]:
    """Carica dalla cache locale i risultati gia salvati per evitare chiamate inutili."""
    if not path.exists():
        return {}
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        cache: dict[str, list[dict[str, Any]]] = {}
        for race in old.get("calendar", []):
            rid = str(race.get("id", ""))
            res = race.get("results")
            if rid and isinstance(res, list) and len(res) > 0:
                cache[rid] = res
        return cache
    except Exception:
        return {}


def parse_iso_to_rome(iso_str: str | None) -> tuple[str | None, str | None]:
    if not iso_str:
        return None, None
    try:
        dt = datetime.fromisoformat(iso_str)
        local = dt.astimezone(ROME_TZ)
        return local.strftime("%Y-%m-%d"), local.strftime("%H:%M")
    except ValueError:
        return None, None


def extract_country_from_header(soup: BeautifulSoup) -> str:
    header = soup.select_one(".event-header__name")
    if header:
        match = re.search(r"\(([A-Z]{3})\)", header.get_text(" ", strip=True))
        if match:
            return match.group(1)
    return ""


def parse_calendar_events(session: requests.Session) -> list[dict[str, str]]:
    soup = fetch_soup(session, CALENDAR_URL)
    events: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in soup.select("#calendardata .table-row"):
        link = row.select_one("a[href*='event-details.html']")
        if not link:
            continue
        href = link["href"]
        event_id = row.get("id") or ""
        if event_id in seen:
            continue
        seen.add(event_id)

        place_el = row.select_one(".clip-xs, .g-md-7")
        nation_el = row.select_one(".country__name-short")
        location = place_el.get_text(" ", strip=True) if place_el else ""
        country = nation_el.get_text(" ", strip=True) if nation_el else ""

        if href.startswith("/"):
            href = BASE_URL + href
        events.append(
            {
                "event_id": event_id,
                "url": href,
                "location": location,
                "country": country,
            }
        )
    return events


def parse_discipline(raw_text: str) -> tuple[str, str]:
    clean = raw_text.strip()
    for key, val in DISCIPLINE_MAP.items():
        if key.lower() in clean.lower():
            return val
    return "WC", clean or "Gara"


def parse_race_results(session: requests.Session, results_url: str) -> list[dict[str, Any]]:
    soup = fetch_soup(session, results_url)
    results: list[dict[str, Any]] = []
    for row in soup.select("#events-info-results .table-row"):
        g_rows = row.select(".g-row")
        if not g_rows:
            continue
        inner_row = g_rows[-1]
        cols = [c for c in inner_row.find_all("div", recursive=False)]
        if len(cols) < 9:
            continue

        texts = [c.get_text(" ", strip=True) for c in cols]
        if not texts[0].isdigit():
            continue
        rank = int(texts[0])
        if rank > MAX_RACE_RESULTS:
            continue

        # Nome atleta pulito da .athlete-name (esclude .constructor-name con la marca sci)
        name_col = cols[3]
        athlete_el = name_col.select_one(".athlete-name")
        if athlete_el:
            raw_name = athlete_el.get_text(" ", strip=True)
        else:
            for brand in name_col.select(".constructor-name, .gray, .normal"):
                brand.decompose()
            raw_name = name_col.get_text(" ", strip=True) or texts[3]
        name = format_athlete_name(raw_name)

        country = texts[5] if len(texts) > 5 else ""
        total_time = texts[-4] if len(texts) >= 4 else ""
        diff_time = texts[-3] if len(texts) >= 3 else ""
        cup_points_raw = texts[-1] if texts else ""
        cup_points = int(cup_points_raw) if cup_points_raw.isdigit() else 0

        # Verifica minima che la riga contenga davvero un tempo di gara (evita liste di partenza)
        if not re.search(r"\d[:.]\d{2}", total_time):
            continue

        # Per il 1o classificato la colonna diff ripete il tempo totale
        time_display = total_time if rank == 1 else (diff_time or total_time)

        results.append(
            {
                "pos": rank,
                "name": name,
                "country": country,
                "time": time_display,
                "totalTime": total_time,
                "points": cup_points,
            }
        )

    return results[:MAX_RACE_RESULTS]


def parse_event_races(
    session: requests.Session,
    event: dict[str, str],
    cached_results: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    soup = fetch_soup(session, event["url"])
    races: list[dict[str, Any]] = []

    header_name = soup.select_one(".event-header__name")
    location = event["location"]
    if header_name:
        h_text = header_name.get_text(" ", strip=True)
        # Es. "Soelden (AUT)" -> "Soelden"
        location = re.sub(r"\s*\([A-Z]{3}\)\s*$", "", h_text).strip() or location
    country = event["country"] or extract_country_from_header(soup)

    for row in soup.select("#eventdetailscontent .table-row"):
        row_text = row.get_text(" ", strip=True)

        # Escludi allenamenti di discesa (TRA) e tieni solo gare di Coppa del Mondo (WC)
        if re.search(r"\bTRA\b", row_text):
            continue
        if not re.search(r"\bWC\b", row_text):
            continue

        # Determina genere
        gender_el = row.select_one(".gender__item")
        gender_classes = gender_el.get("class", []) if gender_el else []
        if "gender__item_l" in gender_classes or "gender__item_w" in gender_classes:
            gender = "F"
        elif "gender__item_m" in gender_classes:
            gender = "M"
        else:
            gender = "F" if re.search(r"\b[WL]\b", row_text) else "M"

        # Data e ora in Europe/Rome
        tz_el = row.select_one(".timezone-date")
        date_str, time_str = None, None
        if tz_el:
            date_str, time_str = parse_iso_to_rome(tz_el.get("data-iso-date"))
            if not date_str:
                date_str = tz_el.get("data-date")
            if not time_str:
                time_str = tz_el.get("data-time") or "--:--"
        if not date_str:
            continue

        # Disciplina (usa l'intero testo della riga, controllando prima 'Giant Slalom' di 'Slalom')
        disc_code, disc_label = parse_discipline(row_text)

        # Status: su FIS "Data available" compare gia quando esce la lista di partenza!
        # Consideriamo una gara "completed" solo se non e' futura e ha veri risultati salvati.
        status_titles = [
            (el.get("title") or "").strip().lower()
            for el in row.select(".status__item")
        ]
        cancelled = any(t == "cancelled" for t in status_titles) or "cancelled" in row_text.lower()
        has_data_flag = any("data available" in t for t in status_titles)
        has_official_results_text = "official results" in row_text.lower()
        today_rome = datetime.now(ROME_TZ).strftime("%Y-%m-%d")
        is_future_date = date_str > today_rome

        # Link risultati e raceid
        res_link = row.select_one("a[href*='results.html']")
        res_url = res_link["href"] if res_link else ""
        if res_url.startswith("/"):
            res_url = BASE_URL + res_url
        race_id_match = re.search(r"raceid=(\d+)", res_url)
        race_id = race_id_match.group(1) if race_id_match else f"{event['event_id']}-{date_str}-{gender}-{disc_code}"

        results: list[dict[str, Any]] = []
        should_fetch_results = (
            not cancelled
            and not is_future_date
            and bool(res_url)
            and (has_official_results_text or has_data_flag)
        )
        if should_fetch_results:
            if race_id in cached_results:
                results = cached_results[race_id]
            else:
                try:
                    time.sleep(REQUEST_DELAY_SEC)
                    results = parse_race_results(session, res_url)
                except Exception as exc:
                    print(f"Avviso: errore risultati gara {race_id}: {exc}")

        if cancelled:
            status = "cancelled"
        elif results and not is_future_date:
            status = "completed"
        else:
            status = "upcoming"

        races.append(
            {
                "id": race_id,
                "gender": gender,
                "date": date_str,
                "time": time_str or "--:--",
                "discipline": disc_label,
                "disciplineCode": disc_code,
                "location": location,
                "country": country,
                "status": status,
                "resultsUrl": res_url,
                "results": results,
            }
        )

    return races


def parse_standings_for_gender(session: requests.Session, gender: str) -> dict[str, list[dict[str, Any]]]:
    fis_gender = "W" if gender == "F" else "M"
    url = STANDINGS_URL.format(gender=fis_gender)
    soup = fetch_soup(session, url)

    buckets: dict[str, list[dict[str, Any]]] = {
        label: [] for label in STANDINGS_DISC_MAP.values()
    }

    for row in soup.select(".table-row"):
        name_el = row.select_one(".g-md-4, .g-lg-4")
        nat_el = row.select_one(".country__name-short")
        if not name_el or not nat_el:
            continue
        name = format_athlete_name(name_el.get_text(" ", strip=True))
        country = nat_el.get_text(" ", strip=True)
        if not name or not country:
            continue

        row_text = row.get_text(" ", strip=True)
        # Estrae blocchi tipo: "Overall ALL 1 580 Downhill DH --- Slalom SL 1 200 Giant Slalom GS 1 380 Super G SG 2 80"
        for code, label in STANDINGS_DISC_MAP.items():
            m = re.search(rf"\b{code}\s+(\d+)\s+(\d+)\b", row_text)
            if m:
                buckets[label].append(
                    {
                        "pos": int(m.group(1)),
                        "name": name,
                        "country": country,
                        "points": int(m.group(2)),
                    }
                )

    for label in buckets:
        buckets[label].sort(key=lambda x: (x["pos"], -x["points"]))
        buckets[label] = buckets[label][:MAX_STANDINGS_ROWS]

    return buckets


def main() -> None:
    session = requests.Session()
    session.headers.update(HEADERS)

    cached_results = load_existing_results(DATA_PATH)
    print(f"Cache risultati esistenti: {len(cached_results)} gare")

    print("Scarico calendario Coppa del Mondo...")
    events = parse_calendar_events(session)
    print(f"Tappe trovate: {len(events)}")

    all_races: list[dict[str, Any]] = []
    for i, ev in enumerate(events, start=1):
        try:
            time.sleep(REQUEST_DELAY_SEC)
            races = parse_event_races(session, ev, cached_results)
            all_races.extend(races)
            print(f"  [{i}/{len(events)}] {ev['location']}: {len(races)} gare WC")
        except Exception as exc:
            print(f"  [{i}/{len(events)}] ERRORE {ev['location']}: {exc}")

    # Rimuovi eventuali duplicati per id e ordina cronologicamente
    unique_races: dict[str, dict[str, Any]] = {}
    for race in all_races:
        unique_races[race["id"]] = race
    calendar = sorted(
        unique_races.values(),
        key=lambda r: (r["date"], r["time"], r["gender"]),
    )

    print("Scarico classifiche ufficiali...")
    standings = {
        "M": parse_standings_for_gender(session, "M"),
        "F": parse_standings_for_gender(session, "F"),
    }

    now_rome = datetime.now(timezone.utc).astimezone(ROME_TZ)
    payload = {
        "meta": {
            "season": SEASON_LABEL,
            "lastUpdated": now_rome.isoformat(timespec="minutes"),
            "source": "fis-ski.com",
        },
        "calendar": calendar,
        "standings": standings,
    }

    DATA_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    completed = sum(1 for r in calendar if r["status"] == "completed")
    with_results = sum(1 for r in calendar if r["results"])
    print(
        f"Salvato {DATA_PATH.name}: {len(calendar)} gare "
        f"({completed} concluse, {with_results} con risultati Top {MAX_RACE_RESULTS})."
    )


if __name__ == "__main__":
    main()
