#!/usr/bin/env python3
from __future__ import annotations

"""
╔══════════════════════════════════════════════════╗
║         COFLAS PRO  v3.0  —  Terminal            ║
║  Over/Under 8.5 · Ganador Set 1 · Todos los      ║
║  torneos de tenis ATP · WTA · Challenger · ITF   ║
╚══════════════════════════════════════════════════╝

Uso:
  python coflas.py              → análisis completo
  python coflas.py --loop 30   → repetir cada 30 min
  python coflas.py --top        → solo TOP PICKS
  python coflas.py --buscar navone
  python coflas.py --sofa       → cobertura amplia SofaScore
  python coflas.py --ayuda      → este mensaje
"""

import os, sys, time, argparse, threading, json, csv, logging, math, unicodedata
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib3.util import Retry
from requests.adapters import HTTPAdapter

try:
    import requests
except ImportError:
    print("Ejecuta: pip install requests python-dotenv")
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ══════════════════════════════════════════════════
#  CONFIGURACIÓN
# ══════════════════════════════════════════════════

API_KEY          = os.getenv("ODDS_API_KEY", "")
API_BASE_DEFAULT = "https://api.the-odds-api.com/v4"
PUBLIC_SOFA_BASE_DEFAULT = os.getenv("PUBLIC_SOFA_BASE", "https://api.sofascore.com/api/v1")
SOFA_BASE_DEFAULT = os.getenv("SOFA_BASE", "https://sofascore6.p.rapidapi.com")
SOFA_KEY = os.getenv("SOFA_KEY", "")
SOFA_HOST = os.getenv("SOFA_HOST", "sofascore6.p.rapidapi.com")
MAX_WORKERS      = int(os.getenv("COFLAS_MAX_WORKERS", 6))  # peticiones paralelas
REQUEST_TIMEOUT  = int(os.getenv("COFLAS_TIMEOUT", 12))      # segundos por petición
DEFAULT_REGIONS  = os.getenv("COFLAS_REGIONS", "us,eu,uk,au")
DEFAULT_TZ       = os.getenv("COFLAS_TZ", "America/Bogota")
DEFAULT_SOFA_DAYS = int(os.getenv("COFLAS_SOFA_DAYS", 2))    # días hacia adelante para Sofascore
DEFAULT_SOFA_CACHE_TTL_HOURS = int(os.getenv("COFLAS_SOFA_CACHE_TTL_HOURS", 12))
DEFAULT_SOFA_CACHE_FILE = os.getenv(
    "COFLAS_SOFA_CACHE_FILE",
    os.path.join(os.path.dirname(__file__), ".coflas_sofa_cache.json"),
)

LOG = logging.getLogger("coflas")
CURRENT_TZ: timezone | ZoneInfo = timezone(timedelta(hours=-5))  # se ajusta en runtime

TENNIS_KEYWORDS  = ["tennis", "atp", "wta", "challenger", "itf"]

# Probabilidad base Over 8.5 por superficie
BASE_OVER = {"hard": 0.60, "clay": 0.58, "grass": 0.52, "indoor": 0.61}

# Factor de ajuste por superficie
SURF_FACTOR = {"hard": 1.00, "clay": 0.96, "grass": 0.86, "indoor": 1.02}

# Keywords para inferir superficie desde el nombre del torneo
SURF_MAP = {
    "clay":   ["clay","roland garros","french open","madrid","rome","monte carlo",
               "monte-carlo","barcelona","hamburg","buenos aires","rio","bogota",
               "marrakech","munich","estoril","geneva","lyon","umag","kitzbuhel",
               "bucharest","gstaad","bastad","nordea","internazionali"],
    "grass":  ["grass","wimbledon","queens","halle","hertogenbosch","nottingham",
               "newport","stuttgart","eastbourne","birmingham","mallorca","libema"],
    "indoor": ["indoor","paris","rotterdam","vienna","basel","marseille","sofia",
               "metz","antwerp","stockholm","st. petersburg","open 13","moselle",
               "erste bank","swiss indoors","bnp paribas masters"],
}

# ══════════════════════════════════════════════════
#  COLORES ANSI (con opción de desactivar)
# ══════════════════════════════════════════════════

class C:
    RST  = "\033[0m"
    BOLD = "\033[1m"
    DIM  = "\033[2m"

    BLK  = "\033[30m"
    RED  = "\033[31m"
    GRN  = "\033[32m"
    YLW  = "\033[33m"
    BLU  = "\033[34m"
    MAG  = "\033[35m"
    CYN  = "\033[36m"
    WHT  = "\033[37m"

    BRED = "\033[91m"
    BGRN = "\033[92m"
    BYLW = "\033[93m"
    BBLU = "\033[94m"
    BMAG = "\033[95m"
    BCYN = "\033[96m"
    BWHT = "\033[97m"

    # Fondo
    BG_BLK  = "\033[40m"
    BG_RED  = "\033[41m"
    BG_GRN  = "\033[42m"
    BG_YLW  = "\033[43m"


COLOR_ENABLED = True

def _maybe(color_fn):
    def wrapper(s):
        if not COLOR_ENABLED:
            return str(s)
        return color_fn(s)
    return wrapper

def bold(s):  return C.BOLD + str(s) + C.RST if COLOR_ENABLED else str(s)
def dim(s):   return C.DIM + str(s) + C.RST if COLOR_ENABLED else str(s)
def red(s):   return _maybe(lambda x: f"{C.BRED}{x}{C.RST}")(s)
def grn(s):   return _maybe(lambda x: f"{C.BGRN}{x}{C.RST}")(s)
def ylw(s):   return _maybe(lambda x: f"{C.BYLW}{x}{C.RST}")(s)
def cyn(s):   return _maybe(lambda x: f"{C.BCYN}{x}{C.RST}")(s)
def mag(s):   return _maybe(lambda x: f"{C.BMAG}{x}{C.RST}")(s)
def wht(s):   return _maybe(lambda x: f"{C.BWHT}{x}{C.RST}")(s)
def blu(s):   return _maybe(lambda x: f"{C.BBLU}{x}{C.RST}")(s)

NIVEL_COLOR = {
    "TOP":     lambda s: f"{C.BOLD}{C.BRED}{s}{C.RST}" if COLOR_ENABLED else str(s),
    "BUENA":   lambda s: f"{C.BGRN}{s}{C.RST}" if COLOR_ENABLED else str(s),
    "POSIBLE": lambda s: f"{C.BYLW}{s}{C.RST}" if COLOR_ENABLED else str(s),
    "NEUTRO":  lambda s: f"{C.DIM}{s}{C.RST}" if COLOR_ENABLED else str(s),
    "RIESGO":  lambda s: f"{C.DIM}{C.RED}{s}{C.RST}" if COLOR_ENABLED else str(s),
}

SURF_COLOR = {
    "hard":   blu,
    "clay":   ylw,
    "grass":  grn,
    "indoor": mag,
}

# ══════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════

def col_time(iso: str) -> tuple[str, str]:
    """Convierte ISO UTC → fecha y hora Colombia."""
    try:
        dt  = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(CURRENT_TZ)
        dias = ["Lun","Mar","Mié","Jue","Vie","Sáb","Dom"]
        mes  = ["Ene","Feb","Mar","Abr","May","Jun",
                "Jul","Ago","Sep","Oct","Nov","Dic"]
        h    = dt.hour % 12 or 12
        ampm = "PM" if dt.hour >= 12 else "AM"
        return (
            f"{dias[dt.weekday()]} {dt.day} {mes[dt.month-1]}",
            f"{h:02d}:{dt.minute:02d} {ampm}"
        )
    except Exception:
        return "—", "—"

def set_timezone(tz_name: str):
    global CURRENT_TZ
    try:
        CURRENT_TZ = ZoneInfo(tz_name)
    except Exception:
        if tz_name == "America/Bogota":
            LOG.warning("tzdata ausente para %s, usando fallback UTC-5 fijo", tz_name)
            CURRENT_TZ = timezone(timedelta(hours=-5))
            return
        LOG.warning("Zona horaria %s inválida o tzdata ausente, usando UTC", tz_name)
        CURRENT_TZ = timezone.utc

def infer_surface(key: str, title: str) -> str:
    text = f"{key} {title}".lower()
    for surf, kws in SURF_MAP.items():
        if any(k in text for k in kws):
            return surf
    return "hard"

def safe_surface_from_country(country: str | None) -> str:
    if not country:
        return "hard"
    c = country.lower()
    if c in ("gb", "uk", "great britain"):
        return "grass"
    if c in ("es","ar","cl","co","uy","fr","it","pt","mx"):
        return "clay"
    return "hard"

def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))

def logistic(edge: float) -> float:
    return 1 / (1 + math.exp(-edge))

def today_local() -> datetime:
    return datetime.now(CURRENT_TZ)

def iter_dates(days_ahead: int) -> list[str]:
    base = today_local().date()
    return [
        (base + timedelta(days=offset)).isoformat()
        for offset in range(max(0, days_ahead) + 1)
    ]

def infer_surface_from_event(ev: dict) -> str:
    ground = (ev.get("groundType")
              or ev.get("tournament", {}).get("uniqueTournament", {}).get("groundType")
              or ev.get("tournament", {}).get("groundType")
              or "")
    ground_l = ground.lower()
    if "grass" in ground_l:
        return "grass"
    if "clay" in ground_l:
        return "clay"
    if "indoor" in ground_l:
        return "indoor"
    if "hard" in ground_l:
        return "hard"

    tournament = ev.get("tournament", {})
    unique_t = tournament.get("uniqueTournament", {})
    country = unique_t.get("country", {}).get("alpha2") or tournament.get("country", {}).get("alpha2")
    return safe_surface_from_country(country)

def event_status_type(ev: dict) -> str:
    return ev.get("status", {}).get("type", "")

def is_doubles_event(ev: dict) -> bool:
    category = ev.get("eventFilters", {}).get("category", [])
    text = " ".join([
        ev.get("slug", ""),
        ev.get("tournament", {}).get("name", ""),
        ev.get("tournament", {}).get("uniqueTournament", {}).get("name", ""),
    ]).lower()
    return "doubles" in category or "doubles" in text

def is_relevant_sofa_event(
    ev: dict,
    include_finished: bool = False,
    include_doubles: bool = False,
) -> bool:
    if ev.get("homeTeam", {}).get("sport", {}).get("slug") not in ("", "tennis"):
        return False
    status = event_status_type(ev)
    allowed_statuses = {"inprogress", "notstarted"}
    if include_finished:
        allowed_statuses.add("finished")
    if status not in allowed_statuses:
        return False
    if not include_doubles and is_doubles_event(ev):
        return False
    return True

def point_score_to_edge(value: str | int | None) -> float:
    mapping = {"0": 0.0, "15": 0.08, "30": 0.16, "40": 0.28, "A": 0.38}
    return mapping.get(str(value), 0.0)

def point_label_to_level(value: str | int | None) -> int:
    mapping = {"0": 0, "15": 1, "30": 2, "40": 3, "A": 4}
    return mapping.get(str(value), 0)

def infer_gender_from_event(ev: dict) -> str:
    gender = ev.get("homeTeam", {}).get("gender") or ""
    if gender in ("M", "F"):
        return gender
    filters = ev.get("eventFilters", {}).get("gender", [])
    if filters:
        g = str(filters[0]).upper()[:1]
        if g in ("M", "F"):
            return g
    return "M"

def game_win_prob_from_point_prob(point_prob: float) -> float:
    p = clamp(point_prob, 0.01, 0.99)
    q = 1 - p
    pre_deuce = (p ** 4) * (1 + 4 * q + 10 * (q ** 2))
    to_deuce = 20 * (p ** 3) * (q ** 3)
    deuce_win = (p ** 2) / (1 - 2 * p * q)
    return pre_deuce + to_deuce * deuce_win

def infer_point_prob_from_hold(hold_prob: float) -> float:
    target = clamp(hold_prob, 0.01, 0.99)
    low, high = 0.01, 0.99
    for _ in range(30):
        mid = (low + high) / 2
        current = game_win_prob_from_point_prob(mid)
        if current < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2

def game_win_probability_at_points(server_hold: float, server_points: int, return_points: int) -> float:
    point_prob = infer_point_prob_from_hold(server_hold)
    point_loss = 1 - point_prob
    deuce_win = (point_prob ** 2) / (1 - 2 * point_prob * point_loss)

    @lru_cache(maxsize=None)
    def solve(sp: int, rp: int) -> float:
        if sp >= 4 and sp - rp >= 2:
            return 1.0
        if rp >= 4 and rp - sp >= 2:
            return 0.0
        if sp >= 3 and rp >= 3:
            if sp == rp:
                return deuce_win
            if sp == rp + 1:
                return point_prob + point_loss * deuce_win
            if rp == sp + 1:
                return point_prob * deuce_win
        return point_prob * solve(sp + 1, rp) + (1 - point_prob) * solve(sp, rp + 1)

    return solve(server_points, return_points)

def first_set_current_server(ev: dict) -> int | None:
    first_server = ev.get("firstToServe")
    hs = ev.get("homeScore", {})
    aw = ev.get("awayScore", {})
    games_a = hs.get("period1")
    games_b = aw.get("period1")
    if first_server not in (1, 2):
        return None
    if not isinstance(games_a, int) or not isinstance(games_b, int):
        return None
    completed_games = games_a + games_b
    return first_server if completed_games % 2 == 0 else (2 if first_server == 1 else 1)

def is_first_set_finished(games_a: int, games_b: int) -> bool:
    if max(games_a, games_b) >= 6 and abs(games_a - games_b) >= 2:
        return True
    if max(games_a, games_b) == 7:
        return True
    return False

def base_hold_probability(surface: str, gender: str) -> float:
    men = {"hard": 0.78, "clay": 0.75, "grass": 0.81, "indoor": 0.80}
    women = {"hard": 0.66, "clay": 0.63, "grass": 0.69, "indoor": 0.68}
    table = women if gender == "F" else men
    return table.get(surface, 0.72 if gender == "F" else 0.77)

def hold_probabilities_from_context(pa: float, pb: float, surface: str, gender: str, sum_a: dict, sum_b: dict) -> tuple[float, float]:
    base = base_hold_probability(surface, gender)
    over_tendency = (
        sum_a.get("first_set_over_rate", 0.5) + sum_b.get("first_set_over_rate", 0.5)
    ) / 2 - 0.5
    h_a = base + (pa - 0.5) * 0.20 + over_tendency * 0.10
    h_b = base + (pb - 0.5) * 0.20 + over_tendency * 0.10
    return clamp(h_a, 0.48, 0.92), clamp(h_b, 0.48, 0.92)

def exact_first_set_over_probability_live(
    games_a: int,
    games_b: int,
    current_server: int | None,
    current_game_prob_a: float | None,
    hold_a: float,
    hold_b: float,
) -> float:
    if is_first_set_finished(games_a, games_b):
        return 1.0 if games_a + games_b > 8 else 0.0
    if games_a + games_b >= 8:
        return 1.0
    if games_a + games_b == 7 and abs(games_a - games_b) <= 1:
        return 1.0

    @lru_cache(maxsize=None)
    def solve(a: int, b: int, server: int) -> float:
        if is_first_set_finished(a, b):
            return 1.0 if a + b > 8 else 0.0
        if a + b >= 8:
            return 1.0
        p_game_a = hold_a if server == 1 else (1 - hold_b)
        next_server = 2 if server == 1 else 1
        return p_game_a * solve(a + 1, b, next_server) + (1 - p_game_a) * solve(a, b + 1, next_server)

    if current_server not in (1, 2):
        p_home_serve = hold_a * solve(games_a + 1, games_b, 2) + (1 - hold_a) * solve(games_a, games_b + 1, 2)
        p_away_serve = (1 - hold_b) * solve(games_a + 1, games_b, 1) + hold_b * solve(games_a, games_b + 1, 1)
        return (p_home_serve + p_away_serve) / 2

    p_game_a = current_game_prob_a
    if p_game_a is None:
        p_game_a = hold_a if current_server == 1 else (1 - hold_b)
    next_server = 2 if current_server == 1 else 1
    return p_game_a * solve(games_a + 1, games_b, next_server) + (1 - p_game_a) * solve(games_a, games_b + 1, next_server)

def team_side(ev: dict, team_id: int) -> int:
    if ev.get("homeTeam", {}).get("id") == team_id:
        return 1
    if ev.get("awayTeam", {}).get("id") == team_id:
        return 2
    return 0

def winner_for_team(ev: dict, team_id: int) -> bool | None:
    side = team_side(ev, team_id)
    winner_code = ev.get("winnerCode")
    if not side or winner_code is None:
        return None
    return winner_code == side

def completed_first_set_total(ev: dict) -> int | None:
    hs = ev.get("homeScore", {})
    aw = ev.get("awayScore", {})
    p1a = hs.get("period1")
    p1b = aw.get("period1")
    if isinstance(p1a, int) and isinstance(p1b, int):
        return p1a + p1b
    return None

