"""Vercel serverless entrypoint exposing the Flask WSGI app."""

from __future__ import annotations

import os
import sys
import traceback
from urllib.parse import parse_qsl, urlencode

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


class _VercelRewriteMiddleware:
    """Restore original PATH_INFO when Vercel rewrites /(.*) -> /api/index."""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path_info = environ.get("PATH_INFO", "")
        if path_info in ("/api/index", "/api/index.py"):
            raw_qs = environ.get("QUERY_STRING", "")
            pairs = parse_qsl(raw_qs, keep_blank_values=True)
            restored_path = None
            filtered_pairs = []
            for key, value in pairs:
                if key == "__vercel_path" and restored_path is None:
                    restored_path = value or "/"
                else:
                    filtered_pairs.append((key, value))
            if restored_path is not None and restored_path != "/$1":
                if not restored_path.startswith("/"):
                    restored_path = "/" + restored_path
                environ["PATH_INFO"] = restored_path
                environ["QUERY_STRING"] = urlencode(filtered_pairs)
            else:
                orig = (
                    environ.get("HTTP_X_VERCEL_ORIGINAL_URL")
                    or environ.get("REQUEST_URI")
                    or ""
                )
                if orig and not orig.startswith("/api/index"):
                    environ["PATH_INFO"] = orig.split("?", 1)[0] or "/"
        return self.wsgi_app(environ, start_response)


try:
    from app import app as _flask_app  # noqa: E402

    _flask_app.wsgi_app = _VercelRewriteMiddleware(_flask_app.wsgi_app)
    app = _flask_app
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
