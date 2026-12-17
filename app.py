"""Hardik Glory website - templates + Glory API backend.

No bot code runs here. Every guild launch goes to the external Glory API
(configured from the admin panel or env GLORY_API_URL / GLORY_API_KEY).
"""

import asyncio
import hashlib
import json
import os
import secrets
import socket
import time
from datetime import datetime
from typing import Any, Optional, Tuple

import aiohttp
from aiohttp import web

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(CURRENT_DIR, "templates")
ASSETS_DIR = os.path.join(CURRENT_DIR, "assets")
DATA_DIR = (os.environ.get("DATA_DIR") or "").strip()
if not DATA_DIR:
    # Railway volume is mounted at /data; use it when present so data survives deploys.
    DATA_DIR = "/data" if os.path.isdir("/data") and os.access("/data", os.W_OK) else os.path.join(CURRENT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

ADMIN_USER = os.environ.get("ADMIN_USER", "Dhiraj997330")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "nikhil997330")
UNLIMITED_CREDITS = 999999999  # admin account never runs out of credits
COOKIE_NAME = "nxkhil_sid"

SESSIONS = {}       # sid -> {"username": ..., "is_admin": bool, "exp": ts}
LOGS = []
_LAST_SYNC = 0.0
           # [{"time","level","message"}]
PROGRESS = {"creating": False, "until": 0, "meta": {}}

DEFAULT_SETTINGS = {
    # engine fields shown in admin panel
    "max_concurrent_matches": 0,
    "match_idle_timeout": 22,
    "match_search_timeout": 45,
    "token_cache_ttl": 21600,
    # Glory API
    "glory_api_url": os.environ.get("GLORY_API_URL", "https://akatsu-production.up.railway.app"),
    "glory_api_key": os.environ.get("GLORY_API_KEY", ""),
    "glory_enabled": True,
    "glory_guest_prefix": "NXKHIL",
    "glory_bio_prefix": "",
    "glory_timer_minutes": 30,
    "reseller_api_enabled": True,
    # telegram (stored only)
    "telegram_token": "",
    "telegram_admins": "",
    "telegram_site_url": "",
    "telegram_enabled": True,
}

DEFAULT_FUND = {
    "credits": 4,
    "price": 50,
    "upi_id": "",
    "payee": "NXKHIL GLORY",
    "note": "",
    "credit_rate": 12.5,
    "min_amount": 1,
    "fampay_api": os.environ.get("FAMPAY_API_KEY", ""),
    "fampay_url": os.environ.get("FAMPAY_URL", "https://www.ownerpanel.shop/fampay_api.php"),
    "fampay_enabled": True,
    "fampay_gateway": "",
}

# OwnerPanel FamPay gateway. The live key ships with the app, and the admin
# can replace it in the panel (Admin -> Add Fund) or with FAMPAY_API_KEY.
DEFAULT_FAMPAY_URL = "https://www.ownerpanel.shop/fampay_api.php"
DEFAULT_FAMPAY_KEY = "FAMPAY_LIVE_6DD1DADEFA88E933C34600924247"


# ---------------------------------------------------------------- storage
def _path(name):
    return os.path.join(DATA_DIR, name)


def load_json(name, default):
    try:
        with open(_path(name), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(default, dict) and isinstance(data, dict):
            merged = dict(default)
            merged.update(data)
            return merged
        return data
    except Exception:
        return json.loads(json.dumps(default))


def save_json(name, data):
    tmp = _path(name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _path(name))


def log(msg, level="info"):
    LOGS.append({
        "time": datetime.now().strftime("%H:%M:%S"),
        "level": level,
        "message": str(msg),
    })
    del LOGS[:-300]


def settings():
    s = load_json("settings.json", dict(DEFAULT_SETTINGS))
    for k, v in DEFAULT_SETTINGS.items():
        s.setdefault(k, v)
    return s


def fund_settings():
    s = load_json("fund.json", dict(DEFAULT_FUND))
    for k, v in DEFAULT_FUND.items():
        s.setdefault(k, v)
    # One-time fix: old saved data had FamPay auto payment switched off or a stale key/url.
    if not s.get("fampay_restored_v2"):
        s["fampay_enabled"] = True
        s["fampay_api"] = DEFAULT_FAMPAY_KEY
        s["fampay_url"] = DEFAULT_FAMPAY_URL
        s["fampay_restored_v2"] = True
        s["fampay_restored"] = True
        save_json("fund.json", s)
    elif not s.get("fampay_restored"):
        s["fampay_enabled"] = True
        s["fampay_restored"] = True
        save_json("fund.json", s)
    return s


def load_users():
    users = load_json("users.json", {})
    if isinstance(users, dict):
        for name, u in users.items():
            if isinstance(u, dict) and not u.get("username"):
                u["username"] = name
    return users


def save_users(users):
    save_json("users.json", users)


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(8)
    digest = hashlib.sha256((salt + ":" + str(password)).encode()).hexdigest()
    return salt, digest


def check_password(user, password):
    if user.get("password_hash"):
        salt = user.get("salt", "")
        _, digest = hash_password(password, salt)
        return secrets.compare_digest(digest, user.get("password_hash", ""))
    # Old accounts from the previous app stored a plain sha256 password.
    old = str(user.get("password") or "")
    if old:
        return secrets.compare_digest(hashlib.sha256(str(password).encode()).hexdigest(), old)
    return False


def new_user(username, password, credits=0):
    salt, digest = hash_password(password)
    return {
        "username": username,
        "salt": salt,
        "password_hash": digest,
        "credits": int(credits),
        "created": time.time(),
        "guilds": [],
        "api_keys": [],
        "credit_rate": 0,
        "custom_rate": False,
    }


def public_user(u):
    return {
        "username": u["username"],
        "credits": u.get("credits", 0),
        "guilds": u.get("guilds", []),
        "rate": u.get("credit_rate") if u.get("custom_rate") else round(
            (float(fund_settings().get("credit_rate") or 0) or 1), 2),
        "credit_rate": u.get("credit_rate", 0),
        "custom_rate": bool(u.get("custom_rate")),
    }


# ---------------------------------------------------------------- auth helpers
def _session(request):
    sid = request.cookies.get(COOKIE_NAME)
    if not sid:
        return None
    sess = SESSIONS.get(sid)
    if not sess:
        return None
    if sess.get("exp", 0) < time.time():
        SESSIONS.pop(sid, None)
        return None
    return sess


def _current_user(request):
    sess = _session(request)
    if not sess:
        return None
    username = sess.get("username")
    if not username:
        return None
    users = load_users()
    return users.get(username)


def _is_admin(request):
    sess = _session(request)
    return bool(sess and sess.get("is_admin"))


def _ensure_admin_user():
    users = load_users()
    if "admin" not in users:
        users["admin"] = new_user("admin", secrets.token_hex(16), 0)
        save_users(users)
    return users["admin"]


def _json(data, status=200):
    return web.json_response(data, status=status)


def _error(msg, status=200):
    return web.json_response({"ok": False, "error": msg}, status=status)


def _user_response(request, user, is_admin=None):
    if is_admin is None:
        is_admin = _is_admin(request) or user.get("username") == "__admin__"
    return {
        "ok": True,
        "username": user["username"],
        "credits": user.get("credits", 0),
        "is_admin": bool(is_admin),
        "guilds": user.get("guilds", []),
    }


async def _body(request):
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# ---------------------------------------------------------------- pages
async def _page(name):
    path = os.path.join(TEMPLATES_DIR, name)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return web.Response(text=f.read(), content_type="text/html")
    return web.Response(text=f"<h1>{name} not found</h1>", content_type="text/html")


async def serve_login(request):
    return await _page("login.html")


async def serve_dashboard(request):
    return await _page("dashboard.html")


async def serve_index(request):
    return await _page("index.html")


async def serve_admin(request):
    return await _page("admin.html")


@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
        except Exception as exc:
            log(f"Server error: {exc}", "error")
            resp = _json({"ok": False, "error": f"Server error: {exc}"}, status=500)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


# ---------------------------------------------------------------- health
async def api_ping(request):
    s = settings()
    return _json({
        "pong": True,
        "app": "HARDIK GLORY WEBSITE",
        "version": "API",
        "commit": (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "").strip()[:7],
        "glory_api_configured": bool(s.get("glory_api_key")),
    })


# ---------------------------------------------------------------- auth
async def api_register(request):
    b = await _body(request)
    username = str(b.get("username", "")).strip().lower()
    password = str(b.get("password", ""))
    if len(username) < 3:
        return _error("Username must be at least 3 characters")
    if len(password) < 4:
        return _error("Password must be at least 4 characters")
    users = load_users()
    if username in users:
        return _error("Username already exists")
    users[username] = new_user(username, password, 0)
    save_users(users)
    log(f"New user registered: {username}")
    return _json({"ok": True})


async def api_login(request):
    b = await _body(request)
    username = str(b.get("username", "")).strip().lower()
    password = str(b.get("password", ""))
    # Admin can sign in from the main login page too.
    if username == str(ADMIN_USER).strip().lower() and password and secrets.compare_digest(password, ADMIN_PASSWORD):
        _ensure_admin_user()
        sid = secrets.token_urlsafe(24)
        SESSIONS[sid] = {"username": "admin", "is_admin": True, "admin_pw": True, "exp": time.time() + 2 * 24 * 3600}
        resp = _json({"ok": True, "is_admin": True})
        resp.set_cookie(COOKIE_NAME, sid, max_age=2 * 24 * 3600, httponly=True, samesite="Lax")
        log("Admin logged in from main page")
        return resp
    users = load_users()
    u = users.get(username)
    if not u or not check_password(u, password):
        return _error("Wrong username or password")
    sid = secrets.token_urlsafe(24)
    SESSIONS[sid] = {"username": username, "is_admin": False, "exp": time.time() + 7 * 24 * 3600}
    resp = _json({"ok": True})
    resp.set_cookie(COOKIE_NAME, sid, max_age=7 * 24 * 3600, httponly=True, samesite="Lax")
    log(f"User logged in: {username}")
    return resp


async def api_logout(request):
    sid = request.cookies.get(COOKIE_NAME)
    sess = SESSIONS.get(sid) if sid else None
    if sess and not sess.get("is_admin"):
        SESSIONS.pop(sid, None)
    elif sid and sess and sess.get("admin_pw"):
        SESSIONS.pop(sid, None)
    resp = _json({"ok": True})
    resp.del_cookie(COOKIE_NAME)
    return resp


async def api_me(request):
    sess = _session(request)
    if not sess:
        return _error("Not logged in")
    if sess.get("is_admin") and sess.get("admin_pw"):
        # admin master session (from admin panel login)
        admin_u = _ensure_admin_user()
        return _json({
            "ok": True,
            "username": "admin",
            "credits": UNLIMITED_CREDITS,
            "unlimited": True,
            "is_admin": True,
            "guilds": admin_u.get("guilds", []),
        })
    u = _current_user(request)
    if not u:
        return _error("Not logged in")
    return _json(_user_response(request, u))


# ---------------------------------------------------------------- glory API client
async def glory_request(method, endpoint, payload=None, base=None, key=None, timeout=60):
    s = settings()
    base = (base or s.get("glory_api_url") or "").strip().rstrip("/")
    key = (key or s.get("glory_api_key") or "").strip()
    if not base.startswith(("http://", "https://")):
        return 400, {"ok": False, "error": "Glory API URL is not set. Admin: open Admin Panel -> Glory API."}
    headers = {"Accept": "application/json"}
    if key:
        headers["X-API-Key"] = key
    data = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload or {}).encode()
    try:
        client_timeout = aiohttp.ClientTimeout(total=timeout)
        async with aiohttp.ClientSession(timeout=client_timeout) as sess:
            async with sess.request(method, base + endpoint, headers=headers, data=data, ssl=False) as r:
                text = await r.text()
                status = r.status
    except Exception as exc:
        return 502, {"ok": False, "error": f"Could not reach Glory API: {exc}"}
    try:
        return status, json.loads(text)
    except Exception:
        return status, {"ok": False, "error": text[:400] or f"Empty reply from API (HTTP {status})"}


