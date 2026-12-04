import csv
import re
import time
from datetime import datetime
from urllib.parse import quote
import requests
import os


def load_api_key(env_path="api.env"):
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ[key.strip()] = value.strip().strip('"').strip("'")
    api_key = os.getenv("API", "").strip()
    if not api_key or "TWOJ-KLUCZ" in api_key:
        raise RuntimeError(f"Brak prawidłowego klucza API w pliku {env_path}!")
    return api_key



# ================= KONFIGURACJA ================

# Lista przeciwników w formacie "Nick#TAG"
PLAYERS = [
    "ΩkrulspikeΩ#ΩPLΩ",
    "CziczaczouMen#EUNE",
    "xSampi#047",
    "Armano#KRK",
]

API_KEY = "RGAPI-7fcc6dce-a5b8-4c3b-95c6-660925b069a6"
print("Wysyłam klucz:", repr(API_KEY), "| długość:", len(API_KEY.strip()))


# Region routingu: "europe" dla EUNE i EUW, "americas" dla NA, "asia" dla KR/JP
ROUTING = "europe"

# Początek sezonu (Rok, Miesiąc, Dzień) - pobierze gry od tej daty
SEASON_START = int(datetime(2026, 1, 8).timestamp())

# Maksymalna liczba gier do pobrania na jednego gracza
MAX_GAMES_PER_PLAYER = 300
# ================================================

HEADERS = {"X-Riot-Token": API_KEY.strip()}

QUEUE_NAMES = {
    400: "Normal Draft",
    420: "Ranked Solo/Duo",
    430: "Normal Blind",
    440: "Ranked Flex",
    450: "ARAM",
    700: "Clash",
    720: "ARAM Clash",
    0: "Custom",
}

PLATFORM_TO_LOG = {
    "EUN1": "eune",
    "EUW1": "euw",
    "NA1": "na",
    "KR": "kr",
    "JP1": "jp",
    "BR1": "br",
    "LA1": "lan",
    "LA2": "las",
    "OC1": "oce",
    "TR1": "tr",
    "RU": "ru",
}


def make_safe_filename(riot_id, extension="csv"):
    """Zamienia 'Nick#TAG' na bezpieczną nazwę pliku 'Nick_TAG.csv'."""
    filename = riot_id.replace("#", "_")
    filename = re.sub(r'[<>:"/\\|?*]', "", filename).strip()
    return f"{filename}.{extension}"


def riot_get(url, params=None):
    """Wysyła zapytanie z automatyczną obsługą limitów Riot API (100 req / 2 min)."""
    while True:
        response = requests.get(url, headers=HEADERS, params=params, timeout=15)
        if response.status_code == 200:
            time.sleep(1.25)
            return response.json()
        elif response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 10)) + 1
            print(f"[Limit API] Czekam {retry_after} sek. na odnowienie limitu...")
            time.sleep(retry_after)
        elif response.status_code in (401, 403):
            raise RuntimeError(
                f"Błąd {response.status_code}: {response.text} -> Wygeneruj nowy klucz na developer.riotgames.com i zapisz plik!"
            )
        elif response.status_code == 404:
            print(f"[Błąd 404] Nie znaleziono: {url}")
            return None
        else:
            print(f"[Błąd {response.status_code}] Ponawiam za 5 sek...")
            time.sleep(5)


def get_puuid(riot_id):
    if "#" not in riot_id:
        print(f"[Błąd formatu] '{riot_id}' nie zawiera #TAG. Pomijam.")
        return None
    game_name, tag_line = riot_id.split("#", 1)
    url = f"https://{ROUTING}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/{quote(game_name)}/{quote(tag_line)}"
    data = riot_get(url)
    return data["puuid"] if data else None


def get_match_ids(puuid, max_games):
    match_ids = []
    start = 0
    while len(match_ids) < max_games:
        count = min(100, max_games - len(match_ids))
        url = f"https://{ROUTING}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids"
        params = {
            "startTime": SEASON_START,
            "start": start,
            "count": count,
        }
        batch = riot_get(url, params=params)
        if not batch:
            break
        match_ids.extend(batch)
        if len(batch) < count:
            break
        start += len(batch)
    return match_ids


def build_match_links(match_id):
    if "_" not in match_id:
        return "", ""
    platform, numeric_id = match_id.split("_", 1)
    region_slug = PLATFORM_TO_LOG.get(platform, platform.lower())
    log_url = f"https://www.leagueofgraphs.com/match/{region_slug}/{numeric_id}"
    deeplol_url = f"https://www.deeplol.gg/match/{match_id}"
    return log_url, deeplol_url


def main():
    for player in PLAYERS:
        print(f"\n--- Pobieram dane dla: {player} ---")
        puuid = get_puuid(player)
        if not puuid:
            print(f"Pomijam {player} (nie znaleziono konta).")
            continue

        match_ids = get_match_ids(puuid, MAX_GAMES_PER_PLAYER)
        print(f"Znaleziono {len(match_ids)} gier w sezonie. Pobieram szczegóły...")

        output_file = make_safe_filename(player, "csv")

        with open(output_file, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Gracz",
                "Data",
                "Tryb / Kolejka",
                "Strona mapy",
                "Linia / Rola",
                "Postać",
                "Wynik",
                "KDA",
                "Czas gry (min)",
                "Link LeagueOfGraphs",
                "Link Deeplol",
                "Match ID",
            ])

            for idx, match_id in enumerate(match_ids, start=1):
                url = f"https://{ROUTING}.api.riotgames.com/lol/match/v5/matches/{match_id}"
                match_data = riot_get(url)
                if not match_data:
                    continue

                info = match_data.get("info", {})
                participants = info.get("participants", [])
                me = next((p for p in participants if p.get("puuid") == puuid), None)
                if not me:
                    continue

                team_id = me.get("teamId")
                side = "Blue (Niebieska)" if team_id == 100 else ("Red (Czerwona)" if team_id == 200 else str(team_id))

                role = me.get("teamPosition") or me.get("individualPosition") or me.get("lane") or "BRAK"
                if role == "UTILITY":
                    role = "SUPPORT"

                queue_id = info.get("queueId", -1)
                queue_name = QUEUE_NAMES.get(queue_id, f"Inny ({queue_id})")

                game_ts = info.get("gameCreation", 0) / 1000
                date_str = datetime.fromtimestamp(game_ts).strftime("%Y-%m-%d %H:%M")
                duration_min = round(info.get("gameDuration", 0) / 60, 1)
                champ = me.get("championName", "")
                result = "WIN" if me.get("win") else "LOSS"
                kda = f"{me.get('kills', 0)}/{me.get('deaths', 0)}/{me.get('assists', 0)}"
                log_url, deeplol_url = build_match_links(match_id)

                writer.writerow([
                    player,
                    date_str,
                    queue_name,
                    side,
                    role,
                    champ,
                    result,
                    kda,
                    duration_min,
                    log_url,
                    deeplol_url,
                    match_id,
                ])
                f.flush()

                if idx % 10 == 0 or idx == len(match_ids):
                    print(f"[{player}] Przetworzono {idx}/{len(match_ids)} gier -> {output_file}")

    print("\nGotowe! Każdy gracz został zapisany w osobnym pliku.")


if __name__ == "__main__":
    main()