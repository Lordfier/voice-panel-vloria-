import json
import os
import uuid
from functools import wraps

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from discord_manager import manager

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

PANEL_PASSWORD = os.environ.get("PANEL_PASSWORD", "")
ACCOUNTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "accounts.json")


# ------------------------------------------------------------- storage -----
def load_accounts():
    if not os.path.exists(ACCOUNTS_FILE):
        return {}
    with open(ACCOUNTS_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_accounts(accounts):
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(accounts, f, indent=2)


# ----------------------------------------------------------------- auth ----
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("authed"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not PANEL_PASSWORD:
            error = "PANEL_PASSWORD is not set on the server yet."
        elif request.form.get("password") == PANEL_PASSWORD:
            session["authed"] = True
            return redirect(url_for("dashboard"))
        else:
            error = "Wrong password."
        return render_template("login.html", error=error)
    return render_template("login.html", error=None)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ------------------------------------------------------------ dashboard ----
@app.route("/")
@login_required
def dashboard():
    accounts = load_accounts()
    for acc_id, acc in accounts.items():
        manager.ensure_worker(acc_id, acc["token"], acc["label"])
    return render_template("dashboard.html", accounts=accounts)


@app.route("/api/status")
@login_required
def api_status():
    accounts = load_accounts()
    out = []
    for acc_id, acc in accounts.items():
        worker = manager.workers.get(acc_id)
        snap = worker.snapshot() if worker else {
            "id": acc_id, "label": acc["label"], "status": "offline",
            "status_detail": "", "user_tag": "", "in_voice_channel_id": None,
        }
        snap["guild_id"] = acc.get("guild_id", "")
        snap["saved_channel_id"] = acc.get("channel_id", "")
        out.append(snap)
    return jsonify(out)


@app.route("/api/accounts/add", methods=["POST"])
@login_required
def add_account():
    data = request.get_json(force=True)
    label = (data.get("label") or "").strip() or "Account"
    token = (data.get("token") or "").strip()
    guild_id = (data.get("guild_id") or "").strip()
    if not token or not guild_id:
        return jsonify({"ok": False, "error": "token and server id are required"}), 400

    accounts = load_accounts()
    acc_id = uuid.uuid4().hex[:8]
    accounts[acc_id] = {"label": label, "token": token, "guild_id": guild_id, "channel_id": ""}
    save_accounts(accounts)
    manager.ensure_worker(acc_id, token, label)
    return jsonify({"ok": True, "id": acc_id})


@app.route("/api/accounts/<acc_id>/delete", methods=["POST"])
@login_required
def delete_account(acc_id):
    accounts = load_accounts()
    accounts.pop(acc_id, None)
    save_accounts(accounts)
    manager.remove(acc_id)
    return jsonify({"ok": True})


@app.route("/api/accounts/<acc_id>/start", methods=["POST"])
@login_required
def start_account(acc_id):
    accounts = load_accounts()
    acc = accounts.get(acc_id)
    if not acc:
        return jsonify({"ok": False, "error": "unknown account"}), 404
    worker = manager.ensure_worker(acc_id, acc["token"], acc["label"])
    worker.start()
    return jsonify({"ok": True})


@app.route("/api/accounts/<acc_id>/stop", methods=["POST"])
@login_required
def stop_account(acc_id):
    worker = manager.workers.get(acc_id)
    if worker:
        worker.stop()
    return jsonify({"ok": True})


@app.route("/api/accounts/<acc_id>/channels")
@login_required
def list_channels(acc_id):
    accounts = load_accounts()
    acc = accounts.get(acc_id)
    worker = manager.workers.get(acc_id)
    if not acc or not worker:
        return jsonify({"ok": False, "error": "account not connected yet"}), 400
    channels = worker.list_voice_channels(int(acc["guild_id"]))
    if channels is None:
        return jsonify({"ok": False, "error": "not ready yet - wait for it to log in"}), 400
    return jsonify({"ok": True, "channels": channels})


@app.route("/api/accounts/<acc_id>/join", methods=["POST"])
@login_required
def join_channel(acc_id):
    data = request.get_json(force=True)
    channel_id = (data.get("channel_id") or "").strip()
    self_mute = bool(data.get("self_mute", True))
    self_deaf = bool(data.get("self_deaf", True))
    if not channel_id:
        return jsonify({"ok": False, "error": "no channel selected"}), 400

    accounts = load_accounts()
    acc = accounts.get(acc_id)
    worker = manager.workers.get(acc_id)
    if not acc or not worker:
        return jsonify({"ok": False, "error": "account not connected yet"}), 400

    ok, error = worker.join_voice(int(acc["guild_id"]), int(channel_id), self_mute, self_deaf)
    if ok:
        acc["channel_id"] = channel_id
        save_accounts(accounts)
    return jsonify({"ok": ok, "error": error})


@app.route("/api/accounts/<acc_id>/leave", methods=["POST"])
@login_required
def leave_channel(acc_id):
    worker = manager.workers.get(acc_id)
    if worker:
        worker.leave_voice()
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
