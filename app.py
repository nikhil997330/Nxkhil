import os

import requests
from flask import Flask, Response, jsonify, request, send_from_directory

app = Flask(__name__, static_folder="static", template_folder="templates")

DEFAULT_BASE = os.environ.get("GLORY_API_URL", "https://akatsu-production.up.railway.app")
DEFAULT_KEY = os.environ.get("GLORY_API_KEY", "")

ALLOWED = {
    "launch": ("/api/v1/launch", "POST"),
    "cluster/launch": ("/api/v1/cluster/launch", "POST"),
    "cluster/status": ("/api/v1/cluster/status", "GET"),
    "cluster/stop": ("/api/v1/cluster/stop", "POST"),
    "info": ("/api/v1/info", "GET"),
    "stop": ("/api/v1/stop", "POST"),
}


@app.route("/")
def index():
    return send_from_directory(app.template_folder, "index.html")


@app.route("/api/<path:endpoint>", methods=["GET", "POST"])
def proxy(endpoint):
    if endpoint not in ALLOWED:
        return jsonify({"ok": False, "error": "Unknown endpoint"}), 404

    path, method = ALLOWED[endpoint]
    if request.method != method:
        return jsonify({"ok": False, "error": f"Use {method}"}), 405

    base = (request.headers.get("X-API-Base") or DEFAULT_BASE).strip().rstrip("/")
    key = (request.headers.get("X-API-Key") or DEFAULT_KEY).strip()

    if not base.startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": "API base URL must start with http:// or https://"}), 400

    headers = {"Accept": "application/json", "X-API-Key": key}
    data = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        data = request.get_data() or b"{}"

    try:
        upstream = requests.request(
            method, base + path, headers=headers, data=data, timeout=30
        )
    except requests.RequestException as exc:
        return jsonify({"ok": False, "error": f"Could not reach API: {exc}"}), 502

    try:
        payload = upstream.json()
    except ValueError:
        payload = {"ok": False, "error": upstream.text[:500] or "Empty reply from API"}

    return Response(
        __import__("json").dumps(payload),
        status=upstream.status_code,
        mimetype="application/json",
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