GLORY_ENDPOINTS = {
    "launch": ("/api/v1/launch", "POST"),
    "cluster/launch": ("/api/v1/cluster/launch", "POST"),
    "cluster/status": ("/api/v1/cluster/status", "GET"),
    "cluster/stop": ("/api/v1/cluster/stop", "POST"),
    "info": ("/api/v1/info", "GET"),
    "stop": ("/api/v1/stop", "POST"),
}


async def api_glory_proxy(request):
    tail = request.match_info.get("tail", "").strip("/")
    if tail not in GLORY_ENDPOINTS:
        return _error("Unknown endpoint", status=404)
    path, method = GLORY_ENDPOINTS[tail]
    if request.method != method:
        return _error(f"Use {method}", status=405)
    base = request.headers.get("X-API-Base") or None
    key = request.headers.get("X-API-Key") or None
    payload = None
    if method == "POST":
        payload = await _body(request)
    status, data = await glory_request(method, path, payload, base=base, key=key)
    return _json(data, status=status)


# ---------------------------------------------------------------- launch
def _new_squad(user, guild_id, count, region):
    return {
        "group_id": f"{guild_id}",
        "clan_id": guild_id,
        "clan_name": f"Guild {guild_id}",
        "region": region,
        "count": count,
        "owner": user["username"],
        "created": time.time(),
        "source": "glory_api",
        "status": "running",
        "bots_live": [],
        "active_matches": 0,
        "matches_played": 0,
        "alive_bots": 0,
        "group_glory": 0,
        "group_gained_glory": 0,
    }


def _find_account_list(obj, depth=0):
    if depth > 2:
        return []
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj) and any(
                (x.get("uid") or x.get("account_id") or x.get("auth_uid")) for x in obj):
            return obj
        return []
    if isinstance(obj, dict):
        for key in ("accounts", "bots", "bot_accounts", "players", "members", "results", "data"):
            got = _find_account_list(obj.get(key), depth + 1)
            if got:
                return got
    return []


def _extract_bots(reply, region="IND"):
    """Turn the Glory API reply into the same bot list the website shows."""
    raw = _find_account_list(reply)
    out = []
    for a in raw:
        if not isinstance(a, dict):
            continue
        acc_id = str(a.get("account_id") or a.get("uid") or a.get("id") or "").strip()
        auth_uid = str(a.get("auth_uid") or a.get("uid") or acc_id).strip()
        if not acc_id and not auth_uid:
            continue
        try:
            level = int(a.get("level") or 1)
        except Exception:
            level = 1
        out.append({
            "uid": auth_uid or acc_id,
            "account_id": acc_id or auth_uid,
            "auth_uid": auth_uid or acc_id,
            "nickname": str(a.get("nickname") or a.get("name") or a.get("guest_name") or ""),
            "password": str(a.get("password") or a.get("pass") or ""),
            "token": str(a.get("token") or a.get("jwt") or ""),
            "level": level,
            "region": str(a.get("region") or region or "IND"),
            "status": "CONNECTING",
            "in_guild": False,
            "clan_glory": 0,
            "gained_glory": 0,
            "matches_played": 0,
            "active_matches": 0,
        })
    return out


def _bots_from_team(team, region="IND"):
    bots = []
    # accounts carry password/token/account_id. Key by account_id (bots_live uses account_id as uid).
    acc_by_uid = {}
    for a in (team.get("accounts") or []):
        if isinstance(a, dict):
            for key in ("uid", "account_id", "auth_uid"):
                v = a.get(key)
                if v is not None:
                    acc_by_uid[str(v)] = a
    # bots_live carries live status, in_guild, glory and match counts.
    live_list = team.get("bots_live") or team.get("bots") or []
    for b in live_list:
        if not isinstance(b, dict):
            continue
        auth_uid = str(b.get("auth_uid") or b.get("uid") or "").strip()
        acc_id = str(b.get("uid") or b.get("account_id") or "").strip()
        acc = acc_by_uid.get(acc_id, {}) if acc_id else {}
        if not acc and auth_uid:
            acc = acc_by_uid.get(auth_uid, {})
        if not auth_uid and not acc_id:
            continue
        try:
            level = int(b.get("level") or acc.get("level") or 1)
        except Exception:
            level = 1
        status = str(b.get("status") or "").strip()
        if not status:
            status = "ONLINE" if b.get("in_guild") else "CONNECTING"
        bots.append({
            "uid": auth_uid or acc_id,
            "account_id": acc_id or auth_uid,
            "auth_uid": auth_uid or acc_id,
            "nickname": str(b.get("nickname") or acc.get("nickname") or ""),
            "password": str(acc.get("password") or b.get("password") or ""),
            "token": str(acc.get("jwt_token") or acc.get("token") or b.get("token") or ""),
            "level": level,
            "region": str(team.get("region") or region or "IND"),
            "status": status,
            "in_guild": bool(b.get("in_guild")),
            "clan_glory": int(b.get("clan_glory") or b.get("weekly_glory") or b.get("total_glory") or 0),
            "gained_glory": int(b.get("gained_glory") or 0),
            "matches_played": int(b.get("matches_played") or 0),
            "active_matches": int(b.get("active_matches") or 0),
        })
    # fallback: if no bots_live, fall back to accounts
    if not bots:
        for a in (team.get("accounts") or []):
            if not isinstance(a, dict):
                continue
            auth_uid = str(a.get("uid") or a.get("account_id") or "").strip()
            acc_id = str(a.get("account_id") or a.get("uid") or "").strip()
            if not auth_uid and not acc_id:
                continue
            try:
                level = int(a.get("level") or 1)
            except Exception:
                level = 1
            bots.append({
                "uid": auth_uid or acc_id,
                "account_id": acc_id or auth_uid,
                "auth_uid": auth_uid or acc_id,
                "nickname": str(a.get("nickname") or ""),
                "password": str(a.get("password") or ""),
                "token": str(a.get("jwt_token") or a.get("token") or ""),
                "level": level,
                "region": str(team.get("region") or region or "IND"),
                "status": str(a.get("status") or "CONNECTING"),
                "in_guild": bool(a.get("in_guild")),
                "clan_glory": int(a.get("clan_glory") or a.get("weekly_glory") or 0),
                "gained_glory": int(a.get("gained_glory") or 0),
                "matches_played": int(a.get("matches_played") or 0),
                "active_matches": int(a.get("active_matches") or 0),
            })
    return bots