def build_team_summary(api: API, team: dict, surface: str, cache: dict[tuple[int, str], dict]) -> dict:
    team_id = team.get("id")
    if not team_id:
        return {
            "rank": None,
            "user_count": int(team.get("userCount", 0) or 0),
            "winrate": 0.5,
            "surface_winrate": 0.5,
            "avg_first_set_games": 9.0,
            "first_set_over_rate": 0.5,
            "first_set_under_rate": 0.5,
            "first_set_samples": 0,
            "history_matches": 0,
            "surface_matches": 0,
            "fetched_at": time.time(),
        }

    team_cache_key = cache_key(team_id, surface)
    cached = cache.get(team_cache_key)
    if cached and all(
        key in cached
        for key in ("first_set_over_rate", "first_set_under_rate", "first_set_samples", "surface_matches")
    ):
        return cached

    matches = api.sofa_team_last_events(team_id)
    wins = 0
    total = 0
    surf_wins = 0
    surf_total = 0
    first_sets = []
    first_set_over_count = 0
    first_set_samples = 0

    for ev in matches[:10]:
        if event_status_type(ev) != "finished":
            continue
        won = winner_for_team(ev, team_id)
        if won is None:
            continue
        total += 1
        wins += int(won)

        ev_surface = infer_surface_from_event(ev)
        if ev_surface == surface:
            surf_total += 1
            surf_wins += int(won)

        fs_total = completed_first_set_total(ev)
        if fs_total is not None:
            first_sets.append(fs_total)
            first_set_samples += 1
            first_set_over_count += int(fs_total > 8)

    summary = {
        "rank": team.get("ranking"),
        "user_count": int(team.get("userCount", 0) or 0),
        "winrate": wins / total if total else 0.5,
        "surface_winrate": surf_wins / surf_total if surf_total else 0.5,
        "avg_first_set_games": round(sum(first_sets) / len(first_sets), 2) if first_sets else 9.0,
        "first_set_over_rate": round(first_set_over_count / first_set_samples, 3) if first_set_samples else 0.5,
        "first_set_under_rate": round(1 - (first_set_over_count / first_set_samples), 3) if first_set_samples else 0.5,
        "first_set_samples": first_set_samples,
        "history_matches": total,
        "surface_matches": surf_total,
        "wins": wins,
        "losses": max(0, total - wins),
        "fetched_at": time.time(),
    }
    cache[team_cache_key] = summary
    return summary

def live_match_edge(ev: dict) -> float:
    if event_status_type(ev) != "inprogress":
        return 0.0

    hs = ev.get("homeScore", {})
    aw = ev.get("awayScore", {})
    edge = 0.0

    sets_a = hs.get("current", 0) or 0
    sets_b = aw.get("current", 0) or 0
    edge += (sets_a - sets_b) * 1.35

    for period in ("period1", "period2", "period3", "period4", "period5"):
        ga = hs.get(period)
        gb = aw.get(period)
        if isinstance(ga, int) and isinstance(gb, int):
            edge += (ga - gb) * 0.12

    edge += (point_score_to_edge(hs.get("point")) - point_score_to_edge(aw.get("point"))) * 0.8
    return edge

def predict_sofa_match(ev: dict, sum_a: dict, sum_b: dict, surface: str) -> dict:
    is_doubles = is_doubles_event(ev)
    is_live = event_status_type(ev) == "inprogress"

    rank_a = sum_a.get("rank")
    rank_b = sum_b.get("rank")
    rank_edge = 0.0
    ranked_sides = 0
    if isinstance(rank_a, int) and isinstance(rank_b, int) and rank_a > 0 and rank_b > 0:
        rank_edge = clamp((rank_b - rank_a) / 70, -2.8, 2.8)
        ranked_sides = 2
    else:
        ranked_sides = int(isinstance(rank_a, int) and rank_a > 0) + int(isinstance(rank_b, int) and rank_b > 0)

    form_edge = (sum_a.get("winrate", 0.5) - sum_b.get("winrate", 0.5)) * 1.7
    surface_edge = (sum_a.get("surface_winrate", 0.5) - sum_b.get("surface_winrate", 0.5)) * 1.1
    pop_edge = clamp(
        (math.log1p(sum_a.get("user_count", 0)) - math.log1p(sum_b.get("user_count", 0))) / 4,
        -0.35,
        0.35,
    )
    live_edge = live_match_edge(ev)

    edge = rank_edge + form_edge + surface_edge + pop_edge + live_edge
    pa_raw = clamp(logistic(edge), 0.08, 0.92)

    history_sides = int(sum_a.get("history_matches", 0) >= 3) + int(sum_b.get("history_matches", 0) >= 3)
    surface_sides = int(sum_a.get("surface_matches", 0) >= 2) + int(sum_b.get("surface_matches", 0) >= 2)

    reliability = 0.34
    reliability += ranked_sides * 0.12
    reliability += history_sides * 0.10
    reliability += surface_sides * 0.06
    if is_live:
        reliability += 0.12
    if is_doubles:
        reliability *= 0.72
    reliability = clamp(reliability, 0.28, 1.0)

    pa = 0.5 + (pa_raw - 0.5) * reliability
    max_prob = 0.92 if is_live else 0.84
    if is_doubles:
        max_prob = 0.80 if is_live else 0.68
    elif ranked_sides == 0 and history_sides <= 1:
        max_prob = 0.74 if is_live else 0.62
    elif ranked_sides <= 1 and history_sides <= 1:
        max_prob = 0.80 if is_live else 0.68

    pa = clamp(pa, 1 - max_prob, max_prob)
    pb = 1 - pa

    ou = modelo_over_under(pa, pb, surface, 1)
    hist_fs = (sum_a.get("avg_first_set_games", 9.0) + sum_b.get("avg_first_set_games", 9.0)) / 2
    avg_prior = clamp(0.5 + (hist_fs - 9.0) * 0.08, 0.18, 0.82)
    market_prior = ou["prob_over"] / 100

    sample_a = int(sum_a.get("first_set_samples", 0) or 0)
    sample_b = int(sum_b.get("first_set_samples", 0) or 0)
    empirical_samples = sample_a + sample_b
    empirical_over = 0.5
    if empirical_samples:
        empirical_over = (
            sum_a.get("first_set_over_rate", 0.5) * sample_a
            + sum_b.get("first_set_over_rate", 0.5) * sample_b
        ) / empirical_samples

    historical_prior = (0.65 * empirical_over) + (0.35 * avg_prior)
    history_strength = min(empirical_samples, 12) / 12 if empirical_samples else 0.0
    blended_history = history_strength * historical_prior + (1 - history_strength) * avg_prior
    if empirical_samples:
        prob_over = (0.58 * market_prior) + (0.42 * blended_history)
    else:
        prob_over = (0.72 * market_prior) + (0.28 * avg_prior)

    hs = ev.get("homeScore", {})
    aw = ev.get("awayScore", {})
    p1a = hs.get("period1")
    p1b = aw.get("period1")
    status_desc = str(ev.get("status", {}).get("description", "")).lower()
    sets_a = hs.get("current", 0) or 0
    sets_b = aw.get("current", 0) or 0
    first_set_live = False
    exact_ou = False

    if is_live and isinstance(p1a, int) and isinstance(p1b, int):
        first_set_live = (sets_a + sets_b == 0 and not is_first_set_finished(p1a, p1b))
        if any(token in status_desc for token in ("1st set", "set 1", "first set")):
            first_set_live = True
        if any(token in status_desc for token in ("2nd set", "set 2", "second set", "3rd set", "set 3", "third set")):
            first_set_live = False

    if isinstance(p1a, int) and isinstance(p1b, int):
        if event_status_type(ev) == "finished" or (is_live and not first_set_live):
            prob_over = 0.99 if (p1a + p1b) > 8 else 0.01
            exact_ou = True
        elif first_set_live:
            gender = infer_gender_from_event(ev)
            hold_a, hold_b = hold_probabilities_from_context(pa, pb, surface, gender, sum_a, sum_b)
            current_server = first_set_current_server(ev)
            current_game_prob_a = None

            home_point = hs.get("point")
            away_point = aw.get("point")
            if home_point is not None or away_point is not None:
                if current_server == 1:
                    current_game_prob_a = game_win_probability_at_points(
                        hold_a,
                        point_label_to_level(home_point),
                        point_label_to_level(away_point),
                    )
                elif current_server == 2:
                    server_game_prob = game_win_probability_at_points(
                        hold_b,
                        point_label_to_level(away_point),
                        point_label_to_level(home_point),
                    )
                    current_game_prob_a = 1 - server_game_prob

            prob_over = exact_first_set_over_probability_live(
                p1a,
                p1b,
                current_server,
                current_game_prob_a,
                hold_a,
                hold_b,
            )
            exact_ou = True

    if not exact_ou:
        ou_reliability = 0.42 + history_sides * 0.10 + surface_sides * 0.04
        if empirical_samples >= 6:
            ou_reliability += 0.06
        if is_live:
            ou_reliability += 0.10
        if is_doubles:
            ou_reliability *= 0.82
        ou_reliability = clamp(ou_reliability, 0.35, 1.0)
        prob_over = 0.5 + (prob_over - 0.5) * ou_reliability

    prob_over = clamp(prob_over, 0.05, 0.99)
    winner_conf = round(abs(pa - 0.5) * 200, 1)
    level = "TOP" if winner_conf >= 28 else "BUENA" if winner_conf >= 18 else "POSIBLE" if winner_conf >= 10 else "RIESGO"

    return {
        "prob_a": round(pa * 100, 1),
        "prob_b": round(pb * 100, 1),
        "pred_ou": "OVER" if prob_over >= 0.52 else "UNDER",
        "prob_over": round(prob_over * 100, 1),
        "paridad": round(100 * min(pa, pb) / max(pa, pb), 1),
        "nivel": level,
        "winner_conf": winner_conf,
        "is_doubles": is_doubles,
        "reliability": round(reliability, 2),
    }

