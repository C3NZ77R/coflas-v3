#!/usr/bin/env python3
from __future__ import annotations

import logging
import os

from flask import Flask, jsonify, render_template, request

from web_api import (
    build_request_args,
    fetch_matches_payload,
    fetch_odds_matches,
    fetch_sofa_matches,
    public_error_message,
    to_bool,
    to_int,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)

app = Flask(__name__)


@app.get("/")
def index():
    return render_template(
        "index.html",
        defaults={
            "provider": "sofa",
            "days": 1,
            "top": True,
            "limit": 120,
        },
    )


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "service": "coflas-web"})


@app.get("/api/matches")
def matches():
    payload, status = fetch_matches_payload(request.args)
    return jsonify(payload), status


if __name__ == "__main__":
    host = os.getenv("COFLAS_WEB_HOST", "0.0.0.0")
    port = to_int(os.getenv("COFLAS_WEB_PORT"), 5000, 1, 65535)
    debug = to_bool(os.getenv("COFLAS_WEB_DEBUG"))
    app.run(host=host, port=port, debug=debug)