def _apply_info_to_squad(guild_id, info, region=""):
    """Save the same bots + guild data from Glory API /api/v1/info into squads/orders."""
    if not isinstance(info, dict) or not info.get("ok"):
        return None
    gid = str(guild_id)
    teams = [t for t in (info.get("teams") or [])
             if isinstance(t, dict) and str(t.get("clan_id") or t.get("group_id") or "") == gid]
    team = max(teams, key=lambda t: float(t.get("created_at") or 0)) if teams else None
    clan_info = {}
    if team and isinstance(team.get("clan_info"), dict):
        clan_info = team["clan_info"]
    if not clan_info:
        clans = ((info.get("stats") or {}).get("clans") or {})
        if isinstance(clans, dict) and isinstance(clans.get(gid), dict):
            clan_info = clans[gid]
    if not team and not clan_info:
        return None
    now = time.time()
    bots = _bots_from_team(team, region) if team else []

    squads = load_json("squads.json", [])
    sq = next((x for x in squads
               if gid in (str(x.get("group_id") or ""), str(x.get("clan_id") or ""))), None)
    if sq is not None:
        if bots:
            sq["bots_live"] = bots
            sq["alive_bots"] = int(team.get("alive_bots") if team and team.get("alive_bots") is not None else len(bots))
        if team:
            sq["group_id"] = str(team.get("group_id") or sq.get("group_id") or gid)
            sq["clan_name"] = str(team.get("clan_name") or clan_info.get("clan_name") or sq.get("clan_name") or f"Guild {gid}")
            sq["active_matches"] = int(team.get("active_matches") or 0)
            sq["matches_played"] = int(team.get("matches_played") or 0)
            sq["guild_members_matched"] = int(team.get("guild_members_matched") or 0)
        if clan_info:
            sq["clan_name"] = str(clan_info.get("clan_name") or sq.get("clan_name") or f"Guild {gid}")
            sq["level"] = int(clan_info.get("level") or sq.get("level") or 1)
            sq["member_count"] = int(clan_info.get("member_count") or sq.get("member_count") or 0)
            sq["total_glory"] = int(clan_info.get("total_glory") or 0)
            sq["weekly_glory"] = int(clan_info.get("weekly_glory") or 0)
            sq["group_glory"] = int(clan_info.get("total_glory") or 0)
            sq["group_gained_glory"] = int(clan_info.get("total_gained") or clan_info.get("bots_gained") or 0)
            sq["weekly_gained"] = int(clan_info.get("weekly_gained") or 0)
            md = clan_info.get("member_details") or {}
            for b in sq.get("bots_live") or []:
                m = md.get(str(b.get("account_id") or "")) or md.get(str(b.get("uid") or ""))
                if isinstance(m, dict):
                    b["clan_glory"] = int(m.get("weekly_glory") or m.get("total_glory") or b.get("clan_glory") or 0)
                    b["in_guild"] = True
        sq["status"] = "running"
        sq["updated_at"] = now
        save_json("squads.json", squads)

    if bots:
        api_orders = load_json("api_orders.json", [])
        if isinstance(api_orders, list):
            changed = False
            for o in reversed(api_orders):
                if isinstance(o, dict) and str(o.get("clan_id") or o.get("guild_id") or "") == gid:
                    o["bots"] = bots
                    if clan_info:
                        o["guild"] = _guild_public(gid, region)
                    changed = True
                    break
            if changed:
                save_json("api_orders.json", api_orders)
    return sq


async def _sync_guild_from_api(guild_id, region="", retries=1, delay=1.5):
    """Fetch Glory API info and merge its bots/guild data into local squads."""
    for attempt in range(max(1, retries)):
        status, info = await glory_request("GET", "/api/v1/info", timeout=30)
        sq = _apply_info_to_squad(guild_id, info, region)
        if sq is not None:
            return sq
        if attempt + 1 < retries:
            await asyncio.sleep(delay)
    return None


def _public_order(o):
    return {
        "id": o.get("id") or o.get("order_id"),
        "status": o.get("status") or "done",
        "region": o.get("region") or "",
        "clan_id": str(o.get("clan_id") or o.get("guild_id") or ""),
        "count": int(o.get("count") or 0),
        "credits": int(o.get("credits") or o.get("count") or 0),
        "created": o.get("created") or o.get("at") or 0,
        "finished": o.get("finished") or o.get("at") or 0,
        "error": o.get("error") or "",
        "source": o.get("source") or "",
        "bots": o.get("bots") or o.get("accounts") or [],
    }


def _guild_public(clan_id, region=""):
    """Guild glory block from the same squad data the website shows."""
    cid = str(clan_id or "").strip()
    squads = load_json("squads.json", [])
    sq = next((x for x in squads if str(x.get("clan_id") or x.get("group_id") or "") == cid), None) or {}
    return {
        "clan_id": cid,
        "clan_name": sq.get("clan_name") or (f"Guild {cid}" if cid else ""),
        "region": sq.get("region") or region or "",
        "level": int(sq.get("level") or 1),
        "member_count": int(sq.get("guild_members_matched") or sq.get("alive_bots") or 0),
        "total_glory": int(sq.get("group_glory") or 0),
        "weekly_glory": int(sq.get("weekly_glory") or 0),
        "total_gained": int(sq.get("group_gained_glory") or 0),
        "weekly_gained": int(sq.get("weekly_gained") or 0),
        "bots": int(sq.get("count") or 0),
        "alive_bots": int(sq.get("alive_bots") or 0),
        "active_matches": int(sq.get("active_matches") or 0),
        "matches_played": int(sq.get("matches_played") or 0),
        "updated_at": int(sq.get("updated_at") or sq.get("created") or 0),
    }


async def _launch_for_user(request, user, b, via_api_key=False):
    guild_id = str(b.get("guild_id") or b.get("clan_id") or "").strip()
    try:
        count = int(b.get("count", 4))
    except Exception:
        count = 4
    count = max(1, min(200, count))
    region = str(b.get("region") or "IND").upper()
    if not guild_id:
        return _error("Guild / Clan ID is required")

    s = settings()
    if not s.get("glory_enabled", True):
        return _error("Glory API launches are turned off by admin.")
    if not str(s.get("glory_api_key", "")).strip():
        return _error("Glory API key is not set. Admin: Home par Glory API Settings me key save karo.")

    users = load_users()
    u = users.get(user["username"])
    sess = _session(request) or {}
    admin_unlimited = bool(sess.get("is_admin") and (sess.get("admin_pw") or user["username"] == "admin"))
    if not u:
        if admin_unlimited:
            u = new_user(user["username"], secrets.token_hex(16), 0)
            users[u["username"]] = u
        else:
            return _error("User not found")
    if not admin_unlimited and u.get("credits", 0) < count:
        return _error(f"Insufficient credits (Need {count}, Have {u.get('credits', 0)})")

    payload = {
        "guild_id": guild_id,
        "count": count,
        "region": region,
        "bio_prefix": str(b.get("bio_prefix") or s.get("glory_bio_prefix") or "").strip() or None,
        "guest_prefix": str(b.get("guest_prefix") or s.get("glory_guest_prefix") or "NXKHIL").strip(),
        "timer_minutes": int(b.get("timer_minutes") or s.get("glory_timer_minutes") or 30),
    }
    payload = {k: v for k, v in payload.items() if v is not None}

    # Direct API launch first (no cluster/server node needed).
    # Fall back to cluster/launch only if the API server has no local accounts.
    status, data = await glory_request("POST", "/api/v1/launch", payload)
    if not isinstance(data, dict) or not data.get("ok") or status >= 400:
        msg = ""
        if isinstance(data, dict):
            msg = data.get("error") or data.get("message") or ""
        low = msg.lower()
        if status in (404, 405) or any(k in low for k in (
                "cluster", "node", "no enabled", "offline", "unreachable", "not found", "unknown endpoint")):
            c_status, c_data = await glory_request("POST", "/api/v1/cluster/launch", payload)
            if isinstance(c_data, dict) and c_data.get("ok") and c_status < 400:
                status, data = c_status, c_data
                msg = ""
            elif isinstance(c_data, dict):
                c_msg = c_data.get("error") or c_data.get("message") or ""
                if c_msg:
                    msg = c_msg
        if not isinstance(data, dict) or not data.get("ok") or status >= 400:
            msg = msg or f"Glory API error (HTTP {status})"
            log(f"Launch failed for guild {guild_id}: {msg}", "error")
            return _error(msg)

    # success -> take credits, save squad + history
    now = time.time()
    bots = _extract_bots(data, region)
    order_id = "ord_" + secrets.token_hex(5)
    order = {
        "id": order_id,
        "username": user["username"],
        "region": region,
        "clan_id": guild_id,
        "guild_id": guild_id,
        "count": count,
        "credits": count,
        "status": "done",
        "created": now,
        "finished": now,
        "error": "",
        "bots": bots,
        "guest_prefix": payload.get("guest_prefix"),
        "bio_prefix": payload.get("bio_prefix"),
        "source": "api" if via_api_key else "website",
    }

    users = load_users()
    u = users.get(user["username"]) or user
    if not admin_unlimited:
        u["credits"] = max(0, int(u.get("credits", 0)) - count)
    squad = _new_squad({"username": user["username"]}, guild_id, count, region)
    squad["clan_name"] = str(data.get("clan_name") or data.get("guild_name") or squad["clan_name"])
    squad["bots_live"] = bots
    squad["alive_bots"] = len(bots)
    squad["updated_at"] = now
    u.setdefault("guilds", []).append({
        "guild_id": guild_id,
        "clan_id": guild_id,
        "count": count,
        "region": region,
        "at": now,
    })
    users[u["username"]] = u
    save_users(users)

    squads = load_json("squads.json", [])
    squads = [sq for sq in squads if str(sq.get("group_id")) != str(guild_id)]
    squads.append(squad)
    save_json("squads.json", squads)

    if not bots:
        # Direct API launch does not list bots in its reply. Pull them from /api/v1/info.
        await _sync_guild_from_api(guild_id, region, retries=5, delay=1.5)
        squads = load_json("squads.json", [])
        sq2 = next((x for x in squads
                    if guild_id in (str(x.get("group_id") or ""), str(x.get("clan_id") or ""))), None)
        if sq2:
            squad = sq2
            bots = sq2.get("bots_live") or []
            order["bots"] = bots
            order["guild"] = _guild_public(guild_id, region)
            hist_bots = bots
        else:
            hist_bots = bots
    else:
        hist_bots = bots

    api_orders = load_json("api_orders.json", [])
    if not isinstance(api_orders, list):
        api_orders = []
    api_orders.append(order)
    save_json("api_orders.json", api_orders[-500:])

    hist = load_json("history.json", [])
    hist.append({
        "username": user["username"],
        "order_id": order_id,
        "guild_id": guild_id,
        "guild_name": squad["clan_name"],
        "count": count,
        "region": region,
        "at": now,
        "source": "glory_api",
        "status": "done",
        "bots": hist_bots,
        "reply": data,
    })
    del hist[:-2000]
    save_json("history.json", hist)

    PROGRESS["until"] = time.time() + 2.5
    PROGRESS["meta"] = {
        "total": count,
        "done": count,
        "join": {"total": count, "in_guild": 0, "processed": count},
        "server_reply": data.get("message") or "Launch sent to Glory API",
        "routed_to": data.get("routed_to"),
        "bots": hist_bots,
    }
    log(f"Launch sent: guild {guild_id}, {count} bots, region {region} (user {user['username']}) order {order_id}")
    return _json({
        "ok": True,
        "message": data.get("message") or "Launch sent",
        "credits_left": UNLIMITED_CREDITS if admin_unlimited else u["credits"],
        "unlimited": admin_unlimited,
        "order": _public_order(order),
        "guild": _guild_public(guild_id, region),
        "poll": "/api/v1/orders/" + order_id,
        "api_reply": data,
    })