def live_note(ev: dict) -> str:
    status = ev.get("status", {})
    hs = ev.get("homeScore", {})
    aw = ev.get("awayScore", {})
    parts = [status.get("description", "")]
    if isinstance(hs.get("period1"), int) and isinstance(aw.get("period1"), int):
        parts.append(f"set1 {hs.get('period1')}-{aw.get('period1')}")
    if hs.get("point") or aw.get("point"):
        parts.append(f"pts {hs.get('point', '0')}-{aw.get('point', '0')}")
    return " · ".join([p for p in parts if p])

def cache_key(team_id: int, surface: str) -> tuple[int, str]:
    return (team_id, surface)

def cache_key_to_str(key: tuple[int, str]) -> str:
    return f"{key[0]}:{key[1]}"

def load_sofa_history_cache(path: str, ttl_hours: int) -> dict[tuple[int, str], dict]:
    if not path or not os.path.exists(path):
        return {}

    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        LOG.warning("No se pudo leer cache SofaScore %s: %s", path, e)
        return {}

    cache = {}
    now = time.time()
    ttl_seconds = max(0, ttl_hours) * 3600
    for key_str, value in raw.items():
        if not isinstance(value, dict) or ":" not in key_str:
            continue
        team_id_str, surface = key_str.split(":", 1)
        try:
            team_id = int(team_id_str)
        except ValueError:
            continue
        fetched_at = float(value.get("fetched_at", 0) or 0)
        if ttl_seconds and fetched_at and now - fetched_at > ttl_seconds:
            continue
        cache[(team_id, surface)] = value
    return cache

