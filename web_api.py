from __future__ import annotations

import logging
import threading
import time
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Mapping

import coflas

coflas.COLOR_ENABLED = False
coflas.set_timezone(coflas.DEFAULT_TZ)

LEVEL_ORDER = {"TOP": 0, "BUENA": 1, "POSIBLE": 2, "NEUTRO": 3, "RIESGO": 4}
STATUS_ORDER = {"inprogress": 0, "notstarted": 1, "finished": 2}


def to_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "si", "sí"}


def to_int(value, default: int, low: int | None = None, high: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    if low is not None:
        parsed = max(low, parsed)
    if high is not None:
        parsed = min(high, parsed)
    return parsed


def to_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def build_request_args(params: Mapping[str, str | None]) -> Namespace:
    provider = (params.get("provider") or "sofa").strip().lower()
    if provider not in {"sofa", "odds"}:
        provider = "sofa"

    live_only = to_bool(params.get("live_only"))
    future_only = to_bool(params.get("future_only"))
    if live_only and future_only:
        live_only = False
        future_only = False

    return Namespace(
        provider=provider,
        sort_by=(params.get("sort_by") or "quality").strip().lower() or "quality",
        top=to_bool(params.get("top"), True),
        buscar=(params.get("q") or "").strip(),
        max_workers=to_int(params.get("max_workers"), coflas.MAX_WORKERS, 1, 16),
        timeout=to_int(params.get("timeout"), coflas.REQUEST_TIMEOUT, 3, 30),
        api_base=(params.get("api_base") or coflas.API_BASE_DEFAULT).strip() or coflas.API_BASE_DEFAULT,
        regions=(params.get("regions") or coflas.DEFAULT_REGIONS).strip() or coflas.DEFAULT_REGIONS,
        include_inactive=to_bool(params.get("include_inactive")),
        force_all_tennis=to_bool(params.get("force_all_tennis")),
        scan_upcoming=to_bool(params.get("scan_upcoming")),
        sofa_days=to_int(params.get("days"), 1, 0, 7),
        sofa_no_live=future_only,
        sofa_include_doubles=to_bool(params.get("include_doubles")),
        sofa_include_finished=to_bool(params.get("include_finished")),
        sofa_no_history=to_bool(params.get("no_history")),
        sofa_no_cache=to_bool(params.get("no_cache")),
        sofa_cache_ttl_hours=to_int(
            params.get("cache_ttl_hours"),
            coflas.DEFAULT_SOFA_CACHE_TTL_HOURS,
            1,
            72,
        ),
        sofa_cache_file=(params.get("cache_file") or coflas.DEFAULT_SOFA_CACHE_FILE).strip()
        or coflas.DEFAULT_SOFA_CACHE_FILE,
        live_only=live_only,
        future_only=future_only,
        limit=to_int(params.get("limit"), 120, 10, 500),
    )


def filtered_rows(rows: list[dict], args: Namespace) -> list[dict]:
    filtered = rows
    if args.top:
        filtered = [row for row in filtered if row.get("nivel") in ("TOP", "BUENA")]
    if args.buscar:
        filtered = coflas.filter_matches_by_player(filtered, args.buscar)
    if args.live_only:
        filtered = [row for row in filtered if row.get("status_type") == "inprogress"]
    if args.future_only:
        filtered = [row for row in filtered if row.get("status_type") == "notstarted"]
    return filtered


def quality_score(row: dict) -> float:
    return max(
        to_float(row.get("winner_conf"), 0.0),
        to_float(row.get("prob_a"), 0.0),
        to_float(row.get("prob_b"), 0.0),
    )


def sort_rows(rows: list[dict], sort_by: str) -> list[dict]:
    sort_mode = sort_by if sort_by in {"quality", "ev_over", "prob_over", "winner_prob", "start_time"} else "quality"
    ordered = list(rows)

    if sort_mode == "start_time":
        ordered.sort(key=lambda row: (
            STATUS_ORDER.get(row.get("status_type"), 9),
            row.get("timestamp", ""),
            LEVEL_ORDER.get(row.get("nivel"), 9),
            -to_float(row.get("ev_over"), 0.0),
        ))
        return ordered

    if sort_mode == "ev_over":
        ordered.sort(key=lambda row: (
            -to_float(row.get("ev_over"), 0.0),
            LEVEL_ORDER.get(row.get("nivel"), 9),
            STATUS_ORDER.get(row.get("status_type"), 9),
            row.get("timestamp", ""),
        ))
        return ordered

    if sort_mode == "prob_over":
        ordered.sort(key=lambda row: (
            -to_float(row.get("prob_over"), 0.0),
            LEVEL_ORDER.get(row.get("nivel"), 9),
            STATUS_ORDER.get(row.get("status_type"), 9),
            row.get("timestamp", ""),
        ))
        return ordered

    if sort_mode == "winner_prob":
        ordered.sort(key=lambda row: (
            -max(to_float(row.get("prob_a"), 0.0), to_float(row.get("prob_b"), 0.0)),
            LEVEL_ORDER.get(row.get("nivel"), 9),
            STATUS_ORDER.get(row.get("status_type"), 9),
            row.get("timestamp", ""),
        ))
        return ordered

    ordered.sort(key=lambda row: (
        LEVEL_ORDER.get(row.get("nivel"), 9),
        STATUS_ORDER.get(row.get("status_type"), 9),
        -to_float(row.get("ev_over"), 0.0),
        -quality_score(row),
        row.get("timestamp", ""),
    ))
    return ordered


def compute_stats(
    filtered: list[dict],
    displayed: list[dict],
    provider: str,
    elapsed: float,
    source_total: int,
    api: coflas.API,
) -> dict:
    return {
        "provider": provider,
        "source_total": source_total,
        "total_filtered": len(filtered),
        "total_displayed": len(displayed),
        "tournaments": len({row["torneo"] for row in filtered}),
        "tournaments_displayed": len({row["torneo"] for row in displayed}),
        "top": sum(1 for row in filtered if row.get("nivel") == "TOP"),
        "buena": sum(1 for row in filtered if row.get("nivel") == "BUENA"),
        "posible": sum(1 for row in filtered if row.get("nivel") == "POSIBLE"),
        "riesgo": sum(1 for row in filtered if row.get("nivel") == "RIESGO"),
        "live": sum(1 for row in filtered if row.get("status_type") == "inprogress"),
        "future": sum(1 for row in filtered if row.get("status_type") == "notstarted"),
        "elapsed": round(elapsed, 2),
        "requests_used": api.used,
        "requests_remaining": api.remaining,
        "updated_at": datetime.now(coflas.CURRENT_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": str(coflas.CURRENT_TZ),
    }


def public_error_message(exc: Exception, provider: str) -> tuple[str, str]:
    detail = str(exc).strip()

    if provider == "odds" and "ODDS_API_KEY" in detail:
        return "The Odds API no está configurada todavía en el servidor.", "missing_odds_api_key"
    if "429" in detail or "quota" in detail.lower():
        return "El proveedor rechazó la consulta por límite de requests.", "rate_limit"
    if "timeout" in detail.lower():
        return "La consulta tardó demasiado. Intenta de nuevo en unos segundos.", "timeout"
    return "No se pudo generar el análisis con el proveedor seleccionado.", "analysis_error"


def fetch_matches_payload(params: Mapping[str, str | None]) -> tuple[dict, int]:
    args = build_request_args(params)

    try:
        if args.provider == "odds":
            rows, stats = fetch_odds_matches(args)
        else:
            rows, stats = fetch_sofa_matches(args)
    except Exception as exc:
        logging.exception("Error generando partidos")
        message, code = public_error_message(exc, args.provider)
        return {
            "ok": False,
            "error": message,
            "error_code": code,
            "provider": args.provider,
        }, 500

    return {
        "ok": True,
        "provider": args.provider,
        "filters": {
            "q": args.buscar,
            "top": args.top,
            "days": args.sofa_days,
            "sort_by": args.sort_by,
            "live_only": args.live_only,
            "future_only": args.future_only,
            "include_doubles": args.sofa_include_doubles,
            "no_history": args.sofa_no_history,
            "limit": args.limit,
        },
        "stats": stats,
        "matches": rows,
    }, 200


def fetch_sofa_matches(args: Namespace) -> tuple[list[dict], dict]:
    api = coflas.API(
        base_url=args.api_base,
        timeout=args.timeout,
        max_retries=4,
        exit_on_auth_error=False,
    )

    t0 = time.time()
    history_cache = {}
    if not args.sofa_no_history and not args.sofa_no_cache:
        history_cache = coflas.load_sofa_history_cache(args.sofa_cache_file, args.sofa_cache_ttl_hours)

    events = coflas.collect_sofa_events(
        api,
        days_ahead=args.sofa_days,
        include_live=not args.sofa_no_live,
        include_finished=args.sofa_include_finished,
        include_doubles=args.sofa_include_doubles,
    )

    rows = coflas.rows_from_sofa_events(
        api,
        events,
        args=args,
        history_cache=history_cache,
        show_progress=False,
    )
    if not args.sofa_no_history and not args.sofa_no_cache:
        coflas.save_sofa_history_cache(args.sofa_cache_file, history_cache)

    rows = sort_rows(rows, args.sort_by)
    filtered = filtered_rows(rows, args)
    displayed = filtered[: args.limit]
    stats = compute_stats(filtered, displayed, "sofa", time.time() - t0, len(rows), api)
    stats["events_found"] = len(events)
    return displayed, stats


def fetch_odds_matches(args: Namespace) -> tuple[list[dict], dict]:
    if not coflas.API_KEY or coflas.API_KEY == "TU_API_KEY_AQUI":
        raise RuntimeError("ODDS_API_KEY no está configurada en .env")

    api = coflas.API(
        base_url=args.api_base,
        timeout=args.timeout,
        max_retries=4,
        exit_on_auth_error=False,
    )

    t0 = time.time()
    regions = args.regions
    sports = []

    if args.scan_upcoming:
        events = api.odds_upcoming(regions=regions)
        by_sport: dict[str, list[dict]] = {}
        for event in events:
            sport_key = event.get("sport_key", "")
            if not sport_key:
                continue
            if not any(keyword in sport_key.lower() for keyword in coflas.TENNIS_KEYWORDS):
                continue
            by_sport.setdefault(sport_key, []).append(event)
        for key, event_rows in by_sport.items():
            title = event_rows[0].get("sport_title", key)
            sports.append({"key": key, "title": title, "events": event_rows, "active": True})
    else:
        sports = api.tennis_sports(
            include_inactive=args.include_inactive,
            force_all=args.force_all_tennis,
        )

    all_matches: list[dict] = []
    lock = threading.Lock()

    def worker(sport: dict):
        rows = coflas.fetch_tournament(api, sport, regions=regions)
        with lock:
            all_matches.extend(rows)

    with ThreadPoolExecutor(max_workers=args.max_workers) as pool:
        list(as_completed([pool.submit(worker, sport) for sport in sports]))

    for match in all_matches:
        cuota_a, cuota_b = match.get("cuota_a", 0.0), match.get("cuota_b", 0.0)
        if cuota_a and cuota_b:
            prob_a, prob_b = coflas.remove_vig(cuota_a, cuota_b)
            match["prob_a"] = round(prob_a * 100, 1)
            match["prob_b"] = round(prob_b * 100, 1)

    all_matches = sort_rows(all_matches, args.sort_by)
    filtered = filtered_rows(all_matches, args)
    displayed = filtered[: args.limit]
    stats = compute_stats(filtered, displayed, "odds", time.time() - t0, len(all_matches), api)
    stats["sports_found"] = len(sports)
    return displayed, stats
