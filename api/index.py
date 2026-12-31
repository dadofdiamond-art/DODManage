"""Vercel serverless entrypoint exposing the Flask WSGI app."""

from __future__ import annotations

import os
import sys
import traceback

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from app import app  # noqa: E402, F401
except Exception as exc:  # pragma: no cover
    from flask import Flask, jsonify

    _err_trace = traceback.format_exc()
    app = Flask(__name__)

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def _startup_error(path: str):
        return (
            jsonify(
                {
                    "error": "Application failed to initialize.",
                    "detail": str(exc),
                    "traceback": _err_trace,
                }
            ),
            500,
        )
