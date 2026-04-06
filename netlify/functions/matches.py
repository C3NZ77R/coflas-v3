import json
import logging

from web_api import (
    build_request_args,
    fetch_odds_matches,
    fetch_sofa_matches,
    public_error_message,
)

logger = logging.getLogger("coflas.netlify")
logger.setLevel(logging.INFO)


def handler(event, context):
    params = event.get("queryStringParameters") or {}
    args = build_request_args(params)

    try:
        if args.provider == "odds":
            rows, stats = fetch_odds_matches(args)
        else:
            rows, stats = fetch_sofa_matches(args)
    except Exception as exc:
        logger.exception("Error generando partidos")
        message, code = public_error_message(exc, args.provider)
        body = {
            "ok": False,
            "error": message,
            "error_code": code,
            "provider": args.provider,
        }
        return {
            "statusCode": 500,
            "body": json.dumps(body),
            "headers": {"Content-Type": "application/json"},
        }

    body = {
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
    }
    return {
        "statusCode": 200,
        "body": json.dumps(body),
        "headers": {"Content-Type": "application/json"},
    }
