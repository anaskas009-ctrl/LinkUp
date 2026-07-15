"""
run.py — LinkUp backend entry point.

Run:
    pip install -r requirements.txt
    python run.py

Serves the API on http://localhost:5000 by default (override with PORT=...).
"""
import os
from pathlib import Path

from flask import Flask, jsonify

from app.database import init_db
from app.routes.auth_routes import auth_bp
from app.routes.user_routes import user_bp
from app.routes.chat_routes import chat_bp
from app.routes.message_routes import msg_bp
from app.routes.media_routes import media_bp
from app.routes.stream_routes import stream_bp
from app.routes.admin_routes import admin_bp, report_bp

BASE_DIR = Path(__file__).parent

app = Flask(__name__)
app.config["UPLOAD_DIR"] = str(BASE_DIR / "uploads")
app.config["JSON_SORT_KEYS"] = False


# ---------------- CORS (dependency-free) ----------------
@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return response


@app.route("/api/<path:_any>", methods=["OPTIONS"])
def cors_preflight(_any):
    return "", 204


# ---------------- Blueprints ----------------
app.register_blueprint(auth_bp)
app.register_blueprint(user_bp)
app.register_blueprint(chat_bp)
app.register_blueprint(msg_bp)
app.register_blueprint(media_bp)
app.register_blueprint(stream_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(report_bp)


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "LinkUp API"})


@app.errorhandler(404)
def not_found(_e):
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Internal server error", "detail": str(e)}), 500


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    print(f"LinkUp backend starting -> http://localhost:{port}")
    print("(If port 5000 is already taken — common on macOS due to AirPlay")
    print(" Receiver — run instead: PORT=5001 python3 run.py)")
    app.run(host="0.0.0.0", port=port, debug=True, threaded=True)
