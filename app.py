"""Flask HTTP API for the Sarvam appointment agent.

Run it with: python app.py

Routes:
  GET  /api/health             checks that DynamoDB is reachable
  GET  /api/available-slots    lists free one-hour slots for a date
  POST /api/book-appointment   saves one booking if that slot is still free
"""

import hmac
import logging
import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

import db
import slots

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def error_response(error_code, message, status, **extra):
    body = {"success": False, "error": error_code, "message": message}
    body.update(extra)
    return jsonify(body), status


def require_api_key():
    """If API_KEY is set in the environment, require header X-API-Key. If it is blank, local calls are open."""
    expected = os.getenv("API_KEY", "").strip()
    if not expected:
        return None
    provided = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided, expected):
        return error_response("unauthorized", "The API key is missing or incorrect.", 401)
    return None


def create_app():
    load_dotenv()
    app = Flask(__name__)
    # Keep Hindi and other letters readable in JSON responses.
    app.json.ensure_ascii = False
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024

    @app.get("/api/health")
    def health():
        denied = require_api_key()
        if denied:
            return denied
        try:
            info = db.check_connection()
        except db.DatabaseError as exc:
            return error_response(exc.error_code, exc.message, 503)
        if info["status"] != "ACTIVE":
            return error_response(
                "table_not_ready",
                "The table exists but is not ready yet. Wait a minute and try again.",
                503,
            )
        return jsonify(
            {
                "success": True,
                "table": info["table"],
                "region": info["region"],
                "status": info["status"],
                "message": "Connected to DynamoDB successfully",
            }
        )

    @app.get("/api/available-slots")
    def available_slots():
        denied = require_api_key()
        if denied:
            return denied

        date_value = request.args.get("date", "").strip()
        if not date_value:
            return error_response(
                "missing_fields",
                "Query parameter date is required. Use YYYY-MM-DD, for example 2026-12-02.",
                400,
                fields=["date"],
            )
        try:
            date_text, free = slots.get_available_slots(date_value)
        except slots.ValidationError as exc:
            return error_response(exc.error_code, exc.message, 400, **exc.extra)
        except db.DatabaseError as exc:
            return error_response(exc.error_code, exc.message, 503)

        if free:
            message = "Available slots retrieved successfully"
        else:
            message = "No appointment slots are available on this date."
        return jsonify(
            {
                "success": True,
                "date": date_text,
                "available_slots": free,
                "available_slots_text": ", ".join(free),
                "message": message,
            }
        )

    @app.post("/api/book-appointment")
    def book_appointment():
        denied = require_api_key()
        if denied:
            return denied

        payload = request.get_json(silent=True)
        try:
            result = slots.book(payload)
        except slots.ValidationError as exc:
            return error_response(exc.error_code, exc.message, 400, **exc.extra)
        except db.SlotAlreadyBooked as exc:
            return error_response(exc.error_code, exc.message, 409)
        except db.DatabaseError as exc:
            return error_response(exc.error_code, exc.message, 503)
        return jsonify(result)

    @app.errorhandler(404)
    def not_found(_exc):
        return error_response("not_found", "That address does not exist.", 404)

    @app.errorhandler(405)
    def method_not_allowed(_exc):
        return error_response("method_not_allowed", "That HTTP method is not allowed for this address.", 405)

    @app.errorhandler(413)
    def request_too_large(_exc):
        return error_response("request_too_large", "The request is too large.", 413)

    @app.errorhandler(Exception)
    def unexpected(exc):
        if isinstance(exc, HTTPException):
            return error_response("http_error", exc.description or "The request could not be completed.", exc.code)
        app.logger.exception("Unexpected server error")
        return error_response("server_error", "Something went wrong on the server. Please try again.", 500)

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5050"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    # 127.0.0.1 means only this computer can open the API until you use a tunnel such as ngrok.
    app.run(host="127.0.0.1", port=port, debug=debug)