async def api_start_guild(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in")
    b = await _body(request)
    return await _launch_for_user(request, user, b)


# ---------------------------------------------------------------- user data APIs
async def api_stats(request):
    sess = _session(request)
    is_admin = bool(sess and sess.get("is_admin"))
    user = _current_user(request)
    users = load_users()
    if user:
        my = user["username"]
    else:
        my = None
    global _LAST_SYNC
    squads = load_json("squads.json", [])
    if squads and time.time() - _LAST_SYNC > 8:
        _LAST_SYNC = time.time()
        for s in squads:
            gid = str(s.get("clan_id") or s.get("group_id") or "").split("_")[0]
            if gid:
                await _sync_guild_from_api(gid, s.get("region") or "")
        squads = load_json("squads.json", [])
    if my and not is_admin:
        squads = [s for s in squads if s.get("owner") == my]
    total_bots = sum(int(s.get("count", 0) or 0) for s in squads)
    return _json({
        "ok": True,
        "accounts": [],
        "logs": LOGS[-80:],
        "squads": squads,
        "online_bots": 0,
        "total_bots": total_bots,
        "active_matches": 0,
        "total_glory": 0,
        "is_admin": is_admin,
    })


async def api_progress(request):
    creating = time.time() < PROGRESS.get("until", 0)
    return _json({
        "ok": True,
        "creating": creating,
        "create_meta": PROGRESS.get("meta") or {},
    })


async def api_teams(request):
    sess = _session(request)
    if not sess:
        return _error("Not logged in", status=401)
    is_admin = bool(sess.get("is_admin"))
    user = _current_user(request)
    global _LAST_SYNC
    squads = load_json("squads.json", [])
    if squads and time.time() - _LAST_SYNC > 8:
        _LAST_SYNC = time.time()
        for s in squads:
            gid = str(s.get("clan_id") or s.get("group_id") or "").split("_")[0]
            if gid:
                await _sync_guild_from_api(gid, s.get("region") or "")
        squads = load_json("squads.json", [])
    if not is_admin and user:
        own_ids = {str(g.get("guild_id") or g.get("clan_id")) for g in user.get("guilds", [])}
        squads = [s for s in squads if s.get("owner") == user["username"] or str(s.get("clan_id")) in own_ids]
    return _json({"ok": True, "teams": squads})


async def api_team_action(request):
    b = await _body(request)
    gid = str(b.get("group_id") or b.get("clan_id") or b.get("guild_id") or "")
    action = str(b.get("action") or "")
    squads = load_json("squads.json", [])
    if action == "restart":
        PROGRESS["until"] = time.time() + 1.5
        log(f"Squad {gid} restart requested")
    log(f"Squad {gid} action: {action}")
    return _json({"ok": True, "squads": squads})


async def api_team_delete(request):
    b = await _body(request)
    gid = str(b.get("group_id") or b.get("clan_id") or b.get("guild_id") or "")
    squads = [s for s in load_json("squads.json", []) if str(s.get("group_id")) != gid and str(s.get("clan_id")) != gid]
    save_json("squads.json", squads)
    log(f"Squad {gid} deleted")
    return _json({"ok": True})


async def api_clan_info(request):
    return _json({
        "ok": True,
        "info": {
            "clan_name": "",
            "level": 1,
            "total_glory": 0,
            "weekly_glory": 0,
            "members": 0,
            "slogan": "",
        },
    })


async def api_clan_reset_baseline(request):
    return _json({"ok": True})


async def api_logs_clear(request):
    LOGS.clear()
    return _json({"ok": True})


async def api_notices(request):
    notices = load_json("notices.json", [])
    active = [n for n in notices if n.get("active", True)]
    return _json({"ok": True, "notices": active})


async def api_redeem(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in")
    b = await _body(request)
    code = str(b.get("code", "")).strip().upper()
    if not code:
        return _error("Enter code")
    coupons = load_json("coupons.json", {})
    c = coupons.get(code)
    if not c:
        return _error("Invalid coupon code")
    if c.get("used_by"):
        return _error("This coupon is already used")
    users = load_users()
    u = users.get(user["username"])
    credits = int(c.get("credits", 0) or 0)
    u["credits"] = int(u.get("credits", 0)) + credits
    users[u["username"]] = u
    save_users(users)
    c["used_by"] = user["username"]
    c["used_at"] = time.time()
    coupons[code] = c
    save_json("coupons.json", coupons)
    log(f"Coupon {code} redeemed by {user['username']} (+{credits})")
    return _json({"ok": True, "credits_added": credits, "new_balance": u["credits"]})


async def api_user_history(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in")
    hist = load_json("history.json", [])
    mine = [h for h in hist if h.get("username") == user["username"]]
    mine.sort(key=lambda h: h.get("at", 0), reverse=True)
    return _json({"ok": True, "history": mine[:100]})


async def api_change_password(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in")
    b = await _body(request)
    old = str(b.get("old_password", ""))
    new = str(b.get("new_password", ""))
    if len(new) < 4:
        return _error("New password must be at least 4 characters")
    if not check_password(user, old):
        return _error("Old password is wrong")
    users = load_users()
    u = users[user["username"]]
    salt, digest = hash_password(new)
    u["salt"] = salt
    u["password_hash"] = digest
    users[u["username"]] = u
    save_users(users)
    return _json({"ok": True})


# ---------------------------------------------------------------- user API keys (reseller)
def _all_api_key_records():
    users = load_users()
    out = []
    for uname, u in users.items():
        for k in u.get("api_keys", []):
            k2 = dict(k)
            k2["username"] = uname
            k2["full_key"] = k.get("key", "")
            out.append(k2)
    return out


async def api_user_api_keys(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in", status=401)
    users = load_users()
    u = users.get(user["username"])
    if request.method == "POST":
        b = await _body(request)
        label = str(b.get("label") or "API key").strip()[:40] or "API key"
        key = "hg_" + secrets.token_hex(16)
        u.setdefault("api_keys", []).append({
            "key": key,
            "label": label,
            "created": time.time(),
            "active": True,
            "calls": 0,
        })
        users[u["username"]] = u
        save_users(users)
        return _json({"ok": True, "key": key})
    return _json({"ok": True, "keys": u.get("api_keys", [])})


async def api_user_api_key_delete(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in", status=401)
    b = await _body(request)
    key = str(b.get("key") or "")
    users = load_users()
    u = users.get(user["username"])
    u["api_keys"] = [k for k in u.get("api_keys", []) if k.get("key") != key]
    users[u["username"]] = u
    save_users(users)
    return _json({"ok": True})


# ---------------------------------------------------------------- fund (UPI / FamPay auto)
_FP_LOCK = asyncio.Lock()


def _fund_rate(st):
    """Rupees for 1 credit. Falls back to price / credits of the old plan."""
    try:
        rate = float(st.get("credit_rate") or 0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate <= 0:
        try:
            rate = float(st.get("price") or 50) / max(1.0, float(st.get("credits") or 4))
        except (TypeError, ValueError):
            rate = 12.5
    return round(rate, 2) if rate > 0 else 12.5


def _fund_min_amount(st):
    try:
        return max(1, int(float(st.get("min_amount") or 1)))
    except (TypeError, ValueError):
        return 1


def _user_rate(user, st):
    """Rupees for 1 credit for one user (admin can set a lower price)."""
    try:
        rate = float((user or {}).get("credit_rate") or 0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate > 0 and (user or {}).get("custom_rate"):
        return round(rate, 2)
    if rate > 0:
        return round(rate, 2)
    return _fund_rate(st)


def _fund_credits_for(amount, st, user=None):
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return 0.0
    if amount <= 0:
        return 0.0
    return max(0.01, round(amount / _user_rate(user, st), 2))


def _fampay_config():
    st = fund_settings()
    key = (str(st.get("fampay_api") or "").strip()
           or os.environ.get("FAMPAY_API_KEY", "").strip() or DEFAULT_FAMPAY_KEY)
    base = (str(st.get("fampay_url") or "").strip()
            or os.environ.get("FAMPAY_URL", "").strip() or DEFAULT_FAMPAY_URL)
    return key, base


def _fampay_on(st):
    if not bool(st.get("fampay_enabled", True)):
        return False
    return bool(_fampay_config()[0])


async def _fampay_call(params):
    key, url = _fampay_config()
    payload = dict(params or {})
    payload["api_key"] = key
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    }
    try:
        connector = aiohttp.TCPConnector(family=socket.AF_INET)
        async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
            async with session.post(url, data=payload, timeout=aiohttp.ClientTimeout(total=25)) as resp:
                text = await resp.text()
                try:
                    data = json.loads(text) if text else {}
                except Exception:
                    data = {"raw_text": text[:300]}
                return resp.status, data
    except asyncio.TimeoutError:
        return 408, {"ok": False, "status": "error", "message": "FamPay request timed out."}
    except Exception as exc:
        return 0, {"ok": False, "status": "error", "message": f"FamPay connection error: {exc}"}


def _fampay_error_message(data, http_status):
    if isinstance(data, dict):
        msg = data.get("message") or data.get("error")
        if msg:
            return str(msg)
    if http_status == 401:
        return "FamPay rejected the API key (HTTP 401). Set the key in Admin -> Add Fund."
    if http_status == 404:
        return "FamPay endpoint was not found (HTTP 404). Check the FamPay URL."
    return f"FamPay HTTP {http_status}."


def _fampay_state(data):
    """Payment state of a FamPay verify_order reply."""
    if not isinstance(data, dict):
        return ""
    nested = data.get("data") if isinstance(data.get("data"), dict) else {}
    raw = str(nested.get("payment_status") or nested.get("status") or "").strip().lower()
    if not raw:
        raw = str(data.get("payment_status") or data.get("status") or "").strip().lower()
    return raw


async def _fampay_create_order(amount, order_id):
    key, _url = _fampay_config()
    if not key:
        return {"status": "error", "message": "FamPay key is not set."}
    payload = {
        "action": "create_order",
        "amount": amount,
        "order_id": order_id,
        "customer_id": str(order_id),
    }
    http_status, data = await _fampay_call(payload)
    if http_status < 200 or http_status >= 300 or not isinstance(data, dict):
        return {"status": "error", "message": _fampay_error_message(data, http_status)}
    if data.get("ok") is False or _fampay_state(data) in {"error", "failed"}:
        return {"status": "error", "message": _fampay_error_message(data, http_status)}
    payment_url = str(data.get("payment_url") or data.get("upi_link") or "").strip()
    qr_url = str(data.get("qr_url") or data.get("qr_backup_url") or data.get("self_qr_url") or "").strip()
    if not payment_url and not qr_url:
        return {"status": "error", "message": "FamPay did not return a payment link."}
    return {
        "status": "success",
        "order_id": str(data.get("order_id") or order_id),
        "checkout_url": payment_url,
        "qr_url": qr_url,
        "upi_intent": str(data.get("upi_intent") or "").strip(),
        "payable_amount": data.get("pay_amount") or data.get("amount") or amount,
    }


async def _fampay_check_order(order_id):
    """Server-side FamPay status check (the only source of truth)."""
    order_id = str(order_id or "").strip()
    if not order_id:
        return {"status": "error", "message": "Order id is missing."}
    http_status, data = await _fampay_call({"action": "verify_order", "order_id": order_id, "force": "1"})
    if http_status < 200 or http_status >= 300 or not isinstance(data, dict):
        return {"status": "error", "message": _fampay_error_message(data, http_status)}
    state = _fampay_state(data)
    nested = data.get("data") if isinstance(data.get("data"), dict) else data
    if data.get("paid") is True or (state in {"success", "paid", "completed", "confirmed", "successful"}
                                    and data.get("ok") is not False):
        return {"status": "success", "data": nested, "raw": data}
    if state in {"pending", "processing", "initiated", "created", "awaiting_payment", "waiting"}:
        return {"status": "pending", "data": nested, "raw": data}
    if state in {"expired", "failed", "cancelled", "canceled", "error", "not_found"}:
        return {"status": "expired" if state == "expired" else "failed", "message": data.get("message", state), "raw": data}
    return {"status": "pending", "message": data.get("message", "Payment is not confirmed yet."), "raw": data}


def _auto_gateway(st=None):
    """The one automatic gateway: FamPay (OwnerPanel)."""
    st = st or fund_settings()
    return "fampay" if _fampay_on(st) else ""


def _fund_grant_credits(username, credits):
    users = load_users()
    if username not in users:
        return None
    balance = round(float(users[username].get("credits", 0) or 0) + float(credits or 0), 2)
    users[username]["credits"] = balance
    users[username]["credits"] = int(balance) if float(balance).is_integer() else balance
    save_users(users)
    return balance


async def create_fund_order(username, amount, gateway=""):
    """Make one automatic UPI order. No UTR is needed."""
    st = fund_settings()
    users = load_users()
    user = users.get(username) or {}
    try:
        amount = int(float(amount))
    except (TypeError, ValueError):
        return {"ok": False, "error": "Enter a correct amount"}
    min_amt = _fund_min_amount(st)
    if amount < min_amt:
        return {"ok": False, "error": f"Minimum deposit is Rs {min_amt}"}
    wanted = str(gateway or "").strip().lower()
    if wanted not in ("fampay",):
        wanted = _auto_gateway(st)
    if not wanted or not _fampay_on(st):
        return {"ok": False, "error": "FamPay payment is off. Contact admin."}
    gateway = wanted
    credits = _fund_credits_for(amount, st, user)
    order_id = f"FP{int(time.time())}{secrets.token_hex(3).upper()}"
    res = await _fampay_create_order(amount, order_id)
    if res.get("status") != "success":
        log(f"[FUND] {gateway} order failed for {username}: {res.get('message')}", "error")
        return {"ok": False, "error": res.get("message") or "Payment order failed"}
    order = {
        "order_id": str(order_id or res.get("order_id")),
        "username": username,
        "credits": credits,
        "amount": amount,
        "status": "pending",
        "gateway": gateway,
        "qr_url": res.get("qr_url") or "",
        "checkout_url": res.get("checkout_url") or "",
        "upi_intent": res.get("upi_intent") or "",
        "created": time.time(),
    }
    async with _FP_LOCK:
        orders = load_json("fg_orders.json", [])
        if not isinstance(orders, list):
            orders = []
        orders.insert(0, order)
        save_json("fg_orders.json", orders[:500])
    log(f"[FUND] {gateway} order {order['order_id']} for {username}: {credits} credits = Rs {amount}")
    return {
        "ok": True,
        "order_id": order["order_id"],
        "gateway": gateway,
        "checkout_url": order["checkout_url"],
        "qr_url": order["qr_url"],
        "upi_intent": order["upi_intent"],
        "amount": amount,
        "credits": credits,
    }


async def check_fund_order(order_id, username=""):
    """Check one order on the FamPay server and add credits when it is paid."""
    order_id = str(order_id or "").strip()
    orders = load_json("fg_orders.json", [])
    if not isinstance(orders, list):
        orders = []
    order = next((o for o in orders if str(o.get("order_id")) == order_id), None)
    if not order:
        return {"ok": False, "error": "Order not found"}
    if username and order.get("username") != username:
        return {"ok": False, "error": "This order is not yours"}
    uname = str(order.get("username") or "")
    if order.get("status") == "paid":
        users = load_users()
        return {"ok": True, "status": "paid", "credits": order.get("credits"),
                "balance": round(float((users.get(uname) or {}).get("credits", 0) or 0), 2)}
    if order.get("status") in ("expired", "failed"):
        return {"ok": True, "status": order.get("status")}
    if time.time() - float(order.get("created") or 0) > 1800:
        async with _FP_LOCK:
            orders = load_json("fg_orders.json", [])
            cur = next((o for o in orders if str(o.get("order_id")) == order_id), None)
            if cur and cur.get("status") == "pending":
                cur["status"] = "expired"
                save_json("fg_orders.json", orders)
        return {"ok": True, "status": "expired"}
    res = await _fampay_check_order(order_id)
    status = res.get("status")
    if status == "success":
        async with _FP_LOCK:
            orders = load_json("fg_orders.json", [])
            cur = next((o for o in orders if str(o.get("order_id")) == order_id), None)
            if cur is None:
                return {"ok": False, "error": "Order not found"}
            if cur.get("status") == "paid":
                users = load_users()
                return {"ok": True, "status": "paid", "credits": cur.get("credits"),
                        "balance": round(float((users.get(uname) or {}).get("credits", 0) or 0), 2)}
            if cur.get("status") != "pending":
                return {"ok": True, "status": cur.get("status")}
            add = float(cur.get("credits") or 0)
            balance = _fund_grant_credits(uname, add)
            if balance is None:
                return {"ok": False, "error": "User not found"}
            cur["status"] = "paid"
            cur["paid_at"] = time.time()
            paid_data = res.get("data") or {}
            cur["utr"] = str(paid_data.get("utr") or paid_data.get("transaction_id") or paid_data.get("txn_id") or "")
            save_json("fg_orders.json", orders)
        log(f"[FUND] FamPay paid {order_id}: +{add} credits for {uname}")
        return {"ok": True, "status": "paid", "credits": add, "balance": balance, "username": uname}
    if status in ("expired", "failed"):
        async with _FP_LOCK:
            orders = load_json("fg_orders.json", [])
            cur = next((o for o in orders if str(o.get("order_id")) == order_id), None)
            if cur and cur.get("status") == "pending":
                cur["status"] = status
                save_json("fg_orders.json", orders)
        return {"ok": True, "status": status}
    if status == "error":
        return {"ok": False, "error": res.get("message") or "Payment check failed", "status": "pending"}
    return {"ok": True, "status": "pending"}


async def api_fund_info(request):
    user = _current_user(request)
    f = fund_settings()
    bal = user.get("credits", 0) if user else 0
    reqs = load_json("fund_requests.json", [])
    mine = [r for r in reqs if user and r.get("username") == user["username"]]
    mine.sort(key=lambda r: r.get("at", 0), reverse=True)
    orders = load_json("fg_orders.json", [])
    if not isinstance(orders, list):
        orders = []
    my_orders = [o for o in orders if user and o.get("username") == user["username"]]
    my_orders.sort(key=lambda o: o.get("created", 0), reverse=True)
    rate = _user_rate(user, f)
    return _json({
        "ok": True,
        "settings": {
            "credits": f.get("credits"),
            "price": f.get("price"),
            "upi_id": f.get("upi_id"),
            "payee": f.get("payee"),
            "note": f.get("note"),
        },
        "credit_rate": rate,
        "min_amount": _fund_min_amount(f),
        "balance": bal,
        "fampay": {"enabled": bool(f.get("fampay_enabled", True)), "ready": _fampay_on(f)},
        "gateways": [{"name": "fampay", "label": "FamPay", "ready": _fampay_on(f)}],
        "orders": my_orders[:10],
        "history": mine[:30],
        "requests": mine[:20],
    })


async def api_fund_request(request):
    user = _current_user(request)
    if not user:
        return _error("Not logged in")
    b = await _body(request)
    utr = str(b.get("utr") or b.get("txn_id") or "").strip()
    try:
        amount = int(b.get("amount", 0) or 0)
    except Exception:
        amount = 0
    if len(utr) < 4:
        return _error("Enter correct UTR / transaction ID")
    if amount < int(fund_settings().get("min_amount", 1) or 1):
        return _error("Amount is too small")
    reqs = load_json("fund_requests.json", [])
    reqs.append({
        "id": "fr_" + secrets.token_hex(5),
        "username": user["username"],
        "utr": utr,
        "amount": amount,
        "status": "pending",
        "at": time.time(),
    })
    save_json("fund_requests.json", reqs)
    log(f"Fund request from {user['username']}: Rs {amount}, UTR {utr}")
    return _json({"ok": True})


async def api_fund_fg_create(request):
    """Create an automatic FamPay UPI order. No UTR is needed."""
    user = _current_user(request)
    if not user:
        return _error("Not logged in", status=401)
    st = fund_settings()
    b = await _body(request)
    raw_amount = b.get("amount")
    if raw_amount is None or str(raw_amount).strip() == "":
        amount = int(st.get("price") or 50)
    else:
        try:
            amount = int(float(raw_amount))
        except (TypeError, ValueError):
            amount = 0
    if not _auto_gateway(st):
        return _error("Automatic payment is off. Contact admin.")
    result = await create_fund_order(user["username"], amount, gateway=str(b.get("gateway") or ""))
    return _json(result)


async def api_fund_fg_status(request):
    """Check the order on the FamPay server. Credit the user only when it is paid."""
    user = _current_user(request)
    if not user:
        return _error("Not logged in", status=401)
    order_id = str(request.query.get("order_id") or "").strip()
    if not order_id:
        return _error("Order id is missing")
    orders = load_json("fg_orders.json", [])
    order = next((o for o in orders if str(o.get("order_id")) == order_id), None) if isinstance(orders, list) else None
    if not order:
        return _error("Order not found")
    if order.get("username") != user["username"] and not _is_admin(request):
        return _error("This order is not yours", status=403)
    result = await check_fund_order(order_id)
    return _json(result)


async def api_fund_fg_qr(request):
    """Send the FamPay QR image through our server, so users stay on the site."""
    user = _current_user(request)
    if not user:
        return _error("Not logged in", status=401)
    order_id = str(request.query.get("order_id") or "").strip()
    orders = load_json("fg_orders.json", [])
    order = next((o for o in orders if str(o.get("order_id")) == order_id), None) if isinstance(orders, list) else None
    if not order:
        return _error("Order not found", status=404)
    if order.get("username") != user["username"] and not _is_admin(request):
        return _error("This order is not yours", status=403)
    qr_url = str(order.get("qr_url") or "").strip()
    if not qr_url.startswith("http"):
        return _error("No QR image for this order", status=404)
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.get(qr_url, allow_redirects=True) as resp:
                ctype = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                body = await resp.read()
                if resp.status != 200 or not ctype.startswith("image/") or len(body) > 2_000_000:
                    return _error("QR image is not available", status=404)
                return web.Response(body=body, content_type=ctype,
                                    headers={"Cache-Control": "private, max-age=300"})
    except Exception:
        return _error("Could not load QR", status=404)


# ---------------------------------------------------------------- admin
def _require_admin(request):
    return _is_admin(request)


async def api_admin_login(request):
    b = await _body(request)
    user = str(b.get("username") or b.get("admin_user") or "").strip()
    pw = str(b.get("password", ""))
    if not pw or not secrets.compare_digest(pw, ADMIN_PASSWORD):
        return _error("Wrong username or password")
    if user and user.lower() != ADMIN_USER.lower():
        return _error("Wrong username or password")
    _ensure_admin_user()
    sid = secrets.token_urlsafe(24)
    SESSIONS[sid] = {"username": "admin", "is_admin": True, "admin_pw": True, "exp": time.time() + 2 * 24 * 3600}
    resp = _json({"ok": True})
    resp.set_cookie(COOKIE_NAME, sid, max_age=2 * 24 * 3600, httponly=True, samesite="Lax")
    log("Admin logged in")
    return resp


async def api_admin_stats(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    users = load_users()
    coupons = load_json("coupons.json", {})
    squads = load_json("squads.json", [])
    return _json({
        "ok": True,
        "total_users": len(users),
        "total_credits": sum(int(u.get("credits", 0) or 0) for u in users.values()),
        "online_bots": 0,
        "total_bots": sum(int(s.get("count", 0) or 0) for s in squads),
        "active_matches": 0,
        "total_glory": 0,
        "total_coupons": len(coupons),
        "total_squads": len(squads),
    })


async def api_admin_users(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    users = load_users()
    return _json({"ok": True, "users": [public_user(u) for u in users.values()]})


async def api_admin_user_action(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    username = str(b.get("username") or "").strip().lower()
    action = str(b.get("action") or "")
    users = load_users()
    if action == "create_user":
        if len(username) < 3:
            return _error("Username min 3 chars")
        pw = str(b.get("password") or "")
        if len(pw) < 4:
            return _error("Password min 4 chars")
        if username in users:
            return _error("User already exists")
        users[username] = new_user(username, pw, int(b.get("credits", 0) or 0))
        save_users(users)
        return _json({"ok": True, "username": username})
    u = users.get(username)
    if not u:
        return _error("User not found")
    if action == "delete_user":
        users.pop(username, None)
        save_users(users)
        log(f"Admin deleted user {username}")
        return _json({"ok": True})
    if action == "reset_password":
        pw = str(b.get("password") or "")
        if len(pw) < 4:
            return _error("Password min 4 chars")
        salt, digest = hash_password(pw)
        u["salt"] = salt
        u["password_hash"] = digest
        users[username] = u
        save_users(users)
        return _json({"ok": True})
    if action == "set_credit_rate":
        try:
            rate = float(b.get("credit_rate") or 0)
        except Exception:
            rate = 0
        if rate <= 0:
            u["custom_rate"] = False
            u["credit_rate"] = 0
        else:
            u["custom_rate"] = True
            u["credit_rate"] = rate
        users[username] = u
        save_users(users)
        return _json({"ok": True, "credit_rate": u.get("credit_rate", 0), "custom_rate": bool(u.get("custom_rate"))})
    return _error("Unknown action")


async def api_admin_add_credits(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    username = str(b.get("username") or "").strip().lower()
    try:
        amount = int(b.get("amount", 0) or 0)
    except Exception:
        amount = 0
    if not amount:
        return _error("Amount required")
    users = load_users()
    u = users.get(username)
    if not u:
        return _error("User not found")
    u["credits"] = max(0, int(u.get("credits", 0) or 0) + amount)
    users[username] = u
    save_users(users)
    log(f"Admin changed credits for {username} by {amount:+d} -> {u['credits']}")
    return _json({"ok": True, "new_balance": u["credits"]})


async def api_admin_coupons(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    coupons = load_json("coupons.json", {})
    items = list(coupons.values())
    items.sort(key=lambda c: c.get("created", 0), reverse=True)
    return _json({"ok": True, "coupons": items})


async def api_admin_create_coupon(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    try:
        credits = int(b.get("credits", 0) or 0)
        count = max(1, min(20, int(b.get("count", 1) or 1)))
    except Exception:
        return _error("Invalid values")
    if credits < 1:
        return _error("Credits must be at least 1")
    coupons = load_json("coupons.json", {})
    codes = []
    for _ in range(count):
        code = "NX" + secrets.token_hex(4).upper()
        while code in coupons:
            code = "NX" + secrets.token_hex(4).upper()
        coupons[code] = {"code": code, "credits": credits, "created": time.time(), "used_by": None, "used_at": None}
        codes.append(code)
    save_json("coupons.json", coupons)
    log(f"Admin created {count} coupon(s) of {credits} credits")
    return _json({"ok": True, "code": codes[0], "codes": codes, "credits": credits})


async def api_admin_delete_coupon(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    code = str(b.get("code") or b.get("coupon_code") or "").strip().upper()
    coupons = load_json("coupons.json", {})
    if code not in coupons:
        return _error("Coupon not found")
    coupons.pop(code, None)
    save_json("coupons.json", coupons)
    return _json({"ok": True})


async def api_admin_notices(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    notices = load_json("notices.json", [])
    return _json({"ok": True, "notices": [n for n in notices if n.get("active", True)]})


async def api_admin_create_notice(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    title = str(b.get("title") or "").strip()
    message = str(b.get("message") or "").strip()
    if not title or not message:
        return _error("Title and message required")
    notices = load_json("notices.json", [])
    notices.append({
        "id": "nt_" + secrets.token_hex(5),
        "title": title,
        "message": message,
        "created": time.time(),
        "active": True,
    })
    save_json("notices.json", notices)
    log(f"Admin posted notice: {title}")
    return _json({"ok": True})


async def api_admin_dismiss_notice(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    nid = str(b.get("id") or "")
    notices = load_json("notices.json", [])
    for n in notices:
        if str(n.get("id")) == nid:
            n["active"] = False
    save_json("notices.json", notices)
    return _json({"ok": True})


async def api_admin_settings(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    s = settings()
    if request.method == "POST":
        b = await _body(request)
        for key in (
            "max_concurrent_matches", "match_idle_timeout", "match_search_timeout", "token_cache_ttl",
            "glory_api_url", "glory_api_key", "glory_enabled", "glory_guest_prefix",
            "glory_bio_prefix", "glory_timer_minutes",
        ):
            if key in b:
                s[key] = b[key]
        s["glory_api_url"] = str(s.get("glory_api_url") or "").strip().rstrip("/")
        s["glory_api_key"] = str(s.get("glory_api_key") or "").strip()
        save_json("settings.json", s)
        log("Admin saved settings (Glory API / engine)")
        return _json({"ok": True, "settings": s})
    out = dict(s)
    out["ok"] = True
    return _json(out)


async def api_admin_bot_settings(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    s = settings()
    if request.method == "POST":
        b = await _body(request)
        s["telegram_token"] = str(b.get("token") or "")
        admins = b.get("admins") or ""
        if isinstance(admins, list):
            admins = ", ".join(str(a) for a in admins)
        s["telegram_admins"] = str(admins)
        s["telegram_site_url"] = str(b.get("site_url") or "")
        s["telegram_enabled"] = bool(b.get("enabled", True))
        save_json("settings.json", s)
        return _json({"ok": True, "settings": {
            "token": s["telegram_token"], "admins": s["telegram_admins"],
            "site_url": s["telegram_site_url"], "enabled": s["telegram_enabled"],
        }, "status": {"running": False, "note": "Telegram bot is not part of this website."}})
    return _json({
        "ok": True,
        "settings": {
            "token": s.get("telegram_token", ""),
            "admins": [a.strip() for a in str(s.get("telegram_admins", "")).split(",") if a.strip()],
            "site_url": s.get("telegram_site_url", ""),
            "enabled": s.get("telegram_enabled", True),
        },
        "status": {"running": False, "note": "Telegram bot is not part of this website."},
    })


async def api_admin_logs(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    return _json({"ok": True, "logs": LOGS})


async def api_admin_squads(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    return _json({"ok": True, "teams": load_json("squads.json", [])})


async def api_admin_api_keys(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    s = settings()
    if request.method == "POST":
        b = await _body(request)
        if "enabled" in b and "key" not in b:
            s["reseller_api_enabled"] = bool(b.get("enabled"))
            save_json("settings.json", s)
            return _json({"ok": True})
        key = str(b.get("key") or "")
        action = str(b.get("action") or "")
        users = load_users()
        changed = False
        for uname, u in users.items():
            for k in u.get("api_keys", []):
                if k.get("key") == key:
                    if action == "revoke":
                        k["active"] = False
                    elif action == "activate":
                        k["active"] = True
                    elif action == "delete":
                        u["api_keys"] = [x for x in u.get("api_keys", []) if x.get("key") != key]
                    changed = True
                    break
            if changed:
                users[uname] = u
                break
        if changed:
            save_users(users)
        return _json({"ok": True})
    keys = _all_api_key_records()
    return _json({
        "ok": True,
        "enabled": s.get("reseller_api_enabled", True),
        "keys": keys,
        "orders_total": len(load_json("history.json", [])),
    })


async def api_admin_funds(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    f = fund_settings()
    reqs = load_json("fund_requests.json", [])
    reqs.sort(key=lambda r: r.get("at", 0), reverse=True)
    orders = load_json("fg_orders.json", [])
    if not isinstance(orders, list):
        orders = []
    orders.sort(key=lambda o: o.get("created", 0), reverse=True)
    return _json({"ok": True, "settings": f, "requests": reqs, "orders": orders[:100],
                  "fampay_ready": _fampay_on(f), "gateway": _auto_gateway(f)})


async def api_admin_fund_settings(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    f = fund_settings()
    b = await _body(request)
    for key in ("credits", "price", "upi_id", "payee", "note", "credit_rate", "min_amount",
                "fampay_api", "fampay_url", "fampay_enabled", "fampay_gateway"):
        if key in b and b[key] is not None:
            f[key] = b[key]
    if not str(f.get("fampay_api") or "").strip():
        f["fampay_api"] = DEFAULT_FAMPAY_KEY
    if not str(f.get("fampay_url") or "").strip():
        f["fampay_url"] = DEFAULT_FAMPAY_URL
    save_json("fund.json", f)
    log("Admin saved fund settings")
    return _json({"ok": True, "settings": f, "fampay_ready": _fampay_on(f),
                  "gateway": _auto_gateway(f)})


async def api_admin_fund_action(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    rid = str(b.get("id") or "")
    action = str(b.get("action") or "")
    reqs = load_json("fund_requests.json", [])
    f = fund_settings()
    rate = float(f.get("credit_rate") or 0) or (float(f.get("price", 50)) / max(1, int(f.get("credits", 4))))
    for r in reqs:
        if r.get("id") != rid or r.get("status") != "pending":
            continue
        if action == "approve":
            credits = max(1, int(round(float(r.get("amount", 0)) * rate)))
            users = load_users()
            u = users.get(r.get("username"))
            if not u:
                return _error("User not found")
            u["credits"] = int(u.get("credits", 0) or 0) + credits
            users[u["username"]] = u
            save_users(users)
            r["status"] = "approved"
            r["credits"] = credits
            save_json("fund_requests.json", reqs)
            log(f"Admin approved fund request {rid}: +{credits} credits to {u['username']}")
            return _json({"ok": True, "credits": credits})
        if action == "reject":
            r["status"] = "rejected"
            save_json("fund_requests.json", reqs)
            return _json({"ok": True})
    return _error("Request not found or already handled")


async def api_admin_history(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    hist = load_json("history.json", [])
    hist.sort(key=lambda h: h.get("at", 0), reverse=True)
    return _json({"ok": True, "history": hist[:300]})


async def api_admin_bulk(request):
    if not _require_admin(request):
        return _error("Admin only", status=401)
    b = await _body(request)
    action = str(b.get("action") or "")
    if action == "clear_logs":
        LOGS.clear()
        return _json({"ok": True})
    if action == "sync_guilds":
        return _json({"ok": True, "synced": len(load_json("squads.json", []))})
    if action == "restart_all":
        return _json({"ok": True, "restarted": 0})
    return _json({"ok": True})


# ---------------------------------------------------------------- reseller API v1 (optional)
API_REGIONS = ["IND", "BD", "SG", "ID", "BR", "PK", "TH", "VN", "MY", "PH"]


def _api_key_from_request(request):
    key = (request.headers.get("X-API-Key") or "").strip()
    if not key:
        auth = (request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    return key


async def _api_key_user(request):
    """Return (username, user) for a valid reseller API key."""
    key = _api_key_from_request(request)
    if not key:
        return None, None
    if not settings().get("reseller_api_enabled", True):
        return None, None
    users = load_users()
    for uname, u in users.items():
        for k in u.get("api_keys", []):
            if k.get("key") == key and k.get("active", True):
                k["calls"] = int(k.get("calls", 0) or 0) + 1
                k["last_used"] = time.time()
                users[uname] = u
                save_users(users)
                return uname, users[uname]
    return None, None


async def _api_auth(request):
    if not _api_key_from_request(request):
        return None, None, _error("Missing API key. Send the X-API-Key header.", status=401)
    if not settings().get("reseller_api_enabled", True):
        return None, None, _error("API is turned off by admin.", status=403)
    uname, u = await _api_key_user(request)
    if not u:
        return None, None, _error("Invalid or revoked API key.", status=401)
    return uname, u, None


async def api_v1_ping(request):
    return _json({"ok": True, "service": "NXKHIL Reseller API", "version": "v1", "time": int(time.time())})


async def api_v1_me(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    f = fund_settings()
    rate = _fund_rate(f)
    return _json({
        "ok": True,
        "username": uname,
        "credits": u.get("credits", 0),
        "price_per_credit": rate,
        "price_per_bot": rate,
        "currency": "INR",
        "min_deposit": _fund_min_amount(f),
    })


async def api_v1_plans(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    f = fund_settings()
    rate = _fund_rate(f)
    return _json({
        "ok": True,
        "currency": "INR",
        "price_per_credit": rate,
        "min_deposit": _fund_min_amount(f),
        "packs": [{"credits": c, "price": round(rate * c, 2), "bots": c} for c in (4, 8, 20, 40)],
        "regions": API_REGIONS,
        "limits": {"max_bots_per_order": 200},
        "note": "1 bot = 1 credit. Credits are taken from your account before the launch.",
    })


async def api_v1_launch(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    b = await _body(request)
    if not b:
        return _error("Send a JSON body.")
    region = str(b.get("region") or "IND").strip().upper()
    b["region"] = region
    if region not in API_REGIONS:
        return _error("Unknown region. Use one of: " + ", ".join(API_REGIONS))
    clan_id = str(b.get("clan_id") or b.get("clan") or b.get("guild_id") or "").strip()
    if not clan_id:
        return _error("clan_id is required.")
    b["clan_id"] = clan_id
    res = await _launch_for_user(request, u, b, via_api_key=True)
    data = json.loads(res.text) if isinstance(res, web.Response) and res.text else {}
    if not data.get("ok"):
        return _json(data or {"ok": False, "error": "Launch failed"}, status=getattr(res, "status", 400))
    order = data.get("order") or {}
    data["poll"] = "/api/v1/orders/" + str(order.get("id") or "")
    data["guild_api"] = "/api/v1/guild?clan_id=" + clan_id + "&region=" + region
    return _json(data)


async def api_v1_orders(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    rows = load_json("api_orders.json", [])
    rows = [o for o in rows if isinstance(o, dict) and o.get("username") == uname]
    rows.sort(key=lambda o: o.get("created", 0), reverse=True)
    out = []
    for o in rows[:20]:
        item = _public_order(o)
        item["guild"] = _guild_public(o.get("clan_id") or o.get("guild_id"), o.get("region") or "")
        out.append(item)
    return _json({"ok": True, "orders": out})


async def api_v1_order(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    oid = str(request.match_info.get("oid") or "").strip()
    rows = [o for o in load_json("api_orders.json", [])
            if isinstance(o, dict) and o.get("username") == uname
            and str(o.get("id") or o.get("order_id") or "") == oid]
    if not rows:
        return _error("Order not found.", status=404)
    order = rows[-1]
    return _json({
        "ok": True,
        "order": _public_order(order),
        "guild": _guild_public(order.get("clan_id") or order.get("guild_id"), order.get("region") or ""),
    })


async def api_v1_guild(request):
    uname, u, err = await _api_auth(request)
    if err is not None:
        return err
    cid = str(request.rel_url.query.get("clan_id") or request.rel_url.query.get("guild_id") or "").strip()
    region = str(request.rel_url.query.get("region") or "").strip().upper()
    if not cid:
        return _error("clan_id is required.")
    mine = {str(g.get("clan_id") or g.get("guild_id") or "") for g in (u.get("guilds") or [])}
    mine |= {str(o.get("clan_id") or o.get("guild_id") or "") for o in load_json("api_orders.json", [])
             if isinstance(o, dict) and o.get("username") == uname}
    if cid not in mine:
        return _error("This guild is not in your orders.", status=403)
    guild = _guild_public(cid, region)
    return _json({"ok": True, "guild": guild, "clan_id": cid,
                  "total_glory": guild["total_glory"], "weekly_glory": guild["weekly_glory"]})


async def api_user_squad_info(request):
    sess = _session(request)
    if not sess:
        return _error("Not logged in", status=401)
    user = _current_user(request)
    is_admin = bool(sess.get("is_admin") and sess.get("admin_pw"))
    gid = str(request.query.get("guild_id") or request.query.get("group_id") or request.query.get("clan_id") or "").strip()
    if gid:
        await _sync_guild_from_api(gid.split("_")[0], request.query.get("region") or "")
    squads = load_json("squads.json", [])
    sq = next((x for x in squads
               if gid and gid in (str(x.get("group_id") or ""), str(x.get("clan_id") or ""))), None)
    if not sq:
        return _json({"ok": True, "bots": [], "squad": {}})
    owner = sq.get("owner")
    if not is_admin:
        if not user or owner != user.get("username"):
            return _error("Not your squad", status=403)
    bots = sq.get("bots_live") or []
    return _json({"ok": True, "bots": bots, "squad": sq})


# ---------------------------------------------------------------- app
def create_web_app():
    app = web.Application(middlewares=[cors_middleware])

    # pages
    app.router.add_get("/", serve_login)
    app.router.add_get("/login", serve_login)
    app.router.add_get("/dashboard", serve_dashboard)
    app.router.add_get("/index", serve_index)
    app.router.add_get("/admin-panel", serve_admin)
    app.router.add_get("/admin-panel/", serve_admin)
    if os.path.exists(ASSETS_DIR):
        app.router.add_static("/assets/", ASSETS_DIR, name="assets")

    # basic
    app.router.add_get("/health", api_ping)
    app.router.add_get("/healthz", api_ping)
    app.router.add_get("/api/ping", api_ping)

    # auth
    app.router.add_post("/api/auth/register", api_register)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_post("/api/auth/logout", api_logout)
    app.router.add_get("/api/auth/me", api_me)

    # glory API proxy
    app.router.add_get("/api/glory/{tail:.*}", api_glory_proxy)
    app.router.add_post("/api/glory/{tail:.*}", api_glory_proxy)

    # website data
    app.router.add_get("/api/stats", api_stats)
    app.router.add_get("/api/progress", api_progress)
    app.router.add_get("/api/teams", api_teams)
    app.router.add_post("/api/team/action", api_team_action)
    app.router.add_post("/api/team/delete", api_team_delete)
    app.router.add_get("/api/clan/info", api_clan_info)
    app.router.add_post("/api/clan/reset_baseline", api_clan_reset_baseline)
    app.router.add_post("/api/logs/clear", api_logs_clear)
    app.router.add_get("/api/notices", api_notices)

    # user
    app.router.add_post("/api/user/redeem", api_redeem)
    app.router.add_post("/api/user/start_guild", api_start_guild)
    app.router.add_get("/api/user/history", api_user_history)
    app.router.add_post("/api/user/change_password", api_change_password)
    app.router.add_get("/api/user/api/keys", api_user_api_keys)
    app.router.add_post("/api/user/api/keys", api_user_api_keys)
    app.router.add_post("/api/user/api/keys/delete", api_user_api_key_delete)
    app.router.add_get("/api/user/squad_info", api_user_squad_info)

    # fund
    app.router.add_get("/api/fund/info", api_fund_info)
    app.router.add_post("/api/fund/request", api_fund_request)
    app.router.add_post("/api/fund/famgateway/create", api_fund_fg_create)
    app.router.add_get("/api/fund/famgateway/status", api_fund_fg_status)
    app.router.add_get("/api/fund/famgateway/qr", api_fund_fg_qr)

    # admin
    app.router.add_post("/api/admin/login", api_admin_login)
    app.router.add_get("/api/admin/stats", api_admin_stats)
    app.router.add_get("/api/admin/users", api_admin_users)
    app.router.add_post("/api/admin/user/action", api_admin_user_action)
    app.router.add_post("/api/admin/credits/add", api_admin_add_credits)
    app.router.add_get("/api/admin/coupons", api_admin_coupons)
    app.router.add_post("/api/admin/coupon/create", api_admin_create_coupon)
    app.router.add_post("/api/admin/coupon/delete", api_admin_delete_coupon)
    app.router.add_get("/api/admin/notices", api_admin_notices)
    app.router.add_post("/api/admin/notice/create", api_admin_create_notice)
    app.router.add_post("/api/admin/notice/dismiss", api_admin_dismiss_notice)
    app.router.add_get("/api/admin/settings", api_admin_settings)
    app.router.add_post("/api/admin/settings", api_admin_settings)
    app.router.add_get("/api/admin/bot/settings", api_admin_bot_settings)
    app.router.add_post("/api/admin/bot/settings", api_admin_bot_settings)
    app.router.add_get("/api/admin/logs", api_admin_logs)
    app.router.add_get("/api/admin/squads", api_admin_squads)
    app.router.add_get("/api/admin/api/keys", api_admin_api_keys)
    app.router.add_post("/api/admin/api/keys", api_admin_api_keys)
    app.router.add_get("/api/admin/funds", api_admin_funds)
    app.router.add_get("/api/admin/fund/settings", api_admin_funds)
    app.router.add_post("/api/admin/fund/settings", api_admin_fund_settings)
    app.router.add_post("/api/admin/fund/action", api_admin_fund_action)
    app.router.add_get("/api/admin/history", api_admin_history)
    app.router.add_post("/api/admin/bulk", api_admin_bulk)

    # reseller API v1
    app.router.add_get("/api/v1/ping", api_v1_ping)
    app.router.add_get("/api/v1/me", api_v1_me)
    app.router.add_get("/api/v1/plans", api_v1_plans)
    app.router.add_post("/api/v1/launch", api_v1_launch)
    app.router.add_get("/api/v1/orders", api_v1_orders)
    app.router.add_get("/api/v1/orders/{oid}", api_v1_orders)
    app.router.add_get("/api/v1/guild", api_v1_guild)
    app.router.add_route("OPTIONS", "/api/v1/{tail:.*}", api_v1_ping)

    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"[WEBSITE] Hardik Glory starting on port {port}")
    web.run_app(create_web_app(), host="0.0.0.0", port=port)