def save_sofa_history_cache(path: str, cache: dict[tuple[int, str], dict]):
    if not path:
        return
    try:
        serializable = {
            cache_key_to_str(key): value
            for key, value in cache.items()
            if isinstance(value, dict)
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(serializable, f, ensure_ascii=False, indent=2)
    except Exception as e:
        LOG.warning("No se pudo escribir cache SofaScore %s: %s", path, e)

def remove_vig(ca: float, cb: float) -> tuple[float, float]:
    """Elimina el margen de la casa. Retorna probabilidades limpias."""
    pa, pb = 1/ca, 1/cb
    t = pa + pb
    return pa/t, pb/t

def bar(value: float, width: int = 20) -> str:
    """Barra de progreso ASCII."""
    filled = round(value / 100 * width)
    filled = max(0, min(width, filled))
    empty  = width - filled
    if not COLOR_ENABLED:
        return f"{'#' * filled}{'.' * empty}"
    color  = C.BGRN if value >= 75 else (C.BYLW if value >= 55 else C.BRED)
    return f"{color}{'█' * filled}{C.DIM}{'░' * empty}{C.RST}"

def ev_str(ev: float) -> str:
    sign = "+" if ev >= 0 else ""
    s    = f"{sign}{ev:.1f}%"
    if ev >= 8:  return bold(red(s))
    if ev >= 3:  return grn(s)
    if ev >= 0:  return ylw(s)
    return dim(s)

def tw(s: str, width: int) -> str:
    """Trunca/rellena string ignorando códigos ANSI."""
    clean = ""
    in_esc = False
    for ch in s:
        if ch == "\033": in_esc = True
        if not in_esc:   clean += ch
        if in_esc and ch == "m": in_esc = False
    pad = max(0, width - len(clean))
    return s + " " * pad

# ══════════════════════════════════════════════════
#  API CLIENT
# ══════════════════════════════════════════════════

class API:
    def __init__(
        self,
        base_url: str,
        timeout: int,
        max_retries: int = 3,
        backoff: float = 0.8,
        exit_on_auth_error: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.public_sofa_base = PUBLIC_SOFA_BASE_DEFAULT.rstrip("/")
        self.timeout  = timeout
        self.exit_on_auth_error = exit_on_auth_error
        self.session  = requests.Session()
        self.session.headers["Accept"] = "application/json"
        adapter = HTTPAdapter(
            max_retries=Retry(
                total=max_retries,
                backoff_factor=backoff,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset(["GET"]),
            )
        )
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self._lock    = threading.Lock()
        self.used     = 0
        self.remaining = 0

    def sofa_get(self, path: str, params: dict = None) -> dict | list | None:
        """Call Sofascore via RapidAPI (non-odds data)."""
        if not SOFA_KEY:
            LOG.error("SOFA_KEY no configurada")
            return None
        url = f"{SOFA_BASE_DEFAULT.rstrip('/')}/{path.lstrip('/')}"
        try:
            r = self.session.get(
                url,
                params=params or {},
                headers={
                    "x-rapidapi-host": SOFA_HOST,
                    "x-rapidapi-key": SOFA_KEY,
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
            if r.status_code == 200:
                return r.json()
            LOG.warning("Sofascore %s -> %s %s", url, r.status_code, r.text[:120])
        except Exception as e:
            LOG.error("Error Sofascore %s: %s", path, e)
        return None

    def public_sofa_get(self, path: str, params: dict = None) -> dict | list | None:
        url = f"{self.public_sofa_base}/{path.lstrip('/')}"
        try:
            r = self.session.get(url, params=params or {}, timeout=self.timeout)
            if r.status_code == 200:
                return r.json()
            LOG.warning("SofaScore public %s -> %s %s", url, r.status_code, r.text[:120])
        except Exception as e:
            LOG.error("Error SofaScore public %s: %s", path, e)
        return None

    def sofa_api_get(self, path: str, params: dict = None) -> dict | list | None:
        data = self.public_sofa_get(path, params)
        if data is None and SOFA_KEY:
            data = self.sofa_get(path, params)
        return data

    def _get(self, endpoint: str, params: dict = None) -> list | dict | None:
        params = params or {}
        params["apiKey"] = API_KEY
        try:
            r = self.session.get(
                f"{self.base_url}/{endpoint}",
                params=params,
                timeout=self.timeout
            )
            with self._lock:
                try:
                    self.used      = int(r.headers.get("x-requests-used", 0))
                    self.remaining = int(r.headers.get("x-requests-remaining", 0))
                except Exception:
                    pass

            if r.status_code == 200:   return r.json()
            if r.status_code == 401:
                msg = "❌ API Key inválida. Verifica tu .env"
                if self.exit_on_auth_error:
                    print(red(msg))
                    sys.exit(1)
                LOG.error(msg)
                return None
            if r.status_code == 429:
                retry_after = r.headers.get("Retry-After", "30")
                LOG.warning("Rate limit alcanzado. Retry-After=%s", retry_after)
                time.sleep(float(retry_after))
                return None
            if r.status_code == 422:   return None  # mercado inválido, ignorar
            LOG.debug("Respuesta no exitosa %s: %s", r.status_code, r.text[:200])
            return None
        except requests.exceptions.Timeout:
            LOG.warning("Timeout en %s", endpoint)
            return None
        except Exception as e:
            LOG.exception("Error en petición %s: %s", endpoint, e)
            return None

    def tennis_sports(self, include_inactive: bool = False, force_all: bool = False) -> list[dict]:
        data = self._get("sports") or []
        sports = []
        for s in data:
            if not include_inactive and not s.get("active"):
                continue
            key = s.get("key", "").lower()
            title = s.get("title", "").lower()
            if force_all:
                if "tennis" in key or "tennis" in title:
                    sports.append(s)
                continue
            if any(k in key for k in TENNIS_KEYWORDS) or "tennis" in title:
                sports.append(s)
        return sports

    def odds(self, sport_key: str, regions: str) -> list[dict]:
        return self._get(
            f"sports/{sport_key}/odds",
            params={"regions": regions, "markets":"h2h",
                    "oddsFormat":"decimal","dateFormat":"iso"}
        ) or []

    def odds_upcoming(self, regions: str) -> list[dict]:
        return self._get(
            "sports/upcoming/odds",
            params={"regions": regions, "markets":"h2h",
                    "oddsFormat":"decimal","dateFormat":"iso"}
        ) or []

    def sofa_live_events(self) -> list[dict]:
        data = self.sofa_api_get("/sport/tennis/events/live") or {}
        return data.get("events", []) if isinstance(data, dict) else []

    def sofa_scheduled_events(self, date_str: str) -> list[dict]:
        data = self.sofa_api_get(f"/sport/tennis/scheduled-events/{date_str}") or {}
        return data.get("events", []) if isinstance(data, dict) else []

    def sofa_team_last_events(self, team_id: int) -> list[dict]:
        data = self.sofa_api_get(f"/team/{team_id}/events/last/0") or {}
        return data.get("events", []) if isinstance(data, dict) else []

# ══════════════════════════════════════════════════
#  MODELOS DE PREDICCIÓN
# ══════════════════════════════════════════════════

def modelo_over_under(pa: float, pb: float, surf: str, n_books: int) -> dict:
    """
    Predice Over/Under 8.5 juegos en el primer set.
    pa, pb: probabilidades limpias (sin vig) del ganador del partido.
    """
    paridad  = round(100 * min(pa, pb) / max(pa, pb), 1)
    base     = BASE_OVER.get(surf, 0.58)
    f_par    = 0.70 + (paridad / 100) * 0.45
    f_surf   = SURF_FACTOR.get(surf, 0.98)
    f_liq    = 1.0 + min(n_books - 1, 9) * 0.002

    prob_over = max(0.30, min(0.82, base * f_par * f_surf * f_liq))

    # Cuota sintética del mercado Over 8.5
    prob_mkt  = max(0.35, min(0.75, base * (0.90 + paridad / 1000)))
    cuota_syn = 1 / prob_mkt
    ev        = prob_over * (cuota_syn - 1) - (1 - prob_over)

    return {
        "paridad":    paridad,
        "prob_over":  round(prob_over * 100, 1),
        "ev_over":    round(ev * 100, 1),
        "pred":       "OVER" if prob_over >= 0.52 else "UNDER",
        "confianza":  abs(prob_over - 0.50) * 200,   # 0-100
    }

def modelo_ganador_set1(pa: float, pb: float, surf: str) -> dict:
    """
    Predice el ganador del primer set.
    Los sets tienen más varianza que el partido completo:
    comprimimos probabilidades un 12% hacia el 50%.
    También ajustamos por superficie (ventaja de saque).
    """
    COMPRESSION = 0.88
    surf_serve_bonus = {"grass": 0.03, "indoor": 0.015, "hard": 0, "clay": -0.01}
    bonus = surf_serve_bonus.get(surf, 0)

    # Favorito gana set1 con probabilidad ligeramente menor que el partido
    p_fav_set1  = 0.50 + (max(pa, pb) - 0.50) * COMPRESSION
    p_fav_set1  = max(0.50, min(0.85, p_fav_set1 + bonus))
    p_und_set1  = 1 - p_fav_set1

    if pa >= pb:
        pa_s1, pb_s1 = p_fav_set1, p_und_set1
    else:
        pa_s1, pb_s1 = p_und_set1, p_fav_set1

    # EV para apostar al favorito del set
    # Cuota justa del set (ligeramente más alta que h2h)
    cuota_fav_set = 1 / p_fav_set1 * 1.06   # casa cobra ~6% margen
    ev_fav = p_fav_set1 * (cuota_fav_set - 1) - (1 - p_fav_set1)

    return {
        "prob_a": round(pa_s1 * 100, 1),
        "prob_b": round(pb_s1 * 100, 1),
        "fav":    "A" if pa_s1 >= pb_s1 else "B",
        "ev_fav": round(ev_fav * 100, 1),
    }

def nivel_señal(ev_over: float, paridad: float) -> str:
    if ev_over >= 8  and paridad >= 85: return "TOP"
    if ev_over >= 3  and paridad >= 68: return "BUENA"
    if ev_over >= 0  and paridad >= 55: return "POSIBLE"
    if paridad < 38:                    return "RIESGO"
    return "NEUTRO"

# ══════════════════════════════════════════════════
#  RECOLECCIÓN PARALELA
# ══════════════════════════════════════════════════

def fetch_tournament(api: API, sport: dict, regions: str) -> list[dict]:
    """Descarga y procesa un torneo. Ejecutado en threads."""
    events = api.odds(sport["key"], regions)
    rows   = []
    seen   = set()

    for ev in events:
        eid = ev.get("id","")
        if eid in seen: continue
        seen.add(eid)

        books = ev.get("bookmakers", [])
        if not books: continue

        # Best line entre todas las casas
        best = {}
        for bm in books:
            for mkt in bm.get("markets", []):
                if mkt.get("key") != "h2h": continue
                for oc in mkt.get("outcomes", []):
                    nm, pr = oc.get("name",""), oc.get("price", 0)
                    if pr > best.get(nm, 0):
                        best[nm] = pr

        home = ev.get("home_team","")
        away = ev.get("away_team","")
        if home not in best or away not in best: continue

        ca, cb = best[home], best[away]
        surf   = infer_surface(sport["key"], sport.get("title",""))
        pa, pb = remove_vig(ca, cb)
        n_b    = len(books)
        fecha, hora = col_time(ev.get("commence_time",""))

        ou   = modelo_over_under(pa, pb, surf, n_b)
        g1   = modelo_ganador_set1(pa, pb, surf)
        niv  = nivel_señal(ou["ev_over"], ou["paridad"])

        rows.append({
            "source":    "odds",
            "torneo":    sport.get("title", sport["key"]),
            "jugador_a": home,
            "jugador_b": away,
            "cuota_a":   round(ca, 2),
            "cuota_b":   round(cb, 2),
            "prob_a":    round(pa * 100, 1),
            "prob_b":    round(pb, 1) * 100,   # se recalcula abajo
            "superficie":surf,
            "casas":     n_b,
            "fecha":     fecha,
            "hora":      hora,
            "timestamp": ev.get("commence_time",""),
            # Over/Under
            "paridad":   ou["paridad"],
            "prob_over": ou["prob_over"],
            "ev_over":   ou["ev_over"],
            "pred_ou":   ou["pred"],
            # Ganador set 1
            "prob_a_s1": g1["prob_a"],
            "prob_b_s1": g1["prob_b"],
            "fav_s1":    home if g1["fav"] == "A" else away,
            "ev_fav_s1": g1["ev_fav"],
            # Nivel
            "nivel":     niv,
            "status":    "Not started",
            "status_type": "notstarted",
            "match_id":  eid,
        })
    return rows

def recolectar(api: API, solo_top: bool = False) -> list[dict]:
    """Recolecta todos los torneos en paralelo."""
    sports = api.tennis_sports()
    if not sports:
        return []

    all_matches = []
    lock = threading.Lock()

    def worker(sport):
        rows = fetch_tournament(api, sport, regions=DEFAULT_REGIONS)
        with lock:
            all_matches.extend(rows)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(worker, s): s for s in sports}
        for f in as_completed(futures):
            pass   # los resultados ya se agregan en worker

    # Ordenar: nivel → ev → hora
    orden = {"TOP":0,"BUENA":1,"POSIBLE":2,"NEUTRO":3,"RIESGO":4}
    all_matches.sort(key=lambda m: (
        orden.get(m["nivel"], 3),
        -m["ev_over"],
        m["timestamp"],
    ))

    if solo_top:
        all_matches = [m for m in all_matches if m["nivel"] in ("TOP","BUENA")]

    return all_matches

def collect_sofa_events(
    api: API,
    days_ahead: int,
    include_live: bool,
    include_finished: bool,
    include_doubles: bool,
) -> list[dict]:
    events = []
    seen = set()

    if include_live:
        for ev in api.sofa_live_events():
            eid = ev.get("id")
            if eid and eid not in seen and is_relevant_sofa_event(
                ev,
                include_finished=include_finished,
                include_doubles=include_doubles,
            ):
                seen.add(eid)
                events.append(ev)

    for date_str in iter_dates(days_ahead):
        for ev in api.sofa_scheduled_events(date_str):
            eid = ev.get("id")
            if eid and eid not in seen and is_relevant_sofa_event(
                ev,
                include_finished=include_finished,
                include_doubles=include_doubles,
            ):
                seen.add(eid)
                events.append(ev)

    return events

def rows_from_sofa_events(
    api: API,
    events: list[dict],
    args=None,
    history_cache: dict[tuple[int, str], dict] | None = None,
    show_progress: bool = True,
) -> list[dict]:
    if not events:
        return []

    if history_cache is None:
        history_cache = {}
    teams: dict[tuple[int, str], dict] = {}
    for ev in events:
        surface = infer_surface_from_event(ev)
        for side in ("homeTeam", "awayTeam"):
            team = ev.get(side, {})
            team_id = team.get("id")
            team_key = (team_id, surface)
            if team_id and team_key not in teams:
                teams[team_key] = team

    workers = args.max_workers if args else MAX_WORKERS
    if not getattr(args, "sofa_no_history", False):
        if show_progress:
            sys.stdout.write(f"\r  {dim('Cargando historial de')} {cyn(str(len(teams)))} {dim('jugadores/equipos...')}")
            sys.stdout.flush()
        done = 0
        lock = threading.Lock()

        def load_team(item):
            (_, surface), team = item
            build_team_summary(api, team, surface, history_cache)
            nonlocal done
            with lock:
                done += 1
                if show_progress and (done == len(teams) or done % 10 == 0):
                    sys.stdout.write(f"\r  {grn('◌')} historial {done}/{len(teams)}")
                    sys.stdout.flush()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(as_completed([pool.submit(load_team, item) for item in teams.items()]))
        if show_progress:
            print()

    rows = []
    for ev in events:
        home = ev.get("homeTeam", {})
        away = ev.get("awayTeam", {})
        if not home or not away:
            continue

        surface = infer_surface_from_event(ev)
        sum_a = build_team_summary(api, home, surface, history_cache) if not getattr(args, "sofa_no_history", False) else {
            "rank": home.get("ranking"),
            "user_count": int(home.get("userCount", 0) or 0),
            "winrate": 0.5,
            "surface_winrate": 0.5,
            "avg_first_set_games": 9.0,
            "first_set_over_rate": 0.5,
            "first_set_under_rate": 0.5,
            "first_set_samples": 0,
            "history_matches": 0,
            "surface_matches": 0,
            "wins": 0,
            "losses": 0,
        }
        sum_b = build_team_summary(api, away, surface, history_cache) if not getattr(args, "sofa_no_history", False) else {
            "rank": away.get("ranking"),
            "user_count": int(away.get("userCount", 0) or 0),
            "winrate": 0.5,
            "surface_winrate": 0.5,
            "avg_first_set_games": 9.0,
            "first_set_over_rate": 0.5,
            "first_set_under_rate": 0.5,
            "first_set_samples": 0,
            "history_matches": 0,
            "surface_matches": 0,
            "wins": 0,
            "losses": 0,
        }

        pred = predict_sofa_match(ev, sum_a, sum_b, surface)
        fecha, hora = col_time(datetime.fromtimestamp(ev.get("startTimestamp", 0), tz=timezone.utc).isoformat())
        fav = home.get("name", "") if pred["prob_a"] >= pred["prob_b"] else away.get("name", "")

        rows.append({
            "source": "sofa",
            "torneo": ev.get("tournament", {}).get("name")
                      or ev.get("tournament", {}).get("uniqueTournament", {}).get("name")
                      or "SofaScore Tennis",
            "jugador_a": home.get("name", ""),
            "jugador_b": away.get("name", ""),
            "rank_a": sum_a.get("rank"),
            "rank_b": sum_b.get("rank"),
            "cuota_a": 0.0,
            "cuota_b": 0.0,
            "prob_a": pred["prob_a"],
            "prob_b": pred["prob_b"],
            "superficie": surface,
            "casas": 0,
            "fecha": fecha,
            "hora": hora,
            "timestamp": datetime.fromtimestamp(ev.get("startTimestamp", 0), tz=timezone.utc).isoformat(),
            "paridad": pred["paridad"],
            "prob_over": pred["prob_over"],
            "ev_over": 0.0,
            "pred_ou": pred["pred_ou"],
            "prob_a_s1": pred["prob_a"],
            "prob_b_s1": pred["prob_b"],
            "fav_s1": fav,
            "ev_fav_s1": 0.0,
            "nivel": pred["nivel"],
            "winner_conf": pred["winner_conf"],
            "reliability": pred["reliability"],
            "is_doubles": pred["is_doubles"],
            "status": ev.get("status", {}).get("description", ""),
            "status_type": event_status_type(ev),
            "live_note": live_note(ev),
            "history_a": f"{sum_a.get('wins', 0)}-{sum_a.get('losses', 0)}",
            "history_b": f"{sum_b.get('wins', 0)}-{sum_b.get('losses', 0)}",
            "avg_fs_a": sum_a.get("avg_first_set_games", 9.0),
            "avg_fs_b": sum_b.get("avg_first_set_games", 9.0),
            "match_id": ev.get("id"),
        })

    orden = {"TOP": 0, "BUENA": 1, "POSIBLE": 2, "RIESGO": 3, "NEUTRO": 4}
    rows.sort(key=lambda m: (
        orden.get(m["nivel"], 4),
        -m["winner_conf"],
        m["timestamp"],
    ))
    return rows

# ══════════════════════════════════════════════════
#  TERMINAL UI
# ══════════════════════════════════════════════════

W = 58   # ancho de caja (se puede cambiar con --width)

def line(ch="─"): return ch * W

def box_top():    print(f"┌{line()}┐")
def box_bot():    print(f"└{line()}┘")
def box_div():    print(f"├{line()}┤")
def box_row(s):
    print(f"│ {tw(s, W-2)} │")

def set_width(width: int):
    global W
    W = max(40, min(width, 120))

def print_banner():
    print()
    print(f"┌{line('═')}┐")
    t1 = bold(wht("COFLAS PRO")) + "  " + dim("v3.0")
    t2 = dim("Over/Under 8.5 · Ganador Set 1 · ATP/WTA/Challenger")
    print(f"║ {tw(t1, W-2)} ║")
    print(f"║ {tw(t2, W-2)} ║")
    print(f"└{line('═')}┘")
    print()

def surf_label(s: str) -> str:
    col = SURF_COLOR.get(s, dim)
    labels = {"hard":"HARD","clay":"CLAY","grass":"GRASS","indoor":"INDOOR"}
    return col(labels.get(s, s.upper()))

def print_stats(matches: list, api: API, elapsed: float, n_torneos: int):
    tops    = sum(1 for m in matches if m["nivel"] == "TOP")
    buenas  = sum(1 for m in matches if m["nivel"] == "BUENA")
    posible = sum(1 for m in matches if m["nivel"] == "POSIBLE")
    total   = len(matches)
    now     = datetime.now().strftime("%H:%M:%S")
    sofa_mode = any(m.get("source") == "sofa" for m in matches)
    live_total = sum(1 for m in matches if m.get("status_type") == "inprogress")
    future_total = sum(1 for m in matches if m.get("status_type") == "notstarted")

    box_top()
    box_row(bold(wht("RESUMEN  ")) + dim(f"Actualizado {now}"))
    box_div()
    box_row(f"  Torneos activos  {cyn(str(n_torneos)):<20} Partidos  {cyn(str(total))}")
    box_row(f"  🔥 TOP PICKS     {red(str(tops)):<20} ✅ Probables  {grn(str(buenas))}")
    if sofa_mode:
        box_row(f"  🟡 Posibles      {ylw(str(posible)):<20} Live/Futuros  {dim(f'{live_total}/{future_total}')}")
    else:
        box_row(f"  🟡 Posibles      {ylw(str(posible)):<20} API left  {dim(str(api.remaining))}")
    box_row(f"  ⏱  {elapsed:.1f}s  ·  requests usadas: {api.used}")
    box_bot()
    print()

def print_match(m: dict, i: int):
    if m.get("source") == "sofa":
        return print_match_sofa(m, i)

    niv    = m["nivel"]
    col    = NIVEL_COLOR.get(niv, dim)
    surf   = m["superficie"]

    # ── Encabezado del torneo ──────────────────────
    if i == 0 or True:   # siempre mostrar torneo
        torneo_str = cyn(m["torneo"][:38]) + "  " + surf_label(surf)
        print(f"\n {torneo_str}")
        print(f" {dim(line('─'))}")

    # ── Caja del partido ───────────────────────────
    box_top()

    # Jugadores + cuotas
    ja = bold(wht(m["jugador_a"][:20]))
    jb = bold(wht(m["jugador_b"][:20]))
    ca = ylw(f"{m['cuota_a']:.2f}")
    cb = ylw(f"{m['cuota_b']:.2f}")
    box_row(f"{tw(ja,22)} {ca}   {dim('vs')}   {cb} {jb}")

    # Probabilidades limpias
    pa_str = dim(f"{m['prob_a']:.0f}%")
    pb_str = dim(f"{m['prob_b']:.0f}%")
    box_row(f"  {pa_str:<26}{dim(f'{m[chr(112)+chr(114)+chr(111)+chr(98)+chr(95)+chr(98)]:.0f}%')}")

    # Fecha y hora
    box_row(f"  📅 {m['fecha']}   🕐 {m['hora']} (Colombia)   🏦 {m['casas']} casas")

    box_div()

    # ── Over / Under ───────────────────────────────
    pred_ou = m["pred_ou"]
    ev_ou   = m["ev_over"]
    p_over  = m["prob_over"]
    ou_color = grn if pred_ou == "OVER" else ylw
    niv_tag  = col(f" {niv} ")

    barra = bar(m["paridad"])
    par_str = f"Paridad {barra} {cyn(str(m['paridad']))}"

    box_row(par_str)
    box_row(
        f"  SET 1 O/U 8.5  →  {ou_color(bold(pred_ou))}  "
        f"{dim(f'P:{p_over}%')}  EV {ev_str(ev_ou)}  {niv_tag}"
    )

    # ── Ganador Set 1 ──────────────────────────────
    fav    = m["fav_s1"]
    ev_g1  = m["ev_fav_s1"]
    p_fav  = m["prob_a_s1"] if fav == m["jugador_a"] else m["prob_b_s1"]
    fav_short = fav.split()[-1][:14]   # apellido

    box_row(
        f"  SET 1 GANADOR  →  {bold(wht(fav_short))}  "
        f"{dim(f'P:{p_fav:.0f}%')}  EV {ev_str(ev_g1)}"
    )

    box_bot()

def format_rank(rank) -> str:
    return f"#{rank}" if isinstance(rank, int) and rank > 0 else "s/r"

def print_match_sofa(m: dict, i: int):
    niv    = m["nivel"]
    col    = NIVEL_COLOR.get(niv, dim)
    surf   = m["superficie"]

    torneo_str = cyn(m["torneo"][:38]) + "  " + surf_label(surf)
    print(f"\n {torneo_str}")
    print(f" {dim(line('─'))}")

    box_top()

    ja = bold(wht(m["jugador_a"][:22]))
    jb = bold(wht(m["jugador_b"][:22]))
    ra = dim(format_rank(m.get("rank_a")))
    rb = dim(format_rank(m.get("rank_b")))
    box_row(f"{tw(ja,22)} {ra}   {dim('vs')}   {rb} {jb}")
    box_row(f"  📅 {m['fecha']}   🕐 {m['hora']}   {dim(m.get('status', ''))}")
    if m.get("status_type") == "inprogress":
        box_row(f"  LIVE  {ylw(m.get('live_note', ''))}")
    else:
        meta = []
        if m.get("is_doubles"):
            meta.append("Doubles")
        if m.get("reliability") is not None:
            meta.append(f"Conf {int(round(m['reliability'] * 100))}%")
        if meta:
            box_row(f"  {dim(' · '.join(meta))}")

    box_div()

    fav = m["fav_s1"]
    p_fav = m["prob_a_s1"] if fav == m["jugador_a"] else m["prob_b_s1"]
    niv_tag = col(f" {niv} ")
    hist_str = dim(f"Hist {m.get('history_a')}/{m.get('history_b')}")
    box_row(
        f"  GANADOR  →  {bold(wht(fav.split()[-1][:14]))}  "
        f"{dim(f'P:{p_fav:.0f}%')}  {hist_str}  {niv_tag}"
    )

    barra = bar(m["paridad"])
    box_row(f"Paridad {barra} {cyn(str(m['paridad']))}")
    ou_color = grn if m["pred_ou"] == "OVER" else ylw
    fs_avg_str = dim(f"FS avg {m.get('avg_fs_a', 9.0):.1f}/{m.get('avg_fs_b', 9.0):.1f}")
    prob_over_str = dim(f"P:{m['prob_over']}%")
    box_row(
        f"  SET 1 O/U 8.5  →  {ou_color(bold(m['pred_ou']))}  "
        f"{prob_over_str}  {fs_avg_str}"
    )

    box_bot()

def print_empty():
    print()
    box_top()
    box_row(ylw("  ⚠️  Sin partidos con cuotas disponibles ahora."))
    box_row(dim("     Puede que no haya torneos activos en este momento."))
    box_row(dim("     Intenta más tarde o revisa tu API key."))
    box_bot()

def print_loading(n_torneos: int):
    sys.stdout.write(
        f"\r  {dim('Analizando')} {cyn(str(n_torneos))} "
        f"{dim('torneos en paralelo...')}"
    )
    sys.stdout.flush()

def normalize_search_text(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())

def filter_matches_by_player(matches: list[dict], query: str) -> list[dict]:
    needle = normalize_search_text(query)
    if not needle:
        return matches
    filtered = []
    for match in matches:
        player_a = normalize_search_text(match.get("jugador_a", ""))
        player_b = normalize_search_text(match.get("jugador_b", ""))
        if needle in player_a or needle in player_b:
            filtered.append(match)
    return filtered

def print_filtered_empty(query: str):
    print()
    box_top()
    box_row(ylw(f"  ⚠️  Sin coincidencias para: {query}"))
    box_row(dim("     Intenta con apellido, nombre parcial o sin tildes."))
    box_bot()

# ══════════════════════════════════════════════════
#  EXPORTS
# ══════════════════════════════════════════════════

def export_json(rows: list[dict], path: str):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        print(dim(f"  → JSON guardado en {path}"))
    except Exception as e:
        LOG.error("No se pudo escribir JSON: %s", e)

def export_csv(rows: list[dict], path: str):
    if not rows:
        LOG.warning("No hay filas para CSV")
        return
    try:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(dim(f"  → CSV guardado en {path}"))
    except Exception as e:
        LOG.error("No se pudo escribir CSV: %s", e)

# ══════════════════════════════════════════════════
#  PIPELINE PRINCIPAL
# ══════════════════════════════════════════════════

def run_odds(solo_top: bool = False, args=None):
    print_banner()

    if not API_KEY or API_KEY == "TU_API_KEY_AQUI":
        print(red("❌ Falta la API Key."))
        print(dim("   Edita el archivo .env y agrega:"))
        print(dim("   ODDS_API_KEY=tu_key_aqui"))
        sys.exit(1)

    api = API(
        base_url=args.api_base if args else API_BASE_DEFAULT,
        timeout=args.timeout if args else REQUEST_TIMEOUT,
        max_retries=4,
    )

    # Obtener lista de torneos
    t0 = time.time()
    sys.stdout.write(dim("  Buscando torneos de tenis activos..."))
    sys.stdout.flush()
    regions = args.regions if args else DEFAULT_REGIONS

    sports = []
    if args and args.scan_upcoming:
        events = api.odds_upcoming(regions=regions)
        # agrupar por sport_key
        by_sport: dict[str, list[dict]] = {}
        for ev in events:
            skey = ev.get("sport_key", "")
            if not skey: continue
            # filtrar solo tenis
            if not any(k in skey.lower() for k in TENNIS_KEYWORDS):
                continue
            by_sport.setdefault(skey, []).append(ev)
        # crear pseudo sports para procesamiento
        for key, evs in by_sport.items():
            title = evs[0].get("sport_title", key)
            sports.append({"key": key, "title": title, "events": evs, "active": True})
    else:
        sports = api.tennis_sports(
            include_inactive=bool(args.include_inactive) if args else False,
            force_all=bool(args.force_all_tennis) if args else False,
        )
    sys.stdout.write(f"\r  {grn('✓')} {cyn(str(len(sports)))} torneos encontrados. "
                     f"Descargando cuotas...\n")
    sys.stdout.flush()

    if not sports:
        print(ylw("  ⚠️  No hay torneos activos ahora."))
        return

    # Recolectar en paralelo
    all_matches = []
    lock = threading.Lock()

    def worker(sport):
        rows = fetch_tournament(api, sport, regions=regions)
        with lock:
            all_matches.extend(rows)

    workers = args.max_workers if args else MAX_WORKERS
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(worker, s): s for s in sports}
        done = 0
        for f in as_completed(futures):
            done += 1
            sys.stdout.write(
                f"\r  {grn('●')} {done}/{len(sports)} torneos procesados   "
            )
            sys.stdout.flush()

    print()

    # Ordenar
    orden = {"TOP":0,"BUENA":1,"POSIBLE":2,"NEUTRO":3,"RIESGO":4}
    all_matches.sort(key=lambda m: (
        orden.get(m["nivel"], 3),
        -m["ev_over"],
        m["timestamp"],
    ))

    # Corregir prob_b (bug tipográfico en fetch)
    for m in all_matches:
        ca, cb = m["cuota_a"], m["cuota_b"]
        pa, pb = remove_vig(ca, cb)
        m["prob_a"] = round(pa * 100, 1)
        m["prob_b"] = round(pb * 100, 1)

    if solo_top:
        all_matches = [m for m in all_matches if m["nivel"] in ("TOP","BUENA")]
    if args and args.buscar:
        all_matches = filter_matches_by_player(all_matches, args.buscar)

    elapsed = round(time.time() - t0, 1)

    # Exports
    if args:
        if args.json_out:
            export_json(all_matches, args.json_out)
        if args.csv_out:
            export_csv(all_matches, args.csv_out)

    # Imprimir
    print_stats(all_matches, api, elapsed, len(sports))

    if not all_matches:
        if args and args.buscar:
            print_filtered_empty(args.buscar)
        else:
            print_empty()
        return

    for i, m in enumerate(all_matches):
        print_match(m, i)

    print()
    print(dim(f"  {len(all_matches)} partidos analizados · "
              f"{api.remaining} requests restantes · "
              f"Hora {CURRENT_TZ}: {datetime.now(CURRENT_TZ).strftime('%H:%M')}"))
    print()

def run_sofa(solo_top: bool = False, args=None):
    print_banner()

    api = API(
        base_url=args.api_base if args else API_BASE_DEFAULT,
        timeout=args.timeout if args else REQUEST_TIMEOUT,
        max_retries=4,
    )

    t0 = time.time()
    sys.stdout.write(dim("  Buscando tenis futuro/en vivo en SofaScore..."))
    sys.stdout.flush()

    days = args.sofa_days if args else DEFAULT_SOFA_DAYS
    include_live = not bool(args.sofa_no_live) if args else True
    include_finished = bool(args.sofa_include_finished) if args else False
    include_doubles = bool(args.sofa_include_doubles) if args else False
    history_cache = {}
    if not getattr(args, "sofa_no_history", False) and not getattr(args, "sofa_no_cache", False):
        history_cache = load_sofa_history_cache(args.sofa_cache_file, args.sofa_cache_ttl_hours)

    events = collect_sofa_events(
        api,
        days_ahead=days,
        include_live=include_live,
        include_finished=include_finished,
        include_doubles=include_doubles,
    )

    sys.stdout.write(f"\r  {grn('✓')} {cyn(str(len(events)))} eventos de tenis encontrados. "
                     f"Calculando predicciones...\n")
    sys.stdout.flush()

    if not events:
        print(ylw("  ⚠️  SofaScore no devolvió partidos relevantes ahora."))
        return

    all_matches = rows_from_sofa_events(api, events, args=args, history_cache=history_cache)
    if solo_top:
        all_matches = [m for m in all_matches if m["nivel"] in ("TOP", "BUENA")]
    if args and args.buscar:
        all_matches = filter_matches_by_player(all_matches, args.buscar)

    elapsed = round(time.time() - t0, 1)

    if args:
        if args.json_out:
            export_json(all_matches, args.json_out)
        if args.csv_out:
            export_csv(all_matches, args.csv_out)
        if not args.sofa_no_history and not args.sofa_no_cache:
            save_sofa_history_cache(args.sofa_cache_file, history_cache)

    print_stats(all_matches, api, elapsed, len({m["torneo"] for m in all_matches}))

    if not all_matches:
        if args and args.buscar:
            print_filtered_empty(args.buscar)
        else:
            print()
            box_top()
            box_row(ylw("  ⚠️  No quedaron partidos tras aplicar filtros."))
            box_bot()
        return

    for i, m in enumerate(all_matches):
        print_match(m, i)

    print()
    print(dim(f"  {len(all_matches)} partidos SofaScore · "
              f"Hora {CURRENT_TZ}: {datetime.now(CURRENT_TZ).strftime('%H:%M')}"))
    print()

def run(solo_top: bool = False, args=None):
    provider = getattr(args, "provider", "odds") if args else "odds"
    if provider == "sofa":
        return run_sofa(solo_top=solo_top, args=args)
    return run_odds(solo_top=solo_top, args=args)

# ══════════════════════════════════════════════════
#  ENTRADA
# ══════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="COFLAS PRO v3.0 — Predicciones de tenis en terminal"
    )
    parser.add_argument("--provider", choices=("odds", "sofa"), default="odds",
                        help="Fuente de datos: odds o sofa")
    parser.add_argument("--sofa", action="store_true",
                        help="Atajo para --provider sofa")
    parser.add_argument("--loop",  type=int, default=0,
                        help="Repetir cada N minutos (ej: --loop 30)")
    parser.add_argument("--top",   action="store_true",
                        help="Mostrar solo TOP PICKS y probables")
    parser.add_argument("--buscar", "--player", dest="buscar",
                        help="Filtrar partidos por nombre/apellido de jugador")
    parser.add_argument("--ayuda", action="store_true",
                        help="Mostrar ayuda")
    parser.add_argument("--max-workers", type=int, default=MAX_WORKERS,
                        help=f"Hilos paralelos (default {MAX_WORKERS})")
    parser.add_argument("--timeout", type=int, default=REQUEST_TIMEOUT,
                        help="Timeout por request en segundos")
    parser.add_argument("--api-base", default=API_BASE_DEFAULT,
                        help="Override de API base URL")
    parser.add_argument("--tz", default=DEFAULT_TZ,
                        help="Zona horaria para imprimir horas (ej: America/Bogota)")
    parser.add_argument("--json-out", help="Ruta para exportar JSON")
    parser.add_argument("--csv-out", help="Ruta para exportar CSV")
    parser.add_argument("--no-color", action="store_true", help="Desactivar ANSI")
    parser.add_argument("--width", type=int, default=W, help="Ancho de caja (40-120)")
    parser.add_argument("--debug", action="store_true", help="Log debug a stderr")
    parser.add_argument("--include-inactive", action="store_true",
                        help="Incluir torneos marcados como inactivos (futuros)")
    parser.add_argument("--force-all-tennis", action="store_true",
                        help="Tomar cualquier deporte cuyo título contenga 'tennis'")
    parser.add_argument("--regions", default=DEFAULT_REGIONS,
                        help="Regiones para cuotas (ej: us,eu,uk,au)")
    parser.add_argument("--scan-upcoming", action="store_true",
                        help="Usar endpoint de upcoming y filtrar solo tenis (cubre más)")
    parser.add_argument("--sofa-days", type=int, default=DEFAULT_SOFA_DAYS,
                        help="Dias hacia adelante en SofaScore, incluyendo hoy")
    parser.add_argument("--sofa-no-live", action="store_true",
                        help="No incluir partidos live en modo SofaScore")
    parser.add_argument("--sofa-include-doubles", action="store_true",
                        help="Incluir dobles en modo SofaScore")
    parser.add_argument("--sofa-include-finished", action="store_true",
                        help="Incluir partidos finalizados en modo SofaScore")
    parser.add_argument("--sofa-no-history", action="store_true",
                        help="Modo rapido de SofaScore sin historial por jugador")
    parser.add_argument("--sofa-no-cache", action="store_true",
                        help="No leer/escribir cache local de historial SofaScore")
    parser.add_argument("--sofa-cache-ttl-hours", type=int, default=DEFAULT_SOFA_CACHE_TTL_HOURS,
                        help="Horas de validez del cache local SofaScore")
    parser.add_argument("--sofa-cache-file", default=DEFAULT_SOFA_CACHE_FILE,
                        help="Ruta del cache local SofaScore")
    args = parser.parse_args()
    if args.sofa:
        args.provider = "sofa"

    if args.ayuda:
        print(__doc__)
        sys.exit(0)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    set_timezone(args.tz)
    set_width(args.width)
    global COLOR_ENABLED
    COLOR_ENABLED = not args.no_color

    if args.loop > 0:
        while True:
            try:
                run(solo_top=args.top, args=args)
            except KeyboardInterrupt:
                print(f"\n{dim('  Saliendo...')}")
                sys.exit(0)
            except Exception as e:
                print(red(f"  Error: {e}"))

            print(dim(f"  ⏳ Próxima actualización en {args.loop} min. Ctrl+C para salir.\n"))
            try:
                time.sleep(args.loop * 60)
            except KeyboardInterrupt:
                print(f"\n{dim('  Saliendo...')}")
                sys.exit(0)
    else:
        try:
            run(solo_top=args.top, args=args)
        except KeyboardInterrupt:
            print(f"\n{dim('  Saliendo...')}")
            sys.exit(0)

if __name__ == "__main__":
    main()
