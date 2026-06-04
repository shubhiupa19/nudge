"""
Flask local API server for Nudge UI.
Binds to 127.0.0.1 only — never exposed to the network.
"""
import logging
import subprocess
import threading
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

from nudge.core import Nudge
from nudge import config

UI_DIR = Path(__file__).parent / "ui"

app = Flask(__name__, static_folder=str(UI_DIR), static_url_path="/static")
app.config["JSONIFY_PRETTYPRINT_REGULAR"] = False

_nudge = Nudge()
_msg_cache: dict[int, object] = {}
_lock = threading.Lock()

# Suppress werkzeug request logs.
logging.getLogger("werkzeug").setLevel(logging.ERROR)


@app.route("/")
def index():
    return send_from_directory(UI_DIR, "index.html")


@app.route("/api/health")
def health():
    status = _nudge.check_health()
    return jsonify(
        {
            "db_accessible": status.db_accessible,
            "ollama_running": status.ollama_running,
            "model_available": status.model_available,
            "db_error": status.db_error,
            "ollama_error": status.ollama_error,
            "model_name": status.model_name,
        }
    )


@app.route("/api/messages")
def messages():
    msgs = _nudge.get_unanswered()
    with _lock:
        _msg_cache.clear()
        result = []
        for msg in msgs:
            _msg_cache[msg.message_rowid] = msg
            result.append(
                {
                    "rowid": msg.message_rowid,
                    "display_name": msg.display_name,
                    "message_text": msg.message_text,
                    "time_elapsed": msg.time_elapsed_str,
                    "handle_id": msg.handle_id,
                }
            )
    return jsonify(result)


@app.route("/api/replies", methods=["POST"])
def replies():
    data = request.get_json(silent=True) or {}
    rowid = data.get("rowid")
    with _lock:
        msg = _msg_cache.get(rowid)
    if msg is None:
        abort(404, "Message not found — refresh first")
    reply_set = _nudge.generate_replies(msg)
    return jsonify(
        {
            "quick": reply_set.quick,
            "normal": reply_set.normal,
            "engaged": reply_set.engaged,
        }
    )


@app.route("/api/copy", methods=["POST"])
def copy():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    subprocess.run(["pbcopy"], input=text.encode(), check=True)
    return jsonify({"ok": True})


@app.route("/api/config")
def get_config():
    return jsonify(
        {
            "poll_interval": config.POLL_INTERVAL_MINUTES,
            "reply_threshold": config.REPLY_THRESHOLD_MINUTES,
            "blocked_contacts": sorted(config.BLOCKED_CONTACTS),
            "include_group_chats": config.INCLUDE_GROUP_CHATS,
            "backend": config.BACKEND,
            "model_name": config.CLAUDE_MODEL if config.BACKEND == "claude" else config.MODEL,
            "max_age_hours": config.MAX_AGE_HOURS,
        }
    )


@app.route("/api/config", methods=["POST"])
def set_config():
    data = request.get_json(silent=True) or {}
    env_path = Path(__file__).parent.parent / ".env"
    try:
        from dotenv import set_key

        if "poll_interval" in data:
            val = str(int(data["poll_interval"]))
            set_key(str(env_path), "POLL_INTERVAL_MINUTES", val)
            config.POLL_INTERVAL_MINUTES = int(val)
        if "reply_threshold" in data:
            val = str(int(data["reply_threshold"]))
            set_key(str(env_path), "REPLY_THRESHOLD_MINUTES", val)
            config.REPLY_THRESHOLD_MINUTES = int(val)
        if "blocked_contacts" in data:
            contacts = [c.strip() for c in data["blocked_contacts"] if c.strip()]
            set_key(str(env_path), "BLOCKED_CONTACTS", ",".join(contacts))
            config.BLOCKED_CONTACTS = set(contacts)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    return jsonify({"ok": True})


def run_server(port: int = 5005) -> None:
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)
