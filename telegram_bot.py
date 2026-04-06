#!/usr/bin/env python3
from __future__ import annotations

import html
import logging
import os
import shlex
import time
from typing import Iterable

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from web_api import fetch_matches_payload


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)

LOG = logging.getLogger("coflas-telegram")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
POLL_TIMEOUT = int(os.getenv("TELEGRAM_POLL_TIMEOUT", "50"))
DEFAULT_LIMIT = int(os.getenv("TELEGRAM_DEFAULT_LIMIT", "8"))
BASE_URL = f"https://api.telegram.org/bot{BOT_TOKEN}" if BOT_TOKEN else ""


def api_call(method: str, payload: dict | None = None, timeout: int = 60) -> dict:
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN en .env")

    response = requests.post(
        f"{BASE_URL}/{method}",
        json=payload or {},
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error en {method}: {data}")
    return data


def get_updates(offset: int | None) -> list[dict]:
    payload = {
        "timeout": POLL_TIMEOUT,
        "allowed_updates": ["message"],
    }
    if offset is not None:
        payload["offset"] = offset
    data = api_call("getUpdates", payload=payload, timeout=POLL_TIMEOUT + 10)
    return data.get("result", [])


def split_html_message(text: str, limit: int = 3500) -> list[str]:
    chunks: list[str] = []
    current = []
    current_len = 0

    for line in text.splitlines():
        extra = len(line) + (1 if current else 0)
        if current and current_len + extra > limit:
            chunks.append("\n".join(current))
            current = [line]
            current_len = len(line)
            continue
        current.append(line)
        current_len += extra

    if current:
        chunks.append("\n".join(current))
    return chunks or [text]


def send_message(chat_id: int, text: str) -> None:
    for chunk in split_html_message(text):
        api_call("sendMessage", {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        })


def set_bot_commands() -> None:
    commands = [
        {"command": "start", "description": "Resumen rapido y ayuda"},
        {"command": "ayuda", "description": "Ver comandos disponibles"},
        {"command": "sofa", "description": "Analisis SofaScore"},
        {"command": "odds", "description": "Analisis con cuotas"},
        {"command": "top", "description": "Solo picks TOP/BUENA"},
        {"command": "buscar", "description": "Buscar jugador"},
        {"command": "live", "description": "Solo partidos en vivo"},
        {"command": "future", "description": "Solo partidos futuros"},
        {"command": "run", "description": "Ejecutar flags tipo CLI"},
        {"command": "status", "description": "Estado del bot"},
    ]
    api_call("setMyCommands", {"commands": commands})


def command_help() -> str:
    return "\n".join([
        "<b>COFLAS PRO Telegram</b>",
        "",
        "Comandos rapidos:",
        "/sofa",
        "/sofa navone",
        "/odds",
        "/top",
        "/buscar navone",
        "/live",
        "/future",
        "/status",
        "",
        "Modo compatible con flags:",
        "/run --sofa --top --buscar navone",
        "/run --provider odds --top --scan-upcoming",
        "/run --sofa --sofa-days 0 --live-only --limit 5",
        "",
        "Notas:",
        "- Si escribes texto sin comando, lo tomo como /buscar en modo sofa.",
        "- En Telegram no aplican --loop, --json-out, --csv-out, --width ni --no-color.",
    ])


def parse_run_flags(raw_args: str) -> tuple[dict[str, str], list[str]]:
    params: dict[str, str] = {}
    ignored: list[str] = []
    tokens = shlex.split(raw_args)
    i = 0

    while i < len(tokens):
        token = tokens[i]

        def next_value(flag: str) -> str:
            nonlocal i
            if i + 1 >= len(tokens):
                raise ValueError(f"Falta valor para {flag}")
            i += 1
            return tokens[i]

        if token == "--provider":
            params["provider"] = next_value(token)
        elif token == "--sofa":
            params["provider"] = "sofa"
        elif token == "--top":
            params["top"] = "1"
        elif token in {"--buscar", "--player"}:
            params["q"] = next_value(token)
        elif token == "--max-workers":
            params["max_workers"] = next_value(token)
        elif token == "--timeout":
            params["timeout"] = next_value(token)
        elif token == "--api-base":
            params["api_base"] = next_value(token)
        elif token == "--regions":
            params["regions"] = next_value(token)
        elif token == "--scan-upcoming":
            params["scan_upcoming"] = "1"
        elif token == "--include-inactive":
            params["include_inactive"] = "1"
        elif token == "--force-all-tennis":
            params["force_all_tennis"] = "1"
        elif token == "--sofa-days":
            params["days"] = next_value(token)
        elif token == "--sofa-no-live":
            params["future_only"] = "1"
        elif token == "--sofa-include-doubles":
            params["include_doubles"] = "1"
        elif token == "--sofa-include-finished":
            params["include_finished"] = "1"
        elif token == "--sofa-no-history":
            params["no_history"] = "1"
        elif token == "--sofa-no-cache":
            params["no_cache"] = "1"
        elif token == "--sofa-cache-ttl-hours":
            params["cache_ttl_hours"] = next_value(token)
        elif token == "--sofa-cache-file":
            params["cache_file"] = next_value(token)
        elif token == "--sort-by":
            params["sort_by"] = next_value(token)
        elif token == "--live-only":
            params["live_only"] = "1"
        elif token == "--future-only":
            params["future_only"] = "1"
        elif token == "--limit":
            params["limit"] = next_value(token)
        elif token in {
            "--loop",
            "--json-out",
            "--csv-out",
            "--no-color",
            "--width",
            "--debug",
            "--tz",
            "--ayuda",
        }:
            ignored.append(token)
            if token in {"--loop", "--json-out", "--csv-out", "--width", "--tz"} and i + 1 < len(tokens):
                i += 1
        else:
            raise ValueError(f"Flag no soportado en Telegram: {token}")

        i += 1

    return params, ignored


def build_params_from_message(text: str) -> tuple[dict[str, str], list[str]]:
    text = (text or "").strip()
    if not text:
        return {"provider": "sofa", "top": "1", "days": "1", "limit": str(DEFAULT_LIMIT)}, []

    if not text.startswith("/"):
        return {
            "provider": "sofa",
            "top": "1",
            "days": "1",
            "q": text,
            "limit": str(DEFAULT_LIMIT),
        }, []

    parts = text.split(maxsplit=1)
    command = parts[0][1:].split("@", 1)[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if command in {"start", "ayuda", "help"}:
        return {"_meta": "help"}, []
    if command == "status":
        return {"_meta": "status"}, []
    if command == "run":
        params, ignored = parse_run_flags(arg)
        params.setdefault("provider", "odds")
        params.setdefault("top", "0")
        params.setdefault("limit", str(DEFAULT_LIMIT))
        return params, ignored
    if command == "sofa":
        params = {"provider": "sofa", "days": "1", "top": "1", "limit": str(DEFAULT_LIMIT)}
        if arg:
            params["q"] = arg
        return params, []
    if command == "odds":
        params = {"provider": "odds", "top": "1", "limit": str(DEFAULT_LIMIT)}
        if arg:
            params["q"] = arg
        return params, []
    if command == "top":
        params = {"provider": "sofa", "days": "1", "top": "1", "limit": str(DEFAULT_LIMIT)}
        if arg:
            params["q"] = arg
        return params, []
    if command == "buscar":
        if not arg:
            raise ValueError("Uso: /buscar apellido")
        return {
            "provider": "sofa",
            "days": "1",
            "top": "1",
            "q": arg,
            "limit": str(DEFAULT_LIMIT),
        }, []
    if command == "live":
        return {
            "provider": "sofa",
            "days": "0",
            "top": "1",
            "live_only": "1",
            "limit": str(DEFAULT_LIMIT),
        }, []
    if command == "future":
        return {
            "provider": "sofa",
            "days": "1",
            "top": "1",
            "future_only": "1",
            "limit": str(DEFAULT_LIMIT),
        }, []

    raise ValueError(f"Comando no reconocido: /{command}")


def winner_name(match: dict) -> str:
    prob_a = float(match.get("prob_a", 0.0) or 0.0)
    prob_b = float(match.get("prob_b", 0.0) or 0.0)
    return match.get("jugador_a", "") if prob_a >= prob_b else match.get("jugador_b", "")


def winner_prob(match: dict) -> float:
    return max(float(match.get("prob_a", 0.0) or 0.0), float(match.get("prob_b", 0.0) or 0.0))


def match_lines(match: dict, index: int) -> list[str]:
    status = match.get("status", "") or match.get("status_type", "")
    live_note = match.get("live_note", "")
    note = f" | {html.escape(live_note)}" if live_note and match.get("status_type") == "inprogress" else ""

    return [
        f"<b>{index}. {html.escape(match.get('jugador_a', ''))} vs {html.escape(match.get('jugador_b', ''))}</b>",
        f"{html.escape(match.get('torneo', ''))} | {html.escape(match.get('fecha', ''))} {html.escape(match.get('hora', ''))}",
        f"Ganador: <b>{html.escape(winner_name(match))}</b> ({winner_prob(match):.1f}%) | Nivel: <b>{html.escape(match.get('nivel', ''))}</b>",
        (
            f"Set 1 O/U 8.5: <b>{html.escape(match.get('pred_ou', ''))}</b> "
            f"({float(match.get('prob_over', 0.0) or 0.0):.1f}%) | Paridad: {float(match.get('paridad', 0.0) or 0.0):.1f}"
        ),
        f"Estado: {html.escape(status)}{note}",
    ]


def payload_to_message(payload: dict, ignored: Iterable[str]) -> str:
    if not payload.get("ok"):
        return "\n".join([
            "<b>COFLAS PRO</b>",
            html.escape(payload.get("error", "No se pudo generar el analisis.")),
        ])

    stats = payload["stats"]
    matches = payload["matches"]
    filters = payload["filters"]

    lines = [
        f"<b>COFLAS PRO | {html.escape(str(payload.get('provider', '')).upper())}</b>",
        (
            f"Actualizado: {html.escape(stats.get('updated_at', ''))} | "
            f"Mostrando: {stats.get('total_displayed', 0)}/{stats.get('total_filtered', 0)}"
        ),
        (
            f"TOP: {stats.get('top', 0)} | BUENA: {stats.get('buena', 0)} | "
            f"LIVE: {stats.get('live', 0)} | FUTURO: {stats.get('future', 0)}"
        ),
    ]

    filter_bits = []
    if filters.get("q"):
        filter_bits.append(f"q={filters['q']}")
    if filters.get("top"):
        filter_bits.append("top=1")
    if filters.get("live_only"):
        filter_bits.append("live_only=1")
    if filters.get("future_only"):
        filter_bits.append("future_only=1")
    if filters.get("include_doubles"):
        filter_bits.append("include_doubles=1")
    if filters.get("no_history"):
        filter_bits.append("no_history=1")
    if filters.get("days") is not None:
        filter_bits.append(f"days={filters['days']}")
    if filter_bits:
        lines.append("Filtros: " + html.escape(", ".join(str(bit) for bit in filter_bits)))

    ignored = list(ignored)
    if ignored:
        lines.append("Ignorado en Telegram: " + html.escape(", ".join(ignored)))

    if not matches:
        lines.append("")
        lines.append("No quedaron partidos con esos filtros.")
        return "\n".join(lines)

    for index, match in enumerate(matches, start=1):
        lines.append("")
        lines.extend(match_lines(match, index))

    return "\n".join(lines)


def process_message(message: dict) -> str:
    text = message.get("text", "") or ""
    params, ignored = build_params_from_message(text)

    meta = params.pop("_meta", "")
    if meta == "help":
        return command_help()
    if meta == "status":
        return "\n".join([
            "<b>COFLAS PRO</b>",
            "Bot operativo.",
            f"Limit por defecto: {DEFAULT_LIMIT}",
            f"Polling timeout: {POLL_TIMEOUT}s",
        ])

    payload, _status = fetch_matches_payload(params)
    return payload_to_message(payload, ignored)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN en .env")

    LOG.info("Registrando comandos de Telegram")
    set_bot_commands()
    LOG.info("Bot COFLAS Telegram activo")

    offset: int | None = None
    while True:
        try:
            updates = get_updates(offset)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message") or {}
                chat = message.get("chat") or {}
                chat_id = chat.get("id")
                if not chat_id:
                    continue
                try:
                    reply = process_message(message)
                except Exception as exc:
                    LOG.exception("Error procesando mensaje")
                    reply = (
                        "<b>COFLAS PRO</b>\n"
                        f"No pude procesar el mensaje.\n{html.escape(str(exc))}"
                    )
                send_message(chat_id, reply)
        except KeyboardInterrupt:
            raise
        except Exception:
            LOG.exception("Fallo en loop principal de Telegram")
            time.sleep(3)


if __name__ == "__main__":
    main()
