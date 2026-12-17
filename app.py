# -*- coding: utf-8 -*-
# ==============================================================================
#  CGU BR RANK GLORY — Master Web System & Core Automation
#  Brand: CGU | Mode: Battle Royale (BR Rank Glory) | Architecture: AIOHTTP Web
# ==============================================================================
import os
os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"
import asyncio
import base64
import hashlib
import hmac
import itertools
import json
import os
import random
import re
import secrets
import shutil
import socket
import ssl
import string
import struct
import sys
import time
import traceback
import uuid
import warnings
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
else:
    try:
        import resource
        _soft_fd, _hard_fd = resource.getrlimit(resource.RLIMIT_NOFILE)
        _target_fd = min(65535, _hard_fd) if _hard_fd and _hard_fd > 0 else 65535
        if _soft_fd < _target_fd:
            resource.setrlimit(resource.RLIMIT_NOFILE, (_target_fd, _hard_fd))
    except Exception:
        pass
    try:
        import uvloop
        uvloop.install()
    except Exception:
        pass

warnings.filterwarnings("ignore")
try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

import aiohttp
import aiohttp.web
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import httpx
from protobuf_decoder.protobuf_decoder import Parser

import CGUFF_pb2
import CGUTeam_pb2
import thunderFF_pb2
import StartMatch_pb2
import reqClan_pb2
import infoClan_pb2
from message_ids import MESSAGE_ID_TO_NAME
from guest_generator import AccountGenerator, build_login_and_data_payloads
import xc  # fast bulk guild join (xc.py)
import telegram_bot

# ==================== CONFIGURATION ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_HOST = "0.0.0.0"
WEB_PORT = int(os.environ.get("PORT", 25573))

# Data folder: use the Railway volume when it is mounted, so accounts and
# users survive a new deploy.
DATA_DIR = os.environ.get("DATA_DIR") or ("/data" if os.path.isdir("/data") else CURRENT_DIR)
os.makedirs(DATA_DIR, exist_ok=True)


def _data_file(name: str) -> str:
    """Return the data path, seeded from the repo copy on first run."""
    dst = os.path.join(DATA_DIR, name)
    src = os.path.join(CURRENT_DIR, name)
    if not os.path.exists(dst) and os.path.exists(src):
        try:
            shutil.copyfile(src, dst)
        except Exception:
            pass
    return dst


ACCOUNTS_FILE = _data_file("accounts.json")
TOKEN_CACHE_FILE = _data_file("token_cache.json")
DEVICES_FILE = _data_file("devices.json")
GLORY_FILE = _data_file("glory.json")
CLAN_HISTORY_FILE = _data_file("clan_history.json")
USERS_FILE = _data_file("users.json")
COUPONS_FILE = _data_file("coupons.json")
NOTICES_FILE = _data_file("notices.json")
API_KEYS_FILE = _data_file("api_keys.json")
API_ORDERS_FILE = _data_file("api_orders.json")
TEAMS_DIR = os.path.join(DATA_DIR, "teams")
_SRC_TEAMS_DIR = os.path.join(CURRENT_DIR, "teams")
if os.path.isdir(_SRC_TEAMS_DIR) and not os.path.isdir(TEAMS_DIR):
    try:
        shutil.copytree(_SRC_TEAMS_DIR, TEAMS_DIR)
    except Exception:
        pass
TEMPLATES_DIR = os.path.join(CURRENT_DIR, "templates")
ASSETS_DIR = os.path.join(CURRENT_DIR, "assets")

os.makedirs(TEAMS_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(ASSETS_DIR, exist_ok=True)

TOKEN_CACHE_TTL = 21600
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "CGU")
ADMIN_USERNAME = (os.environ.get("ADMIN_USER", "admin").strip().lower() or "admin")

# Battle Royale Configuration (Strictly BR Mode)
BR_MODE_ID = 1
BR_MAP_ID = 1

TEAM_MODE = True
TEAM_SIZE = 4
TEAM_BOTS = 4
START_MATCH_INTERVAL = 0.15
NEW_MATCH_DELAY = 0.05
MAX_MATCH_DURATION = 1500
MATCH_IDLE_TIMEOUT = 30.0

# Capacity: 200 concurrent per member, 1 squad, 800 matches total
MAX_CONCURRENT_PER_MEMBER = 200
MAX_CONCURRENT_SQUAD = 1
MAX_CONCURRENT_MATCHES = 800

TEAM_PEER_WAIT_TIMEOUT = 5.0
TEAM_CREATE_WAIT = 0.2
TEAM_INVITE_CYCLE_WAIT = 0.2
TEAM_INVITE_MAX_TIME = 30.0
TEAM_HEARTBEAT_INTERVAL = 0.8
TEAM_IDLE_ITERS_TEAM = 120
TEAM_MEMBER_START_DELAY = 0.15
TEAM_FINAL_WAIT = 0.1
TEAM_READY_DELAY = 0.1

# AES & Keystreams
AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
KEYSTREAM = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
])

HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
API_KEY = HEX_KEY.encode()

REGION_LANG = {
    "ME": "ar", "IND": "hi", "ID": "id", "VN": "vi", "TH": "th", "BD": "bn",
    "PK": "ur", "TW": "zh", "RU": "ru", "SAC": "es", "BR": "pt", "NA": "en",
    "SG": "en", "US": "en"
}

REGION_CLIENT_URLS = {
    "IND": "https://clientbp.freefireind.in",
    "BR": "https://client.us.freefiremobile.com",
    "US": "https://client.us.freefiremobile.com",
    "NA": "https://client.us.freefiremobile.com",
    "SAC": "https://client.us.freefiremobile.com",
    "SG": "https://client.us.freefiremobile.com",
}


def _default_client_url(region: str = "BD") -> str:
    return REGION_CLIENT_URLS.get(str(region or "BD").upper(), "https://clientbp.ppmainecoonghj.com")


def _normalize_server_url(url: Optional[str], region: str = "BD") -> str:
    reg = str(region or "BD").upper()
    u = str(url or "").strip().rstrip("/")
    if reg == "IND":
        if not u or "client.ind.freefiremobile.com" in u or "ppmainecoonghj.com" in u:
            return "https://clientbp.freefireind.in"
    return u or _default_client_url(reg)


_sessions: Dict[str, dict] = {}
_team_states: Dict[str, dict] = {}
_global_match_counter: Dict[str, int] = {}
_global_match_lock = asyncio.Lock()


# ==================== TERMINAL OUTPUT & LOGGING ====================
class Colors:
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    RESET = "\033[0m"


def print_colored(text: str, color: str = Colors.WHITE):
    print(f"{color}{text}{Colors.RESET}", flush=True)


def print_success(text: str):
    print_colored(f"[SG OK] {text}", Colors.GREEN)


def print_error(text: str):
    print_colored(f"[SG ERR] {text}", Colors.RED)


def print_warning(text: str):
    print_colored(f"[SG WARN] {text}", Colors.YELLOW)


def print_info(text: str):
    print_colored(f"[SG INFO] {text}", Colors.CYAN)


# ==================== BOT STATE ====================
class BotState:
    def __init__(self):
        self.accounts: Dict[str, dict] = {}
        self.account_credentials: Dict[str, dict] = {}
        self.account_workers: Dict[str, asyncio.Task] = {}
        self.auth_to_game_id: Dict[str, str] = {}
        self.game_to_auth_id: Dict[str, str] = {}
        self.writers: Dict[str, list] = {}
        self.logs: List[dict] = []
        self.total_matches = 0
        self.matches_started = 0
        self.total_exp_gained = 0
        self.create_progress: List[str] = []
        self.creating = False
        self.create_meta: Dict[str, Any] = {
            "active": False,
            "step": 0,
            "done": 0,
            "total": 4,
            "region": "BD",
            "clan_id": "",
            "started_at": 0.0,
            "stage_text": "Idle",
        }
        self.start_time = time.time()
        self.paused: set = set()
        self.on_match_complete_cb = None

    def log(self, msg: str, level: str = "info"):
        try:
            t = datetime.now().strftime("%H:%M:%S")
            self.logs.append({"t": time.time(), "time": t, "message": str(msg), "level": level})
            if len(self.logs) > 600:
                self.logs = self.logs[-600:]
            lvl = (level or "info").lower()
            color = Colors.CYAN if lvl == "info" else (Colors.GREEN if lvl in ("success", "ok") else (Colors.RED if lvl == "error" else Colors.YELLOW))
            print_colored(f"[{t}] [CGU-{lvl.upper()}] {msg}", color)
        except Exception:
            pass

    def _resolve_uid(self, uid: Any) -> str:
        s = str(uid)
        if s in self.accounts:
            return s
        mapped = self.auth_to_game_id.get(s)
        if mapped and mapped in self.accounts:
            return mapped
        mapped2 = self.game_to_auth_id.get(s)
        if mapped2 and mapped2 in self.accounts:
            return mapped2
        return mapped or s

    def get_account(self, uid: Any) -> dict:
        if not uid:
            return {}
        return self.accounts.get(self._resolve_uid(uid), {})

    def register_account(self, uid, nickname, region="BD", level=1, exp=0,
                         likes=0, token=None, auth_uid=None, group_id=None, clan_id=None):
        uid = str(uid)
        auth_s = str(auth_uid) if auth_uid else None
        existing = dict(self.accounts.get(uid, {}))
        if auth_s and auth_s != uid and auth_s in self.accounts:
            old_rec = self.accounts.pop(auth_s)
            for k, v in old_rec.items():
                existing.setdefault(k, v)
        if auth_s:
            self.auth_to_game_id[auth_s] = uid
            self.game_to_auth_id[uid] = auth_s
            if auth_s in self.paused:
                self.paused.add(uid)
        prev_status = existing.get("status")
        cur_status = prev_status if prev_status in ("PAUSED", "IN_MATCH", "SEARCHING", "IN_TEAM") else "ONLINE"
        self.accounts[uid] = {
            "uid": uid,
            "account_id": uid,
            "nickname": nickname,
            "region": region,
            "level": level,
            "exp": exp,
            "likes": likes,
            "token": token or existing.get("token"),
            "auth_uid": auth_s or existing.get("auth_uid"),
            "group_id": group_id or existing.get("group_id"),
            "clan_id": clan_id or existing.get("clan_id"),
            "status": cur_status,
            "current_exp": exp,
            "initial_exp": existing.get("initial_exp", exp),
            "gained_exp": existing.get("gained_exp", 0),
            "matches": existing.get("matches", 0),
            "matches_played": existing.get("matches", 0),
            "active_matches": existing.get("active_matches", 0),
            "last_match_time": existing.get("last_match_time", "Ready"),
            "is_paused": (cur_status == "PAUSED"),
            "updated_at": time.time(),
        }

    def update_status(self, uid, status, matches=None):
        key = self._resolve_uid(uid)
        if key in self.accounts:
            self.accounts[key]["status"] = status
            if matches is not None:
                self.accounts[key]["active_matches"] = int(matches)
            self.accounts[key]["is_paused"] = (status == "PAUSED")
            self.accounts[key]["updated_at"] = time.time()

    def update_exp(self, uid, exp, level=None):
        key = self._resolve_uid(uid)
        if key in self.accounts:
            a = self.accounts[key]
            old = a.get("current_exp", 0)
            if exp > old:
                diff = exp - old
                a["gained_exp"] = a.get("gained_exp", 0) + diff
                self.total_exp_gained += diff
            a["current_exp"] = exp
            a["exp"] = exp
            if level:
                a["level"] = level
            a["updated_at"] = time.time()

    def increment_match(self, uid):
        self.total_matches += 1
        key = self._resolve_uid(uid)
        if key in self.accounts:
            m = self.accounts[key].get("matches", 0) + 1
            self.accounts[key]["matches"] = m
            self.accounts[key]["matches_played"] = m
            self.accounts[key]["last_match_time"] = datetime.now().strftime("%H:%M:%S")
            self.accounts[key]["updated_at"] = time.time()

    def increment_match_started(self):
        self.matches_started += 1

    def is_paused(self, uid: str) -> bool:
        s = str(uid)
        key = self._resolve_uid(s)
        alt = self.game_to_auth_id.get(key)
        return (s in self.paused) or (key in self.paused) or (bool(alt) and alt in self.paused)

    def toggle_pause(self, uid: str, state: Optional[bool] = None) -> bool:
        s = str(uid)
        key = self._resolve_uid(s)
        alt = self.game_to_auth_id.get(key)
        if state is None:
            state = not self.is_paused(s)
        targets = {x for x in (s, key, alt) if x}
        if state:
            self.paused.update(targets)
            self.update_status(key, "PAUSED")
        else:
            self.paused.difference_update(targets)
            self.update_status(key, "ONLINE")
        return state

    def register_writer(self, uid, w):
        self.writers.setdefault(str(uid), []).append(w)

    def unregister_writer(self, uid, w):
        try:
            self.writers.get(str(uid), []).remove(w)
        except Exception:
            pass

    def close_writers_for_account(self, uid):
        for w in list(self.writers.get(str(uid), [])):
            try:
                w.close()
            except Exception:
                pass
        self.writers[str(uid)] = []


bot_state = BotState()

import br_engine
br_engine.set_bot_state(bot_state)


# ==================== GLORY PERSISTENCE ====================
_glory_memo: Optional[int] = None


def _load_glory() -> int:
    global _glory_memo
    if _glory_memo is not None:
        return _glory_memo
    if os.path.exists(GLORY_FILE):
        try:
            with open(GLORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                _glory_memo = int(data.get("glory", 0))
                return _glory_memo
        except Exception:
            pass
    return 0


def _save_glory(n: int) -> None:
    global _glory_memo
    _glory_memo = int(n)
    try:
        with open(GLORY_FILE, "w", encoding="utf-8") as f:
            json.dump({"glory": n, "updated_at": datetime.now().isoformat()}, f, separators=(",", ":"))
    except Exception:
        pass


async def add_glory(n: int = 1) -> int:
    cur = _load_glory()
    new_val = cur + n
    _save_glory(new_val)
    bot_state.log(f"[GLORY] Updated: {cur} -> {new_val} (+{n})", "success")
    return new_val


# ==================== MATCH COUNTERS ====================
async def _inc_match(uid: str) -> int:
    async with _global_match_lock:
        val = _global_match_counter.get(str(uid), 0) + 1
        _global_match_counter[str(uid)] = val
        return val


async def _dec_match(uid: str) -> int:
    async with _global_match_lock:
        val = max(0, _global_match_counter.get(str(uid), 0) - 1)
        _global_match_counter[str(uid)] = val
        return val


async def _get_match_count(uid: str) -> int:
    async with _global_match_lock:
        return _global_match_counter.get(str(uid), 0)


async def _get_total_match_count() -> int:
    async with _global_match_lock:
        return sum(_global_match_counter.values())


# ==================== USERS & COUPONS ====================
def load_users() -> dict:
    if not os.path.exists(USERS_FILE):
        default_users = {
            ADMIN_USERNAME: {
                "password": hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest(),
                "is_admin": True,
                "credits": 999999,
                "guilds": [],
                "created": time.time(),
            }
        }
        save_users(default_users)
        return default_users
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Ensure the admin account matches ADMIN_USER / ADMIN_PASSWORD
            admin_pwd_hash = hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()
            old_admin = data.get(ADMIN_USERNAME) or {}
            if not old_admin or old_admin.get("password") != admin_pwd_hash or not old_admin.get("is_admin"):
                data[ADMIN_USERNAME] = {
                    "password": admin_pwd_hash,
                    "is_admin": True,
                    "credits": 999999,
                    "guilds": old_admin.get("guilds", []),
                    "created": old_admin.get("created", time.time()),
                }
                save_users(data)
            return data
    except Exception:
        return {}


def save_users(users: dict):
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)


def load_coupons() -> dict:
    if not os.path.exists(COUPONS_FILE):
        default_coupons = {
            "CGU-PRO-GLORY": {"credits": 500, "created": time.time(), "used_by": None},
            "CGU-WELCOME": {"credits": 50, "created": time.time(), "used_by": None},
        }
        save_coupons(default_coupons)
        return default_coupons
    try:
        with open(COUPONS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_coupons(coupons: dict):
    with open(COUPONS_FILE, "w", encoding="utf-8") as f:
        json.dump(coupons, f, indent=2)


# ==================== ADD FUND (UPI / FAMPAY) ====================
FUND_FILE = _data_file("fund.json")

# OwnerPanel FamPay gateway. The live key ships with the app, and the admin
# can replace it in the panel (Admin -> Add Fund) or with FAMPAY_API_KEY.
DEFAULT_FAMPAY_URL = "https://www.ownerpanel.shop/fampay_api.php"
DEFAULT_FAMPAY_KEY = "FAMPAY_LIVE_6DD1DADEFA88E933C34600924247"


def _fund_default() -> dict:
    return {
        "settings": {
            "credits": 4,
            "price": 50,
            "credit_rate": 12.5,
            "min_amount": 1,
            "upi_id": "",
            "payee": "NXKHIL GLORY",
            "note": "Pay by any UPI app (FamPay, GPay, PhonePe, Paytm). Credits are added automatically after the payment.",
            "famgateway_enabled": False,
            "famgateway_api": "",
            "famgateway_url": "https://famgateway.in",
            "fampay_enabled": True,
            "fampay_api": DEFAULT_FAMPAY_KEY,
            "fampay_url": DEFAULT_FAMPAY_URL,
        },
        "requests": [],
        "fg_orders": [],
    }


def load_fund() -> dict:
    data = _fund_default()
    if os.path.exists(FUND_FILE):
        try:
            with open(FUND_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                data["settings"].update(saved.get("settings") or {})
                data["requests"] = saved.get("requests") or []
                data["fg_orders"] = saved.get("fg_orders") or []
        except Exception:
            pass
    return data


def save_fund(data: dict):
    with open(FUND_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ==================== FAMGATEWAY (AUTOMATIC UPI) ====================
# Order API taken from FamGateway: POST /api/create-order and
# GET /api/verify-order.php. Credits are added only after the server-side
# verification says the payment is paid.
_FG_LOCK = asyncio.Lock()


def _fg_clean_key(raw: str) -> str:
    """Normalize an API key pasted from the FamGateway dashboard."""
    value = str(raw or "").strip().strip("\"'`")
    prefixes = ("Bearer ", "bearer ", "X-Api-Key:", "x-api-key:", "X-API-KEY:", "x-api-key=", "api_key=", "API_KEY=")
    changed = True
    while changed:
        changed = False
        for prefix in prefixes:
            if value.startswith(prefix):
                value = value[len(prefix):].strip().strip("\"'`")
                changed = True
                break
    return value


def _fg_config() -> Tuple[str, str]:
    st = load_fund()["settings"]
    key = _fg_clean_key(str(st.get("famgateway_api") or "").strip() or os.environ.get("FAMGATEWAY_API_KEY", ""))
    base = str(st.get("famgateway_url") or os.environ.get("FAMGATEWAY_URL", "https://famgateway.in") or "https://famgateway.in").strip().rstrip("/")
    return key, base


def _fund_rate(st: dict) -> float:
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


def _fund_min_amount(st: dict) -> int:
    try:
        return max(1, int(float(st.get("min_amount") or 1)))
    except (TypeError, ValueError):
        return 1


def _user_rate(user: Optional[dict], st: dict) -> float:
    """Rupees for 1 credit for one user.

    The admin can set a lower price for a single user. A missing or zero
    ``credit_rate`` on the user means the default (global) price.
    """
    try:
        rate = float((user or {}).get("credit_rate") or 0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate > 0:
        return round(rate, 2)
    return _fund_rate(st)


def _fund_credits_for(amount, st: dict, user: Optional[dict] = None) -> float:
    """Credits for any rupee amount, from the admin rate (or the user price)."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return 0.0
    if amount <= 0:
        return 0.0
    return max(0.01, round(amount / _user_rate(user, st), 2))


def _fg_normalize_status(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    nested = data.get("data") if isinstance(data.get("data"), dict) else {}
    raw = data.get("status") or nested.get("status") or data.get("payment_status") or nested.get("payment_status")
    return str(raw or "").strip().lower()


def _fg_payment_status(data: Any) -> str:
    """Payment state of a verify-order reply.

    The top-level ``status`` of a FamGateway reply is often only the API result
    ("success"), so the payment state inside ``data`` comes first. A reply with
    no real payment state never counts as paid.
    """
    if not isinstance(data, dict):
        return ""
    nested = data.get("data") if isinstance(data.get("data"), dict) else {}
    nested_raw = str(nested.get("payment_status") or nested.get("status") or "").strip().lower()
    if nested_raw:
        return nested_raw
    top_raw = str(data.get("payment_status") or "").strip().lower()
    if top_raw:
        return top_raw
    status = str(data.get("status") or "").strip().lower()
    if status in {"paid", "completed", "confirmed", "pending", "processing", "expired",
                  "failed", "cancelled", "canceled", "initiated", "created", "awaiting_payment"}:
        return status
    return ""


def _fg_error_message(data: Any, http_status: int) -> str:
    if isinstance(data, dict):
        nested = data.get("data") if isinstance(data.get("data"), dict) else {}
        msg = data.get("message") or data.get("error") or nested.get("message")
        if msg:
            return str(msg)
    if http_status == 401:
        return "FamGateway rejected the API key (HTTP 401). Set the active key in Admin -> Add Fund."
    if http_status == 403:
        return "FamGateway account or API access is suspended (HTTP 403)."
    if http_status == 404:
        return "FamGateway endpoint or order was not found (HTTP 404)."
    if http_status == 408:
        return "FamGateway payment session has expired (HTTP 408)."
    if http_status == 429:
        return "FamGateway rate limit reached (HTTP 429). Wait a few seconds."
    return f"FamGateway HTTP {http_status}."


async def _fg_request(method: str, url: str, api_key: str, *, json_payload: Optional[dict] = None,
                      params: Optional[dict] = None, timeout: int = 20) -> Tuple[int, Any]:
    """Call FamGateway. Other auth styles are tried only after HTTP 401."""
    api_key = _fg_clean_key(api_key)
    headers = {"Accept": "application/json"}
    if json_payload is not None:
        headers["Content-Type"] = "application/json"
    attempts = [
        ("header", {**headers, "X-Api-Key": api_key}, dict(json_payload) if json_payload is not None else None, dict(params or {})),
        ("bearer", {**headers, "Authorization": f"Bearer {api_key}"}, dict(json_payload) if json_payload is not None else None, dict(params or {})),
    ]
    if json_payload is not None:
        body_with_key = dict(json_payload)
        body_with_key["api_key"] = api_key
        attempts.append(("body", dict(headers), body_with_key, dict(params or {})))
    query_params = dict(params or {})
    query_params["api_key"] = api_key
    attempts.append(("query", dict(headers), dict(json_payload) if json_payload is not None else None, query_params))

    connector = aiohttp.TCPConnector(family=socket.AF_INET)
    async with aiohttp.ClientSession(connector=connector) as session:
        last_status, last_data = 0, {}
        for index, (_mode, req_headers, body, req_params) in enumerate(attempts):
            try:
                async with session.request(method.upper(), url, json=body, params=req_params or None,
                                           headers=req_headers, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                    raw_text = await resp.text()
                    try:
                        data = json.loads(raw_text) if raw_text else {}
                    except Exception:
                        data = {"raw_text": raw_text[:500]}
                    last_status, last_data = resp.status, data
                    if resp.status != 401 or index == len(attempts) - 1:
                        return resp.status, data
            except asyncio.TimeoutError:
                return 408, {"status": "error", "message": "FamGateway request timed out."}
            except Exception as exc:
                print(f"[FG] request failed: {exc}")
                return 0, {"status": "error", "message": f"FamGateway connection error: {exc}"}
        return last_status, last_data


async def _fg_create_order(amount: int, customer_name: str, customer_phone: str, description: str) -> dict:
    api_key, base_url = _fg_config()
    if not api_key:
        return {"status": "error", "message": "FamGateway API key is not set. Admin must add it in Add Fund settings."}
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid payment amount."}
    if amount <= 0:
        return {"status": "error", "message": "Payment amount must be more than zero."}
    payload = {
        "amount": amount,
        "customer_name": str(customer_name or "Customer")[:100],
        "customer_phone": str(customer_phone or "")[:20],
        "description": str(description or "Wallet Topup")[:120],
    }
    http_status, data = await _fg_request("POST", f"{base_url}/api/create-order", api_key, json_payload=payload, timeout=20)
    if http_status < 200 or http_status >= 300:
        return {"status": "error", "message": _fg_error_message(data, http_status), "http_status": http_status, "raw": data}
    if not isinstance(data, dict):
        return {"status": "error", "message": "FamGateway returned an invalid response."}
    result = data.get("data") if isinstance(data.get("data"), dict) else data
    if _fg_normalize_status(data) not in {"success", "created", "pending"}:
        return {"status": "error", "message": _fg_error_message(data, http_status), "raw": data}
    order_id = result.get("order_id") or data.get("order_id")
    payment_url = result.get("checkout_url") or result.get("payment_url") or result.get("qr_url")
    if not order_id:
        return {"status": "error", "message": "FamGateway did not return an order id.", "raw": data}
    if not payment_url:
        return {"status": "error", "message": "FamGateway did not return a checkout or QR link.", "raw": data}
    return {
        "status": "success",
        "order_id": str(order_id),
        "checkout_url": result.get("checkout_url") or payment_url,
        "qr_url": result.get("qr_url") or "",
        "upi_intent": result.get("upi_intent") or "",
        "payable_amount": result.get("payable_amount") or result.get("amount") or amount,
    }


async def _fg_check_order(order_id: str) -> dict:
    """Server-side FamGateway status check (the only source of truth)."""
    api_key, base_url = _fg_config()
    order_id = str(order_id or "").strip()
    if not api_key:
        return {"status": "error", "message": "FamGateway API key is not set."}
    if not order_id:
        return {"status": "error", "message": "Order id is missing."}
    http_status, data = await _fg_request("GET", f"{base_url}/api/verify-order.php", api_key,
                                         params={"order_id": order_id}, timeout=15)
    if http_status < 200 or http_status >= 300:
        return {"status": "error", "message": _fg_error_message(data, http_status), "http_status": http_status, "raw": data}
    if not isinstance(data, dict):
        return {"status": "error", "message": "Invalid FamGateway verification response."}
    status = _fg_payment_status(data)
    nested = data.get("data") if isinstance(data.get("data"), dict) else data
    if status in {"success", "paid", "completed", "confirmed"}:
        return {"status": "success", "data": nested, "raw": data}
    if status in {"pending", "processing", "initiated", "created", "awaiting_payment"}:
        return {"status": "pending", "data": nested, "raw": data}
    if status in {"expired", "failed", "cancelled", "canceled", "error", "not_found"}:
        return {"status": "expired" if status == "expired" else "failed", "message": data.get("message", status), "raw": data}
    return {"status": "pending", "message": data.get("message", "Payment is not confirmed yet."), "raw": data}


# ==================== FAMPAY (OWNERPANEL AUTOMATIC UPI) ====================
# FamPay checks the payment on its own server, so the user never types a UTR.
# Credits are added only after verify_order says the payment is done.
_FP_LOCK = asyncio.Lock()


def _fampay_config() -> Tuple[str, str]:
    st = load_fund()["settings"]
    key = str(st.get("fampay_api") or "").strip() or os.environ.get("FAMPAY_API_KEY", "").strip() or DEFAULT_FAMPAY_KEY
    base = (str(st.get("fampay_url") or "").strip()
            or os.environ.get("FAMPAY_URL", "").strip() or DEFAULT_FAMPAY_URL)
    return key, base


def _fampay_on(st: dict) -> bool:
    if not bool(st.get("fampay_enabled", True)):
        return False
    return bool(_fampay_config()[0])


async def _fampay_call(params: dict) -> Tuple[int, Any]:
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


def _fampay_error_message(data: Any, http_status: int) -> str:
    if isinstance(data, dict):
        msg = data.get("message") or data.get("error")
        if msg:
            return str(msg)
    if http_status == 401:
        return "FamPay rejected the API key (HTTP 401). Set the key in Admin -> Add Fund."
    if http_status == 404:
        return "FamPay endpoint was not found (HTTP 404). Check the FamPay URL."
    return f"FamPay HTTP {http_status}."


def _fampay_state(data: Any) -> str:
    """Payment state of a FamPay verify_order reply."""
    if not isinstance(data, dict):
        return ""
    nested = data.get("data") if isinstance(data.get("data"), dict) else {}
    raw = str(nested.get("payment_status") or nested.get("status") or "").strip().lower()
    if not raw:
        raw = str(data.get("payment_status") or data.get("status") or "").strip().lower()
    return raw


async def _fampay_create_order(amount, order_id: str, tg_bot_token: str = "", tg_chat_id: str = "") -> dict:
    key, _url = _fampay_config()
    if not key:
        return {"status": "error", "message": "FamPay key is not set."}
    payload = {
        "action": "create_order",
        "amount": amount,
        "order_id": order_id,
        "customer_id": str(order_id),
    }
    if tg_bot_token:
        payload["tg_bot_token"] = str(tg_bot_token)
    if tg_chat_id:
        payload["tg_chat_id"] = str(tg_chat_id)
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


async def _fampay_check_order(order_id: str) -> dict:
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


def _auto_gateway(st: Optional[dict] = None) -> str:
    """The one automatic gateway: FamPay (OwnerPanel)."""
    st = st or load_fund()["settings"]
    return "fampay" if _fampay_on(st) else ""


GATEWAY_LABELS = {"fampay": "FamPay", "famgateway": "FamGateway"}


def gateway_ready(name: str, st: Optional[dict] = None) -> bool:
    """Is the gateway switched on and usable?"""
    st = st or load_fund()["settings"]
    return _fampay_on(st) if name == "fampay" else False


def gateway_options(st: Optional[dict] = None) -> list:
    """Ready gateways, each one separate, for buttons and choices."""
    st = st or load_fund()["settings"]
    return [{"name": name, "label": label, "ready": gateway_ready(name, st)}
            for name, label in (("fampay", "FamPay"),)]


async def create_fund_order(username: str, amount, tg_bot_token: str = "", tg_chat_id: str = "",
                            gateway: str = "") -> dict:
    """Make one automatic UPI order (web + Telegram). No UTR is needed.

    ``gateway`` picks FamPay or FamGateway. Empty means the first ready one.
    """
    data = load_fund()
    st = data["settings"]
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
    if wanted not in GATEWAY_LABELS:
        wanted = _auto_gateway(st)
    if not wanted or not gateway_ready(wanted, st):
        return {"ok": False, "error": f"{GATEWAY_LABELS.get(wanted, 'Automatic')} payment is off. Contact admin."}
    gateway = wanted
    credits = _fund_credits_for(amount, st, user)
    if gateway == "famgateway":
        res = await _fg_create_order(amount, str(username), str(user.get("phone") or ""),
                                     f"NXKHIL {credits} credits")
        order_id = res.get("order_id") if res.get("status") == "success" else ""
    else:
        order_id = f"FP{int(time.time())}{secrets.token_hex(3).upper()}"
        res = await _fampay_create_order(amount, order_id, tg_bot_token, tg_chat_id)
    if res.get("status") != "success":
        bot_state.log(f"[FUND] {gateway} order failed for {username}: {res.get('message')}", "warn")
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
    async with _FG_LOCK:
        data = load_fund()
        orders = data.get("fg_orders") or []
        orders.insert(0, order)
        data["fg_orders"] = orders[:500]
        save_fund(data)
    bot_state.log(f"[FUND] {gateway} order {order['order_id']} for {username}: {credits} credits = Rs {amount}", "info")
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


async def check_fund_order(order_id: str, username: str = "") -> dict:
    """Check one order on the gateway server and add credits when it is paid."""
    order_id = str(order_id or "").strip()
    data = load_fund()
    order = next((o for o in data.get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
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
            data = load_fund()
            cur = next((o for o in data.get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
            if cur and cur.get("status") == "pending":
                cur["status"] = "expired"
                save_fund(data)
        return {"ok": True, "status": "expired"}
    gateway = str(order.get("gateway") or "famgateway")
    res = await _fampay_check_order(order_id) if gateway == "fampay" else await _fg_check_order(order_id)
    status = res.get("status")
    if status == "success":
        async with _FP_LOCK:
            data = load_fund()
            cur = next((o for o in data.get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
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
            save_fund(data)
        bot_state.log(f"[FUND] {gateway} paid {order_id}: +{add} credits for {uname}", "success")
        return {"ok": True, "status": "paid", "credits": add, "balance": balance, "username": uname}
    if status in ("expired", "failed"):
        async with _FP_LOCK:
            data = load_fund()
            cur = next((o for o in data.get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
            if cur and cur.get("status") == "pending":
                cur["status"] = status
                save_fund(data)
        return {"ok": True, "status": status}
    if status == "error":
        return {"ok": False, "error": res.get("message") or "Payment check failed", "status": "pending"}
    return {"ok": True, "status": "pending"}


def _fund_grant_credits(username: str, credits) -> Optional[float]:
    users = load_users()
    if username not in users:
        return None
    balance = round(float(users[username].get("credits", 0) or 0) + float(credits or 0), 2)
    users[username]["credits"] = balance
    save_users(users)
    return balance


def _handle_fund_request(rid: str, action: str, actor: str = "admin") -> dict:
    """Approve or reject one Add Fund request (used by web and Telegram)."""
    data = load_fund()
    req = next((r for r in data["requests"] if r.get("id") == rid), None)
    if not req:
        return {"ok": False, "error": "Request not found"}
    if req.get("status") != "pending":
        return {"ok": False, "error": "Request already handled"}
    uname = req.get("username")
    if action == "approve":
        add = round(float(req.get("credits") or 0), 2)
        balance = _fund_grant_credits(uname, add)
        if balance is None:
            return {"ok": False, "error": "User not found"}
        req["status"] = "approved"
        req["handled_at"] = time.time()
        req["handled_by"] = actor
        save_fund(data)
        bot_state.log(f"[FUND] Admin approved {uname}: +{add} credits (Rs {req.get('amount')})", "success")
        return {"ok": True, "new_balance": balance, "credits": add, "username": uname}
    if action == "reject":
        req["status"] = "rejected"
        req["handled_at"] = time.time()
        req["handled_by"] = actor
        save_fund(data)
        bot_state.log(f"[FUND] Admin rejected {uname} request (UTR {req.get('utr')})", "warn")
        return {"ok": True, "username": uname}
    return {"ok": False, "error": "Invalid action"}


def load_notices() -> list:
    if not os.path.exists(NOTICES_FILE):
        return []
    try:
        with open(NOTICES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_notices(notices: list):
    with open(NOTICES_FILE, "w", encoding="utf-8") as f:
        json.dump(notices, f, indent=2)


def _hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def _make_session_token() -> str:
    return secrets.token_urlsafe(32)


def _current_user(request):
    token = request.cookies.get("session")
    if not token or token not in _sessions:
        return None
    return _sessions[token]


def _is_admin(s) -> bool:
    return bool(s and s.get("is_admin"))


def _team_owner(t: dict) -> str:
    """Owner of a squad. Teams without an owner belong to the admin."""
    return str(t.get("owner") or "").strip().lower() or "admin"


def _can_use_team(s, t: dict) -> bool:
    """Admin controls every squad; a user controls only their own."""
    if not s:
        return False
    if _is_admin(s):
        return True
    return _team_owner(t) == str(s.get("username") or "").strip().lower()


def _backfill_team_owners():
    """Give old squads (saved before owners existed) back to the user who launched them."""
    try:
        if not os.path.isdir(TEAMS_DIR):
            return
        users = load_users()
        for fname in os.listdir(TEAMS_DIR):
            if not (fname.startswith("group_") and fname.endswith(".json")):
                continue
            fp = os.path.join(TEAMS_DIR, fname)
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                continue
            if d.get("owner"):
                continue
            cid = str(d.get("clan_id") or "")
            if not cid:
                continue
            created = float(d.get("created_at") or 0)
            best, best_diff = None, 1e18
            for uname, rec in users.items():
                if rec.get("is_admin"):
                    continue
                for g in rec.get("guilds", []) or []:
                    gid = str(g.get("clan_id") or g.get("guild_id") or "")
                    if gid != cid:
                        continue
                    diff = abs(float(g.get("at") or 0) - created)
                    if diff < best_diff:
                        best, best_diff = uname, diff
            if best and best_diff <= 1800:
                d["owner"] = str(best).strip().lower()
                try:
                    with open(fp, "w", encoding="utf-8") as f:
                        json.dump(d, f, indent=2)
                    print(f"[TEAM] Squad {d.get('group_id') or cid} assigned to {d['owner']}")
                except Exception:
                    pass
    except Exception as e:
        print(f"[TEAM] owner backfill skipped: {e}")


def _admin_only(s):
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    if not _is_admin(s):
        return aiohttp.web.json_response({"ok": False, "error": "Admin only"}, status=403)
    return None


# ==================== TEAMS STORAGE ====================
def _next_unique_group_id(clan_id: str) -> str:
    base = str(clan_id).strip()
    if not os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}.json")) and not any(
        f.startswith(f"group_{base}_") and f.endswith(".json") for f in os.listdir(TEAMS_DIR)
    ):
        return base
    idx = 2 if os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}.json")) else 1
    while os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}_{idx}.json")):
        idx += 1
    return f"{base}_{idx}"


_teams_memo: Optional[list] = None
_teams_memo_time: float = 0.0
_TEAMS_MEMO_TTL = 2.5


def _invalidate_teams_memo():
    global _teams_memo, _teams_memo_time
    _teams_memo = None
    _teams_memo_time = 0.0


def save_team_file(clan_id: str, region: str, accounts: list, group_id: Optional[str] = None, owner: Optional[str] = None) -> str:
    gid = str(group_id).strip() if group_id else _next_unique_group_id(str(clan_id))
    path = os.path.join(TEAMS_DIR, f"group_{gid}.json")
    data = {
        "clan_id": str(clan_id),
        "region": str(region).upper(),
        "group_id": gid,
        "owner": str(owner or "admin").strip().lower() or "admin",
        "created_at": time.time(),
        "accounts": accounts,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    _invalidate_teams_memo()
    return gid


def load_all_team_files() -> list:
    global _teams_memo, _teams_memo_time
    now = time.time()
    if _teams_memo is not None and (now - _teams_memo_time) < _TEAMS_MEMO_TTL:
        return [dict(t) for t in _teams_memo]
    teams = []
    if not os.path.exists(TEAMS_DIR):
        return teams
    for f in os.listdir(TEAMS_DIR):
        if f.startswith("group_") and f.endswith(".json"):
            try:
                with open(os.path.join(TEAMS_DIR, f), "r", encoding="utf-8") as fp:
                    d = json.load(fp)
                    accs = d.get("accounts", [])
                    if accs:
                        d["uids"] = [str(a.get("uid")) for a in accs if a.get("uid")]
                        d["account_ids"] = [str(a.get("account_id")) for a in accs if a.get("account_id")]
                        d["count"] = len(accs)
                        teams.append(d)
            except Exception:
                pass
    _teams_memo = teams
    _teams_memo_time = now
    return [dict(t) for t in teams]


# ==================== TOKEN CACHE & DEVICES (LEVEL-UP-OUT) ====================
_token_cache_memo: Dict[str, Any] = {}
_token_cache_memo_time: float = 0.0
_TOKEN_CACHE_MEMO_TTL = 60.0

def _json_serializer(obj):
    if isinstance(obj, (bytes, bytearray)):
        return {"__bytes_hex__": bytes(obj).hex()}
    raise TypeError(f"Type {type(obj)} not serializable")

def _json_deserializer(obj):
    if isinstance(obj, dict):
        if "__bytes_hex__" in obj and len(obj) == 1:
            try:
                return bytes.fromhex(obj["__bytes_hex__"])
            except Exception:
                return b""
        return {k: _json_deserializer(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_deserializer(x) for x in obj]
    return obj

def _load_token_cache() -> dict:
    global _token_cache_memo, _token_cache_memo_time
    now = time.time()
    if _token_cache_memo and (now - _token_cache_memo_time) < _TOKEN_CACHE_MEMO_TTL:
        return _token_cache_memo
    if os.path.exists(TOKEN_CACHE_FILE):
        try:
            with open(TOKEN_CACHE_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
            if content:
                parsed = _json_deserializer(json.loads(content))
                if isinstance(parsed, dict):
                    _token_cache_memo = parsed
                    _token_cache_memo_time = now
                    return parsed
        except Exception:
            pass
    return {}


def _save_token_cache(cache: dict) -> None:
    global _token_cache_memo, _token_cache_memo_time
    try:
        tmp = TOKEN_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, separators=(",", ":"), default=_json_serializer)
        os.replace(tmp, TOKEN_CACHE_FILE)
        _token_cache_memo = cache
        _token_cache_memo_time = time.time()
    except Exception:
        pass


def cache_get(uid: str) -> Optional[dict]:
    cache = _load_token_cache()
    entry = cache.get(str(uid))
    if not entry:
        return None
    ts = entry.get("cached_at") or entry.get("timestamp") or 0
    if time.time() - ts > TOKEN_CACHE_TTL:
        del cache[str(uid)]
        _save_token_cache(cache)
        return None
    if isinstance(entry.get("aes_ak"), str) and entry["aes_ak"]:
        try: entry["aes_ak"] = bytes.fromhex(entry["aes_ak"])
        except Exception: entry["aes_ak"] = AES_KEY
    if isinstance(entry.get("iv_i"), str) and entry["iv_i"]:
        try: entry["iv_i"] = bytes.fromhex(entry["iv_i"])
        except Exception: entry["iv_i"] = AES_IV
    return entry


def cache_set(uid: str, data: dict) -> None:
    cache = _load_token_cache()
    entry = dict(data)
    jitter = random.uniform(-TOKEN_CACHE_TTL * 0.20, TOKEN_CACHE_TTL * 0.20)
    now_t = time.time() + jitter
    entry["timestamp"] = now_t
    entry["cached_at"] = now_t
    cache[str(uid)] = entry
    _save_token_cache(cache)


def cache_invalidate(uid: str) -> None:
    cache = _load_token_cache()
    if str(uid) in cache:
        del cache[str(uid)]
        _save_token_cache(cache)


def _get_device_for_uid(uid: str) -> dict:
    devs = {}
    if os.path.exists(DEVICES_FILE):
        try:
            with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    devs = d
        except Exception:
            devs = {}
    k = str(uid)
    if k in devs and isinstance(devs[k], dict) and devs[k].get("unique_device_id"):
        if not devs[k].get("client_ip"):
            devs[k]["client_ip"] = random.choice([
                f"103.{random.randint(4,15)}.{random.randint(0,255)}.{random.randint(1,254)}",
                f"27.{random.randint(123,147)}.{random.randint(0,255)}.{random.randint(1,254)}",
                f"202.{random.randint(134,140)}.{random.randint(0,255)}.{random.randint(1,254)}",
            ])
        return devs[k]
    nd = {
        "unique_device_id": f"Google|{uuid.uuid4()}",
        "client_ip": random.choice([
            f"103.{random.randint(4,15)}.{random.randint(0,255)}.{random.randint(1,254)}",
            f"27.{random.randint(123,147)}.{random.randint(0,255)}.{random.randint(1,254)}",
            f"202.{random.randint(134,140)}.{random.randint(0,255)}.{random.randint(1,254)}",
            f"110.{random.randint(232,235)}.{random.randint(0,255)}.{random.randint(1,254)}",
        ]),
        "brand": "Xiaomi",
        "model": "Xiaomi POCO X3",
        "gpu_renderer": "Adreno (TM) 618",
        "system_software": "Android OS 10 / API-29 (QQ3A.200805.001/135998ea76)",
    }
    devs[k] = nd
    try:
        tmp = DEVICES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(devs, f, indent=2)
        os.replace(tmp, DEVICES_FILE)
    except Exception:
        pass
    return nd


# ==================== NETWORK & DNS HELPERS ====================
_APP_DNS_CACHE: Dict[str, Tuple[str, float]] = {}
_APP_DNS_CACHE_TTL = 300.0
_APP_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_app_http_client() -> httpx.AsyncClient:
    global _APP_HTTP_CLIENT
    if _APP_HTTP_CLIENT is None:
        lim = httpx.Limits(max_connections=60, max_keepalive_connections=20)
        try:
            tr = httpx.AsyncHTTPTransport(verify=False, local_address="0.0.0.0", retries=1)
            _APP_HTTP_CLIENT = httpx.AsyncClient(timeout=8.0, verify=False, limits=lim, transport=tr)
        except Exception:
            _APP_HTTP_CLIENT = httpx.AsyncClient(timeout=8.0, verify=False, limits=lim)
    return _APP_HTTP_CLIENT


async def resolve_host_cloudflare(hostname: str) -> str:
    try:
        socket.inet_aton(hostname)
        return hostname
    except Exception:
        pass
    now = time.time()
    cached = _APP_DNS_CACHE.get(hostname)
    if cached and now < cached[1]:
        return cached[0]
    try:
        loop = asyncio.get_running_loop()
        info = await asyncio.wait_for(loop.getaddrinfo(hostname, None, family=socket.AF_INET), timeout=2.0)
        if info:
            ip = info[0][4][0]
            _APP_DNS_CACHE[hostname] = (ip, now + _APP_DNS_CACHE_TTL)
            return ip
    except Exception:
        pass
    for url, hdrs in (
        (f"https://1.1.1.1/dns-query?name={hostname}&type=A", {"accept": "application/dns-json", "Host": "cloudflare-dns.com"}),
        (f"https://8.8.8.8/resolve?name={hostname}&type=A", {"accept": "application/json"}),
    ):
        try:
            cli = _get_app_http_client()
            resp = await cli.get(url, headers=hdrs, timeout=2.5)
            if resp.status_code == 200:
                answers = resp.json().get("Answer", [])
                ips = [a["data"] for a in answers if a.get("type") == 1]
                if ips:
                    ip = ips[0]
                    _APP_DNS_CACHE[hostname] = (ip, now + _APP_DNS_CACHE_TTL)
                    return ip
        except Exception:
            pass
    return hostname


def optimize_tcp_socket(sock: socket.socket):
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except Exception:
        pass


def optimize_udp_socket(sock: socket.socket):
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 262144)
    except Exception:
        pass


# ==================== PROTOBUF & CRYPTO PRIMITIVES ====================
def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    res = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


def decode_varint(data: bytes, offset: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
        if shift > 64:
            return None, offset
    return None, offset


def decode_protobuf_dict(data: bytes) -> dict:
    result: Dict[str, Any] = {}
    offset = 0
    while offset < len(data):
        tag, offset = decode_varint(data, offset)
        if tag is None:
            break
        wire_type = tag & 0x07
        field_num = str(tag >> 3)
        if wire_type == 0:
            val, offset = decode_varint(data, offset)
            result[field_num] = {"type": "int", "data": val}
        elif wire_type == 2:
            length, offset = decode_varint(data, offset)
            if length is None or offset + length > len(data):
                break
            val_bytes = data[offset:offset + length]
            offset += length
            try:
                result[field_num] = {"type": "str", "data": val_bytes.decode("utf-8")}
            except Exception:
                result[field_num] = {"type": "bytes", "data": val_bytes}
        else:
            break
    return result


def decode_protobuf_2(data: bytes) -> dict:
    try:
        from protobuf_decoder.protobuf_decoder import Parser
        parsed = Parser().parse(data)
        out = {}
        for f in parsed:
            val = getattr(f, "data", None) or getattr(f, "value", None)
            out[f.id] = {"data": val}
        return out
    except Exception:
        return {}


def _raw_fields_multi(buf: bytes) -> dict:
    out: Dict[int, list] = {}
    pos = 0
    n = len(buf)
    while pos < n:
        tag = 0
        shift = 0
        while pos < n:
            b = buf[pos]
            pos += 1
            tag |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
            if shift > 63:
                return out
        fn = tag >> 3
        wt = tag & 7
        if fn <= 0:
            return out
        if wt == 0:
            val = 0
            shift = 0
            while pos < n:
                b = buf[pos]
                pos += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            out.setdefault(fn, []).append(("varint", val))
        elif wt == 1:
            if pos + 8 > n:
                return out
            pos += 8
        elif wt == 2:
            ln = 0
            shift = 0
            while pos < n:
                b = buf[pos]
                pos += 1
                ln |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if ln < 0 or pos + ln > n:
                return out
            out.setdefault(fn, []).append(("bytes", buf[pos:pos + ln]))
            pos += ln
        elif wt == 5:
            if pos + 4 > n:
                return out
            pos += 4
        else:
            return out
    return out


def _extract_member_glory(raw_bytes: bytes) -> Dict[str, int]:
    res: Dict[str, int] = {}
    if not raw_bytes or len(raw_bytes) < 6:
        return res
    for off in (0, 64, 48, 32, 16):
        if len(raw_bytes) <= off + 4:
            continue
        chunk = raw_bytes[off:]
        try:
            pb = infoClan_pb2.GuildInfoResponse()
            pb.ParseFromString(chunk)
            if pb.members:
                for m in pb.members:
                    muid = str(getattr(m.basicInfo, "uid", 0) or 0)
                    if muid and muid != "0":
                        res[muid] = int(getattr(m, "weeklyActivity", 0) or getattr(m, "contribution", 0) or getattr(m, "totalActivity", 0) or 0)
                if res:
                    return res
        except Exception:
            pass
        try:
            top = _raw_fields_multi(chunk)
            for fn in (1, 2):
                for wt, val in top.get(fn, []):
                    if wt != "bytes":
                        continue
                    mf = _raw_fields_multi(val)
                    bi_list = [v for t, v in mf.get(1, []) if t == "bytes"]
                    if not bi_list:
                        continue
                    bi = _raw_fields_multi(bi_list[0])
                    uid_vals = [v for t, v in bi.get(1, []) if t == "varint"]
                    if not uid_vals:
                        continue
                    muid = str(uid_vals[0])
                    if not muid or muid == "0":
                        continue
                    wk = 0
                    for gfn in (10, 13, 11):
                        gvals = [v for t, v in mf.get(gfn, []) if t == "varint"]
                        if gvals and int(gvals[0]) > 0:
                            wk = int(gvals[0])
                            break
                    res[muid] = wk
            if res:
                return res
        except Exception:
            pass
    return res


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for field_num, value in fields.items():
        fn = int(field_num)
        if isinstance(value, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(value))
        elif isinstance(value, str):
            enc = value.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(value, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(value)))
            buf.extend(value)
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(sub)))
            buf.extend(sub)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    sub = create_proto(item)
                    buf.extend(encode_varint((fn << 3) | 2))
                    buf.extend(encode_varint(len(sub)))
                    buf.extend(sub)
    return bytes(buf)


async def aes_encrypt(payload: bytes, key: Any, iv: Any) -> bytes:
    if isinstance(key, str):
        try: key = bytes.fromhex(key)
        except Exception: key = AES_KEY
    elif isinstance(key, dict) and "__bytes_hex__" in key:
        try: key = bytes.fromhex(key["__bytes_hex__"])
        except Exception: key = AES_KEY
    elif not isinstance(key, (bytes, bytearray)) or len(key) != 16:
        key = AES_KEY
    if isinstance(iv, str):
        try: iv = bytes.fromhex(iv)
        except Exception: iv = AES_IV
    elif isinstance(iv, dict) and "__bytes_hex__" in iv:
        try: iv = bytes.fromhex(iv["__bytes_hex__"])
        except Exception: iv = AES_IV
    elif not isinstance(iv, (bytes, bytearray)) or len(iv) != 16:
        iv = AES_IV
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def encrypt_aes(hex_data: str) -> str:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return cipher.encrypt(pad(bytes.fromhex(hex_data), AES.block_size)).hex()


def create_packet(Pk: str, N: str, K: bytes, V: bytes) -> bytes:
    A = encrypt_aes(Pk)
    O = len(A) // 2
    H = hex(O)[2:]
    H = H if len(H) > 1 else "0" + H
    data = N + "0" * (8 - len(H)) + H + A
    return bytes.fromhex(data)


async def build_tcp_startup_packet(account_id, token, server_time, key, iv, region="BD", typ="OnLine") -> str:
    uid_hex = f"{int(account_id):016x}"
    ts_hex = f"{int(server_time):08x}"
    enc = (await aes_encrypt(token.encode(), key, iv)).hex()
    enc_len = f"{len(enc)//2:08x}"
    reg = str(region).upper() if region else "BD"
    if typ == "OnLine":
        pfx = "7219" if reg in ("BD", "ID") else ("7214" if reg == "IND" else "7215")
        return f"{pfx}{uid_hex}{ts_hex}00000000{enc_len}{enc}"
    pfx = "9219" if reg in ("BD", "ID") else ("9214" if reg == "IND" else "9215")
    return f"{pfx}{uid_hex}{ts_hex}{enc_len}{enc}"


async def send_keep_alive(region="BD") -> bytes:
    try:
        reg = str(region).upper() if region else "BD"
        return bytes.fromhex("0219" if reg in ("BD", "ID") else ("0214" if reg == "IND" else "0215"))
    except Exception:
        return bytes.fromhex("0219")


# ==================== CGU BR RANK SQUAD PACKETS ====================
_BRR_14_1 = "08FBA33B0522052002041B0222220007000C00010004000547E265AE1080779546762514110104076fa2e8770e748c3f6a68ed75000000ff08080500cacfa16d"
_BRR_14_3 = "0107090a0b120f19202729"
_BRR_14_7 = "1002"
_BRR_14_11 = "0362625351"


def _CGU_br_prefix(region="BD") -> str:
    reg = str(region or "BD").upper()
    if reg == "IND":
        return "0514"
    if reg == "BD":
        return "0519"
    return "0515"


def CGU_create_team(key: bytes, iv: bytes, game_version="1.132.21", region="BD") -> bytes:
    """Create a BR Ranked squad room."""
    reg = str(region or "BD").upper()
    fields = {
        1: 1,
        2: {
            2: bytes.fromhex("01"), 3: 1, 4: 3, 5: "en",
            8: [{1: "IDC2", 3: reg}, {1: "IDC3", 3: reg}, {1: "IDC1", 3: reg}],
            9: 2,
            10: bytes.fromhex("01090a0b1219202729"),
            11: 1, 13: 1,
            14: {
                1: _BRR_14_1,
                2: 181,
                3: bytes.fromhex(_BRR_14_3),
                4: "vYY]", 6: 12,
                7: bytes.fromhex(_BRR_14_7),
                8: str(game_version or "1.132.21"), 9: 6, 10: 1,
                11: b"\x03" + _BRR_14_11.encode(),
            },
            19: 329, 21: bytes.fromhex("374f521955"),
            24: [{1: 3, 2: 394}, {1: 4, 2: 391}, {1: 5, 2: 192},
                 {1: 29, 2: 204}, {1: 22, 2: 120}, {1: 14, 2: 175}, {1: 21}],
        }
    }
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def CGU_join_match(account_id: int, group_id: str, key: bytes, iv: bytes, region="BD", game_version="1.132.21") -> bytes:
    """BR Ranked - join match room packet."""
    reg = str(region or "BD").upper()
    fields = {
        1: 4,
        2: {
            1: int(account_id), 3: int(account_id),
            4: bytes.fromhex("0107090a0b120f19202729"), 8: 1,
            9: {
                1: _BRR_14_1,
                2: 235, 3: {14: 80, 11: 86}, 4: "{Y\\R", 6: 13, 7: {2: 4},
                8: str(game_version), 9: 2, 10: 1, 11: "0362625351"
            },
            10: str(group_id), 11: {1: "IDC3", 2: 107, 3: reg},
            13: "en", 16: "374f5219", 20: {1: 21}, 23: "a_6534489873065906362",
            24: "https://dl-sg-production.freefiremobile.com/", 27: {1: 2, 2: 4}
        }
    }
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def CGU_start_match(account_id: int, key: bytes, iv: bytes, region="BD") -> bytes:
    """BR Ranked - leader starts matchmaking."""
    reg = str(region or "BD").upper()
    fields = {1: 9, 2: {1: int(account_id), 7: {1: "IDC3", 2: 410, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def CGU_get_team(account_id: int, key: bytes, iv: bytes) -> bytes:
    """BR Ranked - refresh squad state."""
    return create_packet(create_proto({1: 72, 2: {1: int(account_id)}}).hex(), "0515", key, iv)


def invite_player_in_team(target_uid: int, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 2, 2: {1: int(target_uid), 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def accept_team_invite(target_uid: int, group_id: str, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 3, 2: {1: int(target_uid), 2: str(group_id), 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def ready_for_game(uid: int, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 5, 2: {1: int(uid), 2: 1, 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _CGU_br_prefix(reg), key, iv)


def team_fresh(account_id: int, key: bytes, iv: bytes) -> bytes:
    fields = {1: 17, 2: {1: int(account_id)}}
    return create_packet(create_proto(fields).hex(), "0515", key, iv)


def start_match_team(account_id: int, key: bytes, iv: bytes, region="BD") -> bytes:
    return CGU_start_match(account_id, key, iv, region)


# ==================== BATTLE ROYALE START PACKET ====================
BR_HEX = (
    "080112ac0d0a0101100f3a0a0a04494443311a0242443a0a0a04494443321a0242443a0a0a04494443331a024244"
    "40064a0901090a0b1219202729580162bd0c0a800130384642413333423433323244433232303230333230303132"
    "32323130303031303038453030303330303841303032344235383634394234313330324437423434363736323531"
    "34303030313034303765306130643834383065373438633366366161303439643430303030303066663038306130"
    "353031636163666131366410c6011ab9037e585c541303054d51000b5c545102560057050309525a085207085303"
    "0057550101545600000b051204014f7d5c4045491a051d04191009034c01567c77025a6842627e7a63494477675b"
    "79770e7708647b007c7c081302447b5d635174567c4f7f677f76565074744c5a7b515c5a5b515063450812535f5d"
    "4c1e63791d754541044c646a6640014346504b594564134b7849470b6c7e7d5b466a1e46090d1104024908595078"
    "5761007e7e45067e410f5e0066567e427f520502734b000c130a494502601c5362621e6a0b71426f5a405343795a"
    "49197b1a5a4840790c13034c197349517642174051597f5c6f4342435e5a030008644a05435c790e1b084c606973"
    "791e40646217505d687b484c7f707a185269057943400005081302004d0700640a007370405d714943584261057a"
    "6655016c70797c6a7f7c0c16034f701a015563610475431b015e0558670553401a5a037413771b66000f16054956"
    "4a7f50477b697304606c0541696876046346561e464a047f74750c1300054d447705135059437e5579435e65674a"
    "434500074a7b0240597c4f700d12054e5a4746597b5e5f5b704250405c1e64745041537b61451a08616a44052204"
    "7b5f5d5d300c3a1a1101404b4202020201041511647b7163746e7c5b57725d5550534207312e3133322e39480650"
    "015ab1050362625351"
)


async def start_game_battle_royale(region: str, client_version: str, writer: asyncio.StreamWriter, key: bytes, iv: bytes):
    packet = bytes.fromhex(BR_HEX)
    try:
        proto = CGUFF_pb2.StartMatch()
        proto.ParseFromString(packet)
        if hasattr(proto, "main") and hasattr(proto.main, "region_list") and len(proto.main.region_list) > 0:
            proto.main.region_list[0].region = region
            if len(proto.main.region_list) > 1:
                proto.main.region_list[1].region = region
        if hasattr(proto, "main") and hasattr(proto.main, "client_version"):
            proto.main.client_version.remote_version = client_version
        packet = proto.SerializeToString()
    except Exception:
        pass

    enc = (await aes_encrypt(packet, key, iv)).hex()
    plen = len(enc) // 2
    hl = hex(plen)[2:]
    hl = hl if len(hl) > 1 else "0" + hl
    reg = str(region or "BD").upper()
    pfx = "0319" if reg == "BD" else ("0314" if reg == "IND" else "0315")
    final = bytes.fromhex(pfx + "0" * (8 - len(hl)) + hl + enc)
    writer.write(final)
    await writer.drain()
    bot_state.log(f"[SEARCH] BR Search Sent ({plen}B | Region: {reg})", "info")


# ==================== CLAN / GUILD JOIN ====================
def _create_clan_payload(clan_id: str) -> Optional[bytes]:
    try:
        raw = encode_varint(0x08) + encode_varint(int(clan_id))
        return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(raw, AES.block_size))
    except Exception:
        return None


async def join_clan(jwt_token: str, clan_id: str, region: str = "BD", server_url: Optional[str] = None) -> Tuple[bool, str]:
    try:
        payload = _create_clan_payload(clan_id)
        if not payload:
            return False, "Payload construction failed"
        base_url = _normalize_server_url(server_url, region)
        url = f"{base_url}/RequestJoinClan"
        hdrs = {
            "Expect": "100-continue",
            "Authorization": f"Bearer {jwt_token}",
            "X-Unity-Version": "2018.4.12f1",
            "X-GA": "v1 1",
            "ReleaseVersion": "OB55",
            "Content-Type": "application/octet-stream",
            "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 11; SM-A305F)",
            "Host": base_url.replace("https://", "").replace("http://", "").split("/")[0],
            "Connection": "Keep-Alive",
        }
        conn = aiohttp.TCPConnector(family=socket.AF_INET)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=12)) as session:
            async with session.post(url, headers=hdrs, data=payload) as resp:
                if resp.status == 200:
                    bot_state.log(f"[CLAN] Join Request Sent for Guild {clan_id} ({region})", "success")
                    return True, ""
                text = await resp.text()
                return False, text[:100]
    except Exception as e:
        return False, str(e)


async def join_accounts_to_guild(accounts: list, clan_id: str, region: str, prog=None) -> dict:
    """Join every generated account to the guild with xc.py (parallel, up to 200 at once)."""
    guild_id = str(clan_id or "").strip()
    empty = {"processed": 0, "success": 0, "failed": 0, "total": 0, "elapsed": 0.0}
    if not guild_id.isdigit():
        if prog:
            prog(f"[JOIN] Skipped: Guild ID '{guild_id}' is not numeric")
        return dict(empty, skipped=True)

    records = []
    for a in accounts or []:
        jwt = str(a.get("jwt_token") or a.get("token") or "")
        if not jwt:
            continue
        records.append({
            "jwt": jwt,
            "account_id": str(a.get("account_id") or a.get("uid") or "?"),
            "nickname": str(a.get("name") or a.get("nickname") or "?"),
            "region": str(region or "BD").upper(),
            "server_url": a.get("server_url") or "",
        })
    if not records:
        if prog:
            prog("[JOIN] Skipped: no account JWT available")
        return dict(empty, skipped=True)

    try:
        stats = await _run_bulk_join(guild_id, records)
    except Exception as e:
        if prog:
            prog(f"[JOIN] Error: {e}")
        return dict(empty, error=str(e))

    if prog:
        _why = str(stats.get("last_error") or "").strip()
        prog(f"[JOIN] Sent guild {guild_id} join for {stats.get('processed', 0)} accounts "
             f"(\u2705 {stats.get('success', 0)} ok, \u274c {stats.get('failed', 0)} failed)"
             + (f" · server reply: {_why}" if _why else ""))

    # Confirm real membership, and push again for the accounts that are still outside.
    in_guild = await _verify_guild_members(guild_id, region, records, stats, prog)
    stats["in_guild"] = in_guild

    for r in records:
        uid = r["account_id"]
        if uid in bot_state.accounts and uid in (stats.get("member_ids") or set()):
            bot_state.accounts[uid]["join_sent"] = True
            bot_state.accounts[uid]["in_guild"] = True
    stats.pop("member_ids", None)
    return stats


async def _run_bulk_join(guild_id: str, records: list) -> dict:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: xc.bulk_join(
            int(guild_id), records,
            workers=min(xc.MAX_WORKERS, max(1, len(records))),
            quiet=True,
        ),
    )


async def _guild_member_ids(clan_id: str, region: str) -> set:
    """Real member account ids of the guild, straight from the game server."""
    try:
        await fetch_clan_info_live(clan_id, region=region, force=True)
        hist = _load_clan_history()
        ch = hist.get(str(clan_id), {}) or {}
        return set(str(k) for k in (ch.get("member_glory") or {}).keys())
    except Exception:
        return set()


async def _verify_guild_members(guild_id: str, region: str, records: list, stats: dict, prog=None) -> int:
    """Rejoin accounts that are not members yet, up to 2 extra rounds. Returns member count."""
    member_ids = set()
    for attempt in range(1, 3):
        await asyncio.sleep(6)
        member_ids = await _guild_member_ids(guild_id, region)
        if not member_ids:
            if prog:
                prog("[JOIN] Guild member list not available, skipping verify")
            return 0
        missing = [r for r in records if str(r["account_id"]) not in member_ids]
        if prog:
            prog(f"[JOIN] Verify {attempt}: {len(member_ids)} members in guild, "
                 f"{len(records) - len(missing)}/{len(records)} of our bots inside")
        if not missing:
            break
        if attempt == 2:
            break
        try:
            again = await _run_bulk_join(guild_id, missing)
            stats["success"] = int(stats.get("success", 0)) + int(again.get("success", 0) or 0)
            stats["failed"] = max(0, int(stats.get("failed", 0)) - int(again.get("success", 0) or 0))
        except Exception:
            pass

    stats["member_ids"] = member_ids
    ours = sum(1 for r in records if str(r["account_id"]) in member_ids)
    if prog:
        prog(f"[JOIN] Guild {guild_id}: {ours}/{len(records)} bots confirmed inside")
    return ours


# ==================== UDP MATCH RUNNER (BATTLE ROYALE) ====================
async def uleb_encode(n: int) -> bytes:
    res = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


async def zigzag_encode_signed(n: int) -> bytes:
    val = (n << 1) ^ (n >> 31)
    return await uleb_encode(val & 0xFFFFFFFF)


async def has_ssan_zig(n: int) -> bytes:
    return await uleb_encode(n)


async def tea_enc(v0: int, v1: int, k0: int, k1: int, k2: int, k3: int) -> Tuple[int, int]:
    delta = 0x9E3779B9
    s = 0
    MASK = 0xFFFFFFFF
    for _ in range(32):
        s = (s + delta) & MASK
        v0 = (v0 + ((((v1 << 4) & MASK) + k0) ^ ((v1 + s) & MASK) ^ (((v1 >> 5) & MASK) + k1))) & MASK
        v1 = (v1 + ((((v0 << 4) & MASK) + k2) ^ ((v0 + s) & MASK) ^ (((v0 >> 5) & MASK) + k3))) & MASK
    return v0, v1


async def tea_cbc_encrypt(padded: bytes, key_bytes: bytes) -> bytes:
    k = struct.unpack(">4I", key_bytes[:16])
    blocks = [padded[i:i + 8] for i in range(0, len(padded), 8)]
    out = bytearray()
    iv0 = iv1 = 0
    for blk in blocks:
        v0, v1 = struct.unpack(">2I", blk)
        v0 ^= iv0
        v1 ^= iv1
        ev0, ev1 = await tea_enc(v0, v1, *k)
        out += struct.pack(">2I", ev0, ev1)
        iv0, iv1 = ev0, ev1
    return bytes(out)


async def crc7_buff(crc: int, buf: bytes) -> int:
    for b in buf:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0x8C
            else:
                crc >>= 1
    return crc & 0x7F


async def sv_frame(msg_key: int, layout: list, so: int, cmd: int, oid: Optional[int], flags: int,
                   content: bytes, key: bytes, encrypted: bool = True) -> bytes:
    hdr = bytearray([msg_key, 0, cmd & 0xFF, (cmd >> 8) & 0xFF])
    if oid is not None:
        hdr.append(oid & 0xFF)
    hdr.append(flags & 0xFF)
    tot = len(content)
    hdr.extend([tot & 0xFF, (tot >> 8) & 0xFF])
    raw = bytes(hdr) + content
    pad_len = (8 - (len(raw) % 8)) % 8
    padded = raw + bytes([pad_len] * pad_len) if pad_len else raw
    body = await tea_cbc_encrypt(padded, key) if encrypted else padded
    pkt = bytearray([0x5A, 0, len(body) & 0xFF, (len(body) >> 8) & 0xFF]) + body
    pkt[1] = await crc7_buff(0, pkt[2:])
    return bytes(pkt)


async def build_hello_packet(text: str, key: bytes, match_code: Any) -> str:
    content = text.encode("utf-8")
    pkt = await sv_frame(0x5B, [1, 2], 0, 1, 0, 0, content, key, encrypted=True)
    return pkt.hex()


async def build_match_startup_packets(token: str, udp_key: str, match_code: Any, account_id: Any,
                                      block_val: Any, server_ip="", region="BD",
                                      client_version="1.132.21", access_token="") -> Tuple[str, str]:
    token = token.strip()
    key_bytes = bytes.fromhex(udp_key)
    code_digits = [int(ch) for ch in str(match_code).strip() if ch.isdigit()] or [3, 0, 1, 4, 2]
    thunder_jwt = token[:660] if len(token) > 660 else token
    sharma_jwt = token[660:] if len(token) > 660 else ""
    eth = thunder_jwt.encode() if isinstance(thunder_jwt, str) else thunder_jwt
    esh = sharma_jwt.encode() if isinstance(sharma_jwt, str) else sharma_jwt
    garena420 = await has_ssan_zig(len(eth)) + eth

    reg = str(region or "BD").upper()
    csoversea_block = bytes.fromhex(
        "ca0163736f7665727365612e7374726f6e67686f6c642e66726565666972656d6f62696c652e636f6d"
        "3b302e302e302e303b33342e3132362e37362e34353b33342e38372e3137372e31343b33342e38372e"
        "3137302e3233303b33352e3138352e3138332e35370000000000000100000000000000000000000001"
        "0000ae0600000100000000030200e4fbd3e4b0bea5df110200"
    )
    mid = bytes.fromhex("0000000001000102030101") + await has_ssan_zig(len(reg)) + reg.encode()
    mid += bytes.fromhex("0001030001000004")
    mid += await has_ssan_zig(len(client_version)) + client_version.encode()
    mid += await has_ssan_zig(len("2019121229")) + b"2019121229"
    mid += csoversea_block
    clean_ip = server_ip.split(":")[0] if server_ip else "0.0.0.0"
    mid += await has_ssan_zig(len(clean_ip)) + clean_ip.encode()
    if access_token:
        ca = access_token.strip()
        mid += await has_ssan_zig(len(ca)) + ca.encode()
    mid += await has_ssan_zig(len(esh)) + esh

    acc_int = int(account_id) if str(account_id).isdigit() else 0
    blk_int = int(block_val) if str(block_val).isdigit() else 0
    tg = (
        await uleb_encode(acc_int) + await uleb_encode(blk_int) +
        await uleb_encode(1) + await uleb_encode(BR_MODE_ID) +
        await uleb_encode(blk_int) + await uleb_encode(BR_MAP_ID) + mid
    )

    process = await sv_frame(0x5E, code_digits, 2, 447, 0, 1, garena420, key_bytes)
    loading = await sv_frame(0x5A, code_digits, 2, 448, 1, 1, tg, key_bytes)
    return process.hex(), loading.hex()


async def play_game(server_ip_port: str, thunder: str, sharma: str, udp_key: str, match_code: Any,
                    account_id: Any, player_region: str, client_version: str,
                    key: bytes, iv: bytes, match_index: int, on_match_complete=None):
    """
    Asynchronous UDP match session for Free Fire Battle Royale.
    Delivers handshake, anti-AFK fire, ping, detects match finish, and increments glory.
    """
    t0 = time.time()
    sock = None
    uid_str = str(account_id)
    completed = False
    stop_event = asyncio.Event()

    try:
        if ":" not in server_ip_port:
            bot_state.log(f"[MATCH #{match_index}] Invalid server: {server_ip_port}", "error")
            return
        ip, port_s = server_ip_port.split(":", 1)
        port = int(port_s)
        rip = await resolve_host_cloudflare(ip)
        loop = asyncio.get_event_loop()

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", 0))
        except Exception:
            pass
        optimize_udp_socket(sock)
        sock.setblocking(False)

        udp_key_bytes = bytes.fromhex(udp_key)
        hello_hex = await build_hello_packet(f"{account_id}_2585", udp_key_bytes, match_code)
        await loop.sock_sendto(sock, bytes.fromhex(hello_hex), (rip, port))

        bot_state.log(f"[MATCH #{match_index}] UDP Handshake -> {server_ip_port} (DNS: {rip})", "info")

        # Deliver thunder (CMD 447) and sharma (CMD 448)
        await asyncio.sleep(0.3)
        await loop.sock_sendto(sock, bytes.fromhex(thunder), (rip, port))
        await asyncio.sleep(0.2)
        await loop.sock_sendto(sock, bytes.fromhex(sharma), (rip, port))
        bot_state.log(f"[MATCH #{match_index}] Startup Packets Delivered", "success")

        # UDP KeepAlive Ping loop
        async def keepalive_loop():
            while not stop_event.is_set():
                try:
                    ping_pkt = await sv_frame(0x6D, [1, 2], 0, 1, 0, 0, b"\x01", udp_key_bytes)
                    await loop.sock_sendto(sock, ping_pkt, (rip, port))
                except Exception:
                    pass
                await asyncio.sleep(3.0)

        # Anti-AFK Fire action loop
        async def anti_afk_loop():
            while not stop_event.is_set():
                try:
                    await asyncio.sleep(random.uniform(2.0, 4.0))
                    fire_pkt = await sv_frame(0x68, [1, 2], 0, 104, 0, 0, b"\x01\x00", udp_key_bytes)
                    await loop.sock_sendto(sock, fire_pkt, (rip, port))
                except Exception:
                    pass

        ping_task = asyncio.create_task(keepalive_loop())
        afk_task = asyncio.create_task(anti_afk_loop())

        last_activity = time.time()
        while time.time() - t0 < MAX_MATCH_DURATION:
            if bot_state.is_paused(uid_str):
                break
            try:
                resp, _ = await asyncio.wait_for(loop.sock_recvfrom(sock, 65535), timeout=2.0)
                if resp:
                    last_activity = time.time()
                    if len(resp) > 8:
                        # Inspect frame CMD
                        cmd = resp[2] | (resp[3] << 8) if len(resp) >= 4 else 0
                        if cmd in [103, 107]:
                            bot_state.log(f"[MATCH #{match_index}] Server Match Finished! (CMD: {cmd})", "success")
                            completed = True
                            await add_glory(1)
                            break
            except asyncio.TimeoutError:
                if time.time() - last_activity > MATCH_IDLE_TIMEOUT:
                    bot_state.log(f"[MATCH #{match_index}] Natural Match Complete (Idle Timeout)", "success")
                    completed = True
                    await add_glory(1)
                    break
            except Exception:
                await asyncio.sleep(0.5)

        stop_event.set()
        ping_task.cancel()
        afk_task.cancel()

    except Exception as e:
        bot_state.log(f"[MATCH #{match_index}] Match error: {e}", "error")
    finally:
        stop_event.set()
        if sock:
            try:
                sock.close()
            except Exception:
                pass
        await _dec_match(uid_str)
        if completed:
            bot_state.increment_match(uid_str)
            if on_match_complete:
                try:
                    asyncio.create_task(on_match_complete())
                except Exception:
                    pass
        rem = await _get_match_count(uid_str)
        bot_state.update_status(uid_str, "IN_MATCH" if rem > 0 else "ONLINE", rem)


# ==================== AUTHENTICATION & LOGIN WORKFLOW (LEVEL-UP-OUT) ====================
_VER_CACHE: Optional[Tuple[str, str, str]] = None
_VER_CACHE_TIME: float = 0.0

async def _get_version_config_cached() -> Tuple[str, str, str]:
    global _VER_CACHE, _VER_CACHE_TIME
    if _VER_CACHE and (time.time() - _VER_CACHE_TIME) < 7200.0:
        return _VER_CACHE
    try:
        cli = _get_app_http_client()
        r = await cli.get(
            "https://version.ggwhitehawk.com/live/ver.php"
            "?version=1.132.21&lang=hi&device=android&channel=android"
            "&appstore=googleplay&region=BD&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
        )
        if r.status_code == 200:
                d = r.json()
                # OB56 update: the login server still accepts OB55 headers, OB56 returns 500.
                rel = "OB55"
                cv = d.get("remote_version") or "1.132.21"
                su = d.get("server_url") or "https://loginbp.ppmainecoonghj.com/"
                _VER_CACHE = (rel, cv, su)
                _VER_CACHE_TIME = time.time()
                return _VER_CACHE
    except Exception:
        pass
    return ("OB55", "1.132.21", "https://loginbp.ppmainecoonghj.com/")


def _extract_raw_key_iv(resp_bytes: bytes, offset: int = 0) -> Tuple[bytes, bytes]:
    try:
        buf = resp_bytes[offset:]
        pos = 0
        raw_fields = {}
        while pos < len(buf):
            tag, pos = decode_varint(buf, pos)
            if tag is None:
                break
            fn, wt = tag >> 3, tag & 7
            if wt == 0:
                _, pos = decode_varint(buf, pos)
            elif wt == 2:
                ln, pos = decode_varint(buf, pos)
                if ln is None or pos + ln > len(buf):
                    break
                raw_fields[fn] = buf[pos:pos + ln]
                pos += ln
            elif wt == 1:
                pos += 8
            elif wt == 5:
                pos += 4
            else:
                break
        for kf, vf in ((22, 23), (24, 25), (6, 7)):
            k = raw_fields.get(kf)
            v = raw_fields.get(vf)
            if isinstance(k, (bytes, bytearray)) and len(k) == 16 and isinstance(v, (bytes, bytearray)) and len(v) == 16:
                return bytes(k), bytes(v)
    except Exception:
        pass
    return AES_KEY, AES_IV


async def get_payload(access_token: str, open_id: str, platform: Any, version: str,
                      lang_code="en", region="BD", uid_hint: Optional[str] = None) -> Tuple[bytes, bytes]:
    dev = _get_device_for_uid(str(uid_hint or open_id))
    return build_login_and_data_payloads(
        access_token, open_id, platform, version, lang_code=lang_code, region=region,
        client_ip=dev.get("client_ip"), device_id=dev.get("unique_device_id")
    )


async def gl_major_login(payload: bytes, login_url: str, release_version: str) -> Optional[Any]:
    url = f"{login_url.rstrip('/')}/MajorLogin"
    hdrs = {
        "Host": "loginbp.ppmainecoonghj.com",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": "Bearer ",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release_version,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
    }
    _BAN_STATUS = {2, 3, 8, 9, 10, 14, 15}
    _BAN_WORDS = ("protection bypass", "ban", "suspend", "frozen", "freeze", "terminated", "block", "disabled", "restricted")
    try:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        conn = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=12)) as s:
            async with s.post(url, headers=hdrs, data=payload) as r:
                if r.status != 200:
                    return None
                resp_bytes = await r.read()
                low_raw = resp_bytes.decode("latin1", errors="ignore").lower()
                if any(w in low_raw for w in ("protection bypass", "suspended", "account banned")):
                    return "BANNED"
                best = None
                best_score = -1
                best_off = 0
                for off in [0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20]:
                    if off >= len(resp_bytes):
                        continue
                    cb = resp_bytes[off:]
                    cand = decode_protobuf_dict(cb)
                    if not cand:
                        continue
                    keys = set(cand.keys())
                    has_jwt = ("8" in keys) or (8 in keys)
                    has_url = ("10" in keys) or (10 in keys)
                    if not has_jwt:
                        st = cand.get("2", {}).get("data") if isinstance(cand.get("2"), dict) else cand.get("2")
                        msg = cand.get("5", {}).get("data") if isinstance(cand.get("5"), dict) else cand.get("5")
                        if st in _BAN_STATUS or (msg and any(w in str(msg).lower() for w in _BAN_WORDS)):
                            return "BANNED"
                    score = len(cand) + (100 if has_jwt else 0) + (50 if has_url else 0)
                    if score > best_score:
                        best = cand
                        best_score = score
                        best_off = off
                    if has_jwt and has_url:
                        break
                if best:
                    ak, iv = _extract_raw_key_iv(resp_bytes, best_off)
                    best["__AES_AK__"] = ak
                    best["__IV_I__"] = iv
                return best
    except Exception:
        return None


async def gl_get_login_data(payload: bytes, jwt_token: str, server_url: str, release_version: str) -> Optional[dict]:
    _base = (server_url or "https://clientbp.ppmainecoonghj.com").rstrip("/")
    url = f"{_base}/GetLoginData"
    _host = _base.replace("https://", "").replace("http://", "").split("/")[0] or "clientbp.ppmainecoonghj.com"
    hdrs = {
        "Host": _host,
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt_token}",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release_version,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
    }
    try:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        conn = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.post(url, headers=hdrs, data=payload) as r:
                if r.status != 200:
                    return None
                content = await r.read()
                for off in [0, 64, 48, 32, 80, 16, 128, 8]:
                    if off >= len(content):
                        continue
                    cand = decode_protobuf_dict(content[off:])
                    if cand and len(cand) >= 3:
                        return cand
        return None
    except Exception:
        return None


async def process_account_uid_pass(uid: str, password: str, region_override: Optional[str] = None) -> Optional[Any]:
    cached = cache_get(str(uid))
    if cached:
        return cached

    region = (region_override or "BD").upper()

    # Fast-path: Check accounts.json for freshly generated account token
    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                acc_list = json.load(f)
                if isinstance(acc_list, list):
                    for acc in acc_list:
                        if str(acc.get("uid")) == str(uid) and acc.get("jwt_token"):
                            ak = acc.get("aes_ak")
                            if isinstance(ak, str) and ak:
                                try: ak = bytes.fromhex(ak)
                                except Exception: ak = AES_KEY
                            elif not isinstance(ak, (bytes, bytearray)):
                                ak = AES_KEY
                            iv = acc.get("iv_i")
                            if isinstance(iv, str) and iv:
                                try: iv = bytes.fromhex(iv)
                                except Exception: iv = AES_IV
                            elif not isinstance(iv, (bytes, bytearray)):
                                iv = AES_IV
                            account_data = {
                                "uid": str(uid),
                                "password": password or str(acc.get("password")),
                                "account_id": str(acc.get("account_id") or uid),
                                "nickname": acc.get("name") or f"NXKHIL_{str(uid)[-4:]}",
                                "region": (region_override or acc.get("region") or region).upper(),
                                "level": int(acc.get("level", 2) or 2),
                                "exp": int(acc.get("exp", 48) or 48),
                                "likes": int(acc.get("likes", 0) or 0),
                                "token": acc["jwt_token"],
                                "server_url": acc.get("server_url") or "https://clientbp.ppmainecoonghj.com",
                                "functional_addrs": acc.get("functional_addrs") or "202.81.106.94:39699",
                                "informational_addrs": acc.get("informational_addrs") or "202.81.106.13:39801",
                                "access_token": acc.get("access_token", ""),
                                "aes_ak": ak,
                                "iv_i": iv,
                                "server_time": int(acc.get("server_time") or time.time()),
                            }
                            cache_set(str(uid), account_data)
                            return account_data
        except Exception:
            pass

    release_v, app_version, login_url = await _get_version_config_cached()
    _BAN_CODES = {1013, 1014, 1015, 10013, 10014, 10015, 4026531857}
    _BAN_WORDS = ("ban", "suspend", "frozen", "freeze", "terminated", "blocked", "disabled", "restricted")

    try:
        # 1. Grant Token (LEVEL-UP-OUT path with ban check)
        access_token = open_id = None
        platform = 4
        cli = _get_app_http_client()
        if True:
            hdrs_grant = {
                "Host": "100067.connect.garena.com",
                "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; SM-G998B Build/SP1A.210812.016)",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "close",
            }
            grant_data = {
                "uid": str(uid),
                "password": password,
                "response_type": "token",
                "client_type": "2",
                "client_secret": HEX_KEY,
                "client_id": "100067",
            }
            for attempt in range(4):
                resp = await cli.post("https://100067.connect.garena.com/oauth/guest/token/grant", headers=hdrs_grant, data=grant_data)
                if resp.status_code == 403:
                    return "BANNED"
                if resp.status_code == 200:
                    rj = resp.json()
                    open_id = rj.get("open_id")
                    access_token = rj.get("access_token")
                    platform = rj.get("platform", 4)
                    if open_id and access_token:
                        break
                    ec = rj.get("error_code") or rj.get("code") or rj.get("errno")
                    em = str(rj.get("error_message") or rj.get("msg") or "").lower()
                    if (ec in _BAN_CODES) or any(w in em for w in _BAN_WORDS):
                        return "BANNED"
                if resp.status_code == 429:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                await asyncio.sleep(0.4)

            if not (open_id and access_token):
                return None

            # 2. Persistent Device + MajorLogin & GetLoginData Payloads
            dev = _get_device_for_uid(str(uid))
            major_payload, login_payload = build_login_and_data_payloads(
                access_token, open_id, platform, app_version, region=region,
                client_ip=dev.get("client_ip"), device_id=dev.get("unique_device_id")
            )
            res_json = await gl_major_login(major_payload, login_url, release_v)
            if res_json == "BANNED":
                return "BANNED"
            if not res_json:
                return None

            def _gd(rj, k):
                v = rj.get(str(k))
                if isinstance(v, dict) and "data" in v:
                    return v["data"]
                if k in rj and not isinstance(rj[k], dict):
                    return rj[k]
                return None

            jwt_token = _gd(res_json, 8)
            region_res = _gd(res_json, 2) or region
            server_url_raw = _normalize_server_url(_gd(res_json, 10), region_res)
            account_id = _gd(res_json, 1)
            server_time = _gd(res_json, 21)
            aes_ak = res_json.get("__AES_AK__") or AES_KEY
            iv_i = res_json.get("__IV_I__") or AES_IV

            if not jwt_token:
                return None

            # 3. GetLoginData (real functional_addrs, informational_addrs, level, exp, nickname)
            ld_res = await gl_get_login_data(login_payload, jwt_token, server_url_raw, release_v)
            def _gf(k, d=None):
                if not ld_res:
                    return d
                v = ld_res.get(str(k))
                if isinstance(v, dict) and "data" in v:
                    return v["data"]
                return v if v is not None else d

            nickname = _gf(4) or f"NXKHIL_{str(uid)[-4:]}"
            level = int(_gf(6, 1) or 1)
            exp = int(_gf(7, 0) or 0)
            likes = int(_gf(8, 0) or 0)
            func_addrs = _gf(14) or "202.81.106.94:39699"
            info_addrs = _gf(32) or "202.81.106.13:39801"

            account_data = {
                "uid": str(uid),
                "password": password,
                "account_id": str(account_id or uid),
                "nickname": nickname,
                "region": str(region_res or region).upper(),
                "level": level,
                "exp": exp,
                "likes": likes,
                "token": jwt_token,
                "server_url": server_url_raw,
                "functional_addrs": func_addrs,
                "informational_addrs": info_addrs,
                "access_token": access_token,
                "aes_ak": aes_ak,
                "iv_i": iv_i,
                "server_time": int(server_time) if (server_time and str(server_time).isdigit()) else int(time.time()),
            }

            cache_set(str(uid), account_data)
            return account_data

    except Exception as e:
        bot_state.log(f"Login error for {uid}: {e}", "error")
        return None


async def refresh_account_profile(account_data_or_uid: Any):
    try:
        uid = account_data_or_uid.get("uid") if isinstance(account_data_or_uid, dict) else str(account_data_or_uid)
        bot_state.log(f"Refreshing account profile: {uid}", "info")
    except Exception:
        pass


# ==================== ACCOUNT WORKER & SQUAD COORDINATION ====================
async def run_account_worker(account_data: dict, auth_uid: str, region_override: Optional[str] = None,
                             clan_override: Optional[str] = None, group_id: str = "default"):
    uid_str = str(account_data["uid"])
    account_id = str(account_data.get("account_id") or uid_str)
    region = (region_override or account_data.get("region") or "BD").upper()

    bot_state.register_account(
        uid=uid_str,
        nickname=account_data.get("nickname", f"NXKHIL_{uid_str[-4:]}"),
        region=region,
        level=account_data.get("level", 1),
        exp=account_data.get("exp", 0),
        likes=account_data.get("likes", 0),
        token=account_data.get("token"),
        auth_uid=auth_uid,
    )

    # Auto Join Clan / Guild if specified
    clan_id = clan_override or os.environ.get("AUTO_JOIN_CLAN_ID", "")
    if clan_id and account_data.get("token"):
        asyncio.create_task(join_clan(account_data["token"], clan_id))

    # Initialize Team Group State
    if group_id not in _team_states:
        _team_states[group_id] = {
            "lock": asyncio.Lock(),
            "members_lock": asyncio.Lock(),
            "peers": {},
            "members": set(),
            "leader_uid": None,
            "group_id": group_id,
            "team_code": None,
            "status": "LOBBY",
        }

    team_state = _team_states[group_id]
    key = account_data.get("aes_ak", AES_KEY)
    iv = account_data.get("iv_i", AES_IV)

    play_matches = []

    # Team coordinator for Squad Leader
    async def _team_coordinator(writer: asyncio.StreamWriter):
        try:
            deadline = time.time() + TEAM_PEER_WAIT_TIMEOUT
            while time.time() < deadline:
                async with team_state["lock"]:
                    n = len(team_state["peers"])
                if n >= TEAM_BOTS or bot_state.is_paused(uid_str):
                    break
                await asyncio.sleep(0.05)

            async with team_state["lock"]:
                is_leader = (team_state["leader_uid"] == uid_str)
                peers_copy = dict(team_state["peers"])

            if not is_leader:
                return

            bot_state.log(f"[TEAM {group_id}] {uid_str} is Squad Leader! Creating BR squad...", "success")
            await asyncio.sleep(TEAM_READY_DELAY)

            # Send CGU BR Ranked Create Team Packet
            pkt = CGU_create_team(key, iv, region=region)
            if not writer.is_closing():
                writer.write(pkt)
                await writer.drain()

            await asyncio.sleep(TEAM_CREATE_WAIT)

            # Invite other 3 bots in group
            invite_targets = [int(p["account_id"]) for u, p in peers_copy.items() if u != uid_str and str(p.get("account_id")).isdigit()]
            for tuid in invite_targets:
                try:
                    inv = invite_player_in_team(tuid, key, iv, region=region)
                    if not writer.is_closing():
                        writer.write(inv)
                        await writer.drain()
                    bot_state.log(f"[TEAM {group_id}] Invited bot UID {tuid}", "info")
                except Exception:
                    pass
                await asyncio.sleep(0.02)

            # Loop sending ready and match start without spamming active search
            last_start_at = 0.0
            while not bot_state.is_paused(uid_str):
                if (time.time() - last_start_at) >= 3.0:
                    try:
                        rdy = ready_for_game(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(rdy)
                            await writer.drain()
                        await asyncio.sleep(0.15)
                        # Start BR Match
                        sm = CGU_start_match(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(sm)
                            await writer.drain()
                            last_start_at = time.time()
                            bot_state.log(f"[TEAM {group_id}] BR Match Search Started by Leader {uid_str}", "info")
                    except Exception:
                        pass
                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            bot_state.log(f"Coordinator error: {e}", "error")

    # Gateway TCP Loop & Match Listener
    ka_task = None
    coord_task = None
    writer = None
    try:
        addrs = str(account_data.get("functional_addrs") or "202.81.106.94:39699").strip()
        if ":" in addrs:
            server_host, sport_s = addrs.split(":", 1)
            server_port = int(sport_s)
        else:
            server_host = addrs
            server_port = 39699

        rip = await resolve_host_cloudflare(server_host)
        reader, writer = await asyncio.wait_for(asyncio.open_connection(rip, server_port, family=socket.AF_INET), timeout=8.0)
        bot_state.register_writer(uid_str, writer)
        optimize_tcp_socket(writer.get_extra_info("socket"))

        # Send TCP Online startup token packet (identical to CGUFASTGG reference logic)
        tcp_online = await build_tcp_startup_packet(
            account_id=account_id,
            token=account_data.get("token") or "",
            server_time=account_data.get("server_time") or int(time.time()),
            key=key,
            iv=iv,
            region=region,
            typ="OnLine"
        )
        writer.write(bytes.fromhex(tcp_online))
        await writer.drain()

        # Send initial keepalive
        ka = await send_keep_alive(region)
        if ka:
            writer.write(ka)
            await writer.drain()

        bot_state.log(f"[GATEWAY] Connected: {uid_str} (IP: {rip}:{server_port})", "success")
        bot_state.update_status(uid_str, "ONLINE")

        async def _keepalive_loop():
            while not bot_state.is_paused(uid_str):
                await asyncio.sleep(3.0)
                try:
                    if writer and not writer.is_closing():
                        ka_pkt = await send_keep_alive(region)
                        if ka_pkt:
                            writer.write(ka_pkt)
                            await writer.drain()
                except Exception:
                    break

        ka_task = asyncio.create_task(_keepalive_loop())

        async with team_state["lock"]:
            team_state["peers"][uid_str] = {"writer": writer, "account_id": account_id}
            if team_state["leader_uid"] is None or uid_str < str(team_state["leader_uid"]):
                team_state["leader_uid"] = uid_str

        # Launch Squad Coordinator if leader
        coord_task = asyncio.create_task(_team_coordinator(writer))

        # Main read loop (with Free Fire TCP frame reassembly)
        recv_buf = bytearray()
        async def _read_next_frame():
            while True:
                if len(recv_buf) >= 5:
                    if recv_buf[1] == 0:
                        flen = int.from_bytes(recv_buf[2:5], "big")
                        total_len = 5 + flen
                        if 0 < flen <= 65536:
                            while len(recv_buf) < total_len:
                                more = await asyncio.wait_for(reader.read(8192), timeout=2.0)
                                if not more:
                                    return b""
                                recv_buf.extend(more)
                            frame = bytes(recv_buf[:total_len])
                            del recv_buf[:total_len]
                            return frame
                    frame = bytes(recv_buf)
                    recv_buf.clear()
                    return frame
                if recv_buf:
                    try:
                        more = await asyncio.wait_for(reader.read(8192), timeout=0.15)
                        if not more:
                            return b""
                        recv_buf.extend(more)
                        continue
                    except asyncio.TimeoutError:
                        frame = bytes(recv_buf)
                        recv_buf.clear()
                        return frame
                chunk = await asyncio.wait_for(reader.read(8192), timeout=1.0)
                if not chunk:
                    return b""
                recv_buf.extend(chunk)

        while not bot_state.is_paused(uid_str):
            try:
                data = await _read_next_frame()
            except asyncio.TimeoutError:
                continue
            if not data:
                break

            hex_data = data.hex()

            # Handle Team Invite (CMD 0500)
            if hex_data.startswith("05") and len(data) > 10:
                try:
                    # Accept invite if received from leader
                    if team_state["leader_uid"] != uid_str:
                        acc = accept_team_invite(int(team_state["leader_uid"] or 0), group_id, key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(acc)
                            await writer.drain()
                        rdy = ready_for_game(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(rdy)
                            await writer.drain()
                        bot_state.log(f"[TEAM {group_id}] {uid_str} Accepted Squad Invite", "success")
                except Exception:
                    pass
                continue

            # Handle Match Found (CMD 0300)
            if hex_data.startswith("0300") and len(data) >= 150:
                bot_state.log(f"[MATCH FOUND] Gateway dispatched match to {uid_str}!", "success")
                try:
                    body = data[5:]
                    dec = decode_protobuf_dict(body)
                    r5 = dec.get("5", {}).get("data", {}) if isinstance(dec.get("5"), dict) else {}
                    server_ip_port = r5.get("2", {}).get("data")
                    udp_key = r5.get("3", {}).get("data")
                    token = r5.get("4", {}).get("data")
                    match_code = dec.get("42", {}).get("data") or r5.get("42", {}).get("data") or "30142"
                    block_val = r5.get("1", {}).get("data") or 0

                    if server_ip_port and udp_key and token:
                        thunder, sharma = await build_match_startup_packets(
                            token=token,
                            udp_key=udp_key,
                            match_code=match_code,
                            account_id=account_id,
                            block_val=block_val,
                            server_ip=server_ip_port,
                            region=region,
                            client_version="1.132.21",
                        )

                        match_index = await _inc_match(uid_str)
                        bot_state.increment_match_started()
                        bot_state.update_status(uid_str, "IN_MATCH", await _get_match_count(uid_str))

                        new_match = asyncio.create_task(play_game(
                            server_ip_port=server_ip_port,
                            thunder=thunder,
                            sharma=sharma,
                            udp_key=udp_key,
                            match_code=match_code,
                            account_id=account_id,
                            player_region=region,
                            client_version="1.132.21",
                            key=key,
                            iv=iv,
                            match_index=match_index,
                            on_match_complete=lambda: refresh_account_profile(account_data),
                        ))
                        play_matches.append(new_match)
                except Exception as me:
                    bot_state.log(f"Match parsing error: {me}", "error")

        if coord_task and not coord_task.done():
            coord_task.cancel()
        if ka_task and not ka_task.done():
            ka_task.cancel()
        if writer and not writer.is_closing():
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    except Exception as e:
        bot_state.log(f"Worker session error for {uid_str}: {e}", "error")
    finally:
        bot_state.update_status(uid_str, "OFFLINE")
        async with team_state["lock"]:
            team_state["peers"].pop(uid_str, None)


async def account_loop_guest(uid: str, password: str, region_override: Optional[str] = None,
                             clan_override: Optional[str] = None, group_id: str = "default"):
    uid_str = str(uid)
    bot_state.account_workers[uid_str] = asyncio.current_task()
    while True:
        try:
            bot_state.update_status(uid_str, "CONNECTING")
            ad = await process_account_uid_pass(uid_str, password, region_override)
            if ad == "BANNED":
                bot_state.update_status(uid_str, "ERROR")
                bot_state.log(f"[BANNED] Account {uid_str} banned — stopping worker", "error")
                break
            if not ad:
                bot_state.log(f"Login failed for {uid_str}. Retrying in 2s...", "warning")
                await asyncio.sleep(2)
                continue

            bot_state.log(f"[AUTHENTICATED] {uid_str} ({ad.get('nickname')}) | Group: {group_id}", "success")
            await run_account_worker(ad, uid_str, region_override, clan_override, group_id=group_id)
            await asyncio.sleep(0.15)

        except asyncio.CancelledError:
            bot_state.update_status(uid_str, "OFFLINE")
            break
        except Exception as e:
            bot_state.log(f"Loop error for {uid_str}: {e}", "error")
            await asyncio.sleep(1.5)


# ==================== FOUR-ACCOUNT SQUAD CREATION ====================
async def create_four_accounts(region: str, clan_id: str, count: int = 4, password_prefix: str = "NXKHIL", owner_username: Optional[str] = None):
    bot_state.creating = True
    bot_state.create_progress = []
    bot_state.create_meta = {
        "active": True,
        "step": 1,
        "done": 0,
        "total": count,
        "region": region,
        "clan_id": str(clan_id),
        "started_at": time.time(),
        "stage_text": f"Connecting to {region} guest service...",
    }

    def _prog(s: str):
        bot_state.create_progress.append(s)
        bot_state.create_meta["stage_text"] = str(s)
        low = str(s).lower()
        if any(k in low for k in ("generated", "active guest", "account ", "saving", "token")):
            bot_state.create_meta["step"] = max(2, bot_state.create_meta.get("step", 2))
        import re as _re
        m = _re.search(r"(\d+)\s*/\s*(\d+)", str(s))
        if m:
            try:
                bot_state.create_meta["done"] = min(count, int(m.group(1)))
                bot_state.create_meta["step"] = 2
            except Exception:
                pass
        bot_state.log(s, "info")

    try:
        _prog(f"[CGU GENERATOR] Initializing Active Guest Generation ({count} bots, Region: {region})...")
        bot_state.create_meta["step"] = 2
        bot_state.create_meta["stage_text"] = f"Generating accounts · 0 of {count}"
        loop = asyncio.get_running_loop()

        # Generate accounts via AccountGenerator in executor (Active mode: Level 2, 48 EXP)
        accounts = await loop.run_in_executor(
            None,
            lambda: AccountGenerator.generate_batch(
                count=count,
                region=region,
                prefix="NXKHIL",
                active_mode=True,
                callback=_prog
            )
        )

        if not accounts:
            _prog("[ERR] Account generation failed. Please try again.")
            bot_state.create_meta["active"] = False
            return []

        bot_state.create_meta["done"] = len(accounts)
        bot_state.create_meta["step"] = 3
        bot_state.create_meta["stage_text"] = f"Preparing group for clan {clan_id}..."

        # Save to team file
        team_accounts = [
            {
                "uid": str(a["uid"]),
                "password": str(a["password"]),
                "account_id": str(a.get("account_id", "")),
                "nickname": str(a.get("name", "")),
                "jwt_token": str(a.get("jwt_token") or a.get("token") or ""),
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": str(a.get("functional_addrs") or ""),
                "informational_addrs": str(a.get("informational_addrs") or ""),
                "server_time": int(a.get("server_time") or time.time()),
                "aes_ak": a.get("aes_ak", ""),
                "iv_i": a.get("iv_i", "")
            }
            for a in accounts
        ]
        gid = save_team_file(clan_id, region, team_accounts, owner=owner_username)
        _prog(f"[TEAM SAVED] Created Group {gid} ({len(accounts)} bots)")

        # Bulk guild join through xc.py, before matchmaking starts
        _prog(f"[JOIN] Joining {len(accounts)} accounts to guild {clan_id} ...")
        join_stats = await join_accounts_to_guild(accounts, clan_id, region, _prog)
        bot_state.create_meta["join"] = join_stats

        # Pre-seed session cache with active tokens and real session keys (only when JWT exists)
        for a in accounts:
            uid_s = str(a["uid"])
            tok_val = a.get("jwt_token") or a.get("token")
            if not tok_val:
                continue
            ak_val = a.get("aes_ak")
            if isinstance(ak_val, str) and ak_val:
                try: ak_val = bytes.fromhex(ak_val)
                except Exception: ak_val = AES_KEY
            elif not isinstance(ak_val, (bytes, bytearray)):
                ak_val = AES_KEY

            iv_val = a.get("iv_i")
            if isinstance(iv_val, str) and iv_val:
                try: iv_val = bytes.fromhex(iv_val)
                except Exception: iv_val = AES_IV
            elif not isinstance(iv_val, (bytes, bytearray)):
                iv_val = AES_IV

            st_val = int(a.get("server_time") or time.time())

            entry = {
                "uid": uid_s,
                "password": str(a["password"]),
                "account_id": str(a.get("account_id") or uid_s),
                "nickname": str(a.get("name") or a.get("nickname") or f"NXKHIL_{uid_s[-4:]}"),
                "region": region,
                "level": int(a.get("level", 2) or 2),
                "exp": int(a.get("exp", 48) or 48),
                "likes": 0,
                "token": tok_val,
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": a.get("functional_addrs") or ("" if str(region).upper() == "IND" else "202.81.106.94:39699"),
                "informational_addrs": a.get("informational_addrs") or ("" if str(region).upper() == "IND" else "202.81.106.13:39801"),
                "access_token": a.get("access_token"),
                "auth_type": "guest",
                "auth_uid": uid_s,
                "auth_password": str(a["password"]),
                "release_version": "OB55",
                "client_version": "1.132.21",
                "aes_ak": ak_val,
                "iv_i": iv_val,
                "server_time": st_val,
            }
            _existing_c = br_engine.cache_get(uid_s) or cache_get(uid_s)
            if not entry.get("access_token") and isinstance(_existing_c, dict) and _existing_c.get("access_token"):
                entry["access_token"] = _existing_c["access_token"]
            if entry.get("access_token"):
                cache_set(uid_s, entry)
                br_engine.cache_set(uid_s, entry)

        # Launch workers for each bot
        _prog(f"[LAUNCH] Launching {len(accounts)} BR Glory bot workers into lobby...")
        for i, a in enumerate(accounts):
            uid_s = str(a["uid"])
            acc_id_s = str(a.get("account_id") or uid_s)
            bot_state.register_account(
                uid=acc_id_s,
                nickname=str(a.get("name") or a.get("nickname") or f"NXKHIL_{uid_s[-4:]}"),
                region=region,
                level=int(a.get("level", 2) or 2),
                exp=int(a.get("exp", 48) or 48),
                likes=0,
                token=a.get("jwt_token") or a.get("token"),
                auth_uid=uid_s,
                group_id=gid,
                clan_id=str(clan_id),
            )
            bot_state.update_status(acc_id_s, "CONNECTING", 0)
            task = asyncio.create_task(br_engine.account_loop_guest(
                uid_s, a["password"],
                region_override=region, clan_override=clan_id,
                group_id=gid
            ))
            bot_state.account_workers[uid_s] = task
            _prog(f"   [OK] Bot worker {i+1}/{len(accounts)} active (UID: {a['uid']})")

        bot_state.create_meta["stage_text"] = f"Group ready · {len(accounts)}/{count} bots live!"
        _prog(f"[READY] All {len(accounts)} SG BR Rank Glory bots active & matchmaking!")
        return accounts

    except Exception as e:
        _prog(f"[ERR] Error during squad creation: {e}")
        return []
    finally:
        bot_state.creating = False
        bot_state.create_meta["active"] = False


# ==================== WEB HANDLERS & ROUTING ====================
async def serve_index(request):
    path = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>CGU CONTROL CENTER</h1><p>index.html not found</p>", content_type="text/html")


async def serve_dashboard(request):
    path = os.path.join(TEMPLATES_DIR, "dashboard.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>CGU GLORY DASHBOARD</h1><p>dashboard.html not found</p>", content_type="text/html")


async def serve_login(request):
    path = os.path.join(TEMPLATES_DIR, "login.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>CGU GLORY LOGIN</h1><p>login.html not found</p>", content_type="text/html")


async def serve_admin(request):
    path = os.path.join(TEMPLATES_DIR, "admin.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>CGU GLORY ADMIN</h1><p>admin.html not found</p>", content_type="text/html")


GLORY_API_BASE = os.environ.get("GLORY_API_URL", "https://akatsu-production.up.railway.app")
GLORY_API_KEY = os.environ.get("GLORY_API_KEY", "")
_GLORY_ENDPOINTS = {
    "launch": ("/api/v1/launch", "POST"),
    "cluster/launch": ("/api/v1/cluster/launch", "POST"),
    "cluster/status": ("/api/v1/cluster/status", "GET"),
    "cluster/stop": ("/api/v1/cluster/stop", "POST"),
    "info": ("/api/v1/info", "GET"),
    "stop": ("/api/v1/stop", "POST"),
}


async def serve_glory(request):
    path = os.path.join(TEMPLATES_DIR, "glory.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>Glory API</h1><p>glory.html not found</p>", content_type="text/html")


async def api_glory_proxy(request):
    tail = request.match_info.get("tail", "").strip("/")
    if tail not in _GLORY_ENDPOINTS:
        return aiohttp.web.json_response({"ok": False, "error": "Unknown endpoint"}, status=404)
    path, method = _GLORY_ENDPOINTS[tail]
    if request.method != method:
        return aiohttp.web.json_response({"ok": False, "error": f"Use {method}"}, status=405)
    base = (request.headers.get("X-API-Base") or GLORY_API_BASE).strip().rstrip("/")
    key = (request.headers.get("X-API-Key") or GLORY_API_KEY).strip()
    if not base.startswith(("http://", "https://")):
        return aiohttp.web.json_response({"ok": False, "error": "API base URL must start with http:// or https://"}, status=400)
    headers = {"Accept": "application/json", "X-API-Key": key}
    data = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        data = await request.read() or b"{}"
    try:
        timeout = aiohttp.ClientTimeout(total=35)
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.request(method, base + path, headers=headers, data=data, ssl=False) as r:
                text = await r.text()
                status = r.status
    except Exception as exc:
        return aiohttp.web.json_response({"ok": False, "error": f"Could not reach API: {exc}"}, status=502)
    try:
        return aiohttp.web.json_response(json.loads(text), status=status)
    except Exception:
        return aiohttp.web.json_response({"ok": False, "error": (text[:500] or "Empty reply from API")}, status=status)


async def api_ping(request):
    commit = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "").strip()[:7]
    try:
        build_time = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(os.path.getmtime(__file__)))
    except Exception:
        build_time = ""
    return aiohttp.web.json_response({"pong": True, "app": "CGU BR RANK GLORY", "version": "OB55", "commit": commit, "build": build_time})


def _resolve_weekly_baseline(ch: dict, cur_t: int, cur_w: int) -> int:
    """Resolve the initial weekly glory baseline for Started Glory / Was display."""
    if ch.get("weekly_baseline_locked"):
        init_w = int(ch.get("initial_weekly_glory") or 0)
        if init_w > 0:
            return init_w

    init_w = ch.get("initial_weekly_glory")
    if init_w is not None and int(init_w or 0) > 0:
        return int(init_w)

    init_t = int(ch.get("initial_total_glory") or 0)
    if cur_w <= 0:
        return 0

    if cur_t > 0 and cur_t == cur_w and 0 < init_t <= cur_w:
        return init_t

    if init_t > 0 and cur_t >= init_t:
        derived = cur_w - (cur_t - init_t)
        if derived > 0:
            return derived

    nz = [int(p.get("weekly_glory") or 0) for p in (ch.get("history") or []) if int(p.get("weekly_glory") or 0) > 0]
    if nz and nz[0] < cur_w:
        return nz[0]

    return 0


async def api_stats(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    _all_teams = load_all_team_files()
    if _is_admin(s):
        teams_raw = _all_teams
        accs = list(bot_state.accounts.values())
    else:
        teams_raw = [t for t in _all_teams if _can_use_team(s, t)]
        _allowed = set()
        for _t in teams_raw:
            for _a in _t.get("accounts", []):
                _allowed.add(str(_a.get("uid") or ""))
                _allowed.add(str(_a.get("account_id") or ""))
        accs = [
            a for a in bot_state.accounts.values()
            if str(a.get("uid")) in _allowed or str(a.get("account_id")) in _allowed
        ]
    online = sum(
        1 for a in accs
        if not a.get("is_paused")
        and any(k in str(a.get("status", "")).upper() for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING"))
    )
    active_matches = sum(int(a.get("active_matches", 0) or 0) for a in accs)
    uptime = max(1, int(time.time() - bot_state.start_time))
    uptime_h = max(0.016, uptime / 3600.0)
    clan_hist = _load_clan_history()
    clan_summaries = {}
    for cid in {str(t.get("clan_id") or "") for t in teams_raw if t.get("clan_id")}:
        ch = clan_hist.get(cid, {})
        latest = dict(_clan_info_cache.get(cid, {}).get("data") or ch.get("last_info") or {})
        if not latest:
            latest = {
                "clan_id": cid,
                "clan_name": f"Guild {cid}",
                "level": 1,
                "member_count": 0,
                "capacity": 55,
                "captain_uid": 0,
                "slogan": "",
                "total_glory": 0,
                "weekly_glory": 0,
                "initial_total_glory": 0,
                "initial_weekly_glory": 0,
                "weekly_baseline_locked": False,
                "total_gained": 0,
                "weekly_gained": 0,
                "history": [],
                "sync_ok": False,
                "updated_at": 0,
            }
        else:
            cur_t = int(latest.get("total_glory", 0) or 0)
            cur_w = int(latest.get("weekly_glory", 0) or 0)
            init_t = int(ch.get("initial_total_glory") or cur_t or 0)
            init_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
            locked_w = bool(ch.get("weekly_baseline_locked"))
            latest["initial_total_glory"] = init_t
            latest["initial_weekly_glory"] = init_w
            latest["weekly_baseline_locked"] = locked_w
            latest["total_gained"] = max(0, cur_t - init_t) if init_t > 0 else 0
            latest["weekly_gained"] = max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0
            latest["history"] = ch.get("history", [])[-40:]
            latest["sync_ok"] = bool(latest.get("sync_ok", ch.get("last_sync_ok", False)))
            latest["updated_at"] = int(latest.get("updated_at") or ch.get("last_sync_at") or 0)
        clan_summaries[cid] = latest

    real_weekly_glory = sum(int(c.get("weekly_glory", 0) or 0) for c in clan_summaries.values())
    real_weekly_gained = sum(int(c.get("weekly_gained", 0) or 0) for c in clan_summaries.values())
    real_bots_glory = 0
    enriched_accs = []
    for a in accs:
        ac = dict(a)
        cid_a = str(ac.get("clan_id") or "")
        uid_a = str(ac.get("uid") or "")
        auid_a = str(ac.get("auth_uid") or "")
        mg_map = (clan_hist.get(cid_a, {}) or {}).get("member_glory", {})
        if not mg_map and cid_a in clan_summaries:
            mg_map = clan_summaries[cid_a].get("member_glory", {}) or {}
        if mg_map:
            b_glory = int(mg_map.get(uid_a) or mg_map.get(auid_a) or 0)
        else:
            b_glory = int(ac.get("clan_glory") or 0)
        ac["clan_glory"] = b_glory
        real_bots_glory += b_glory
        enriched_accs.append(ac)

    data = {
        "accounts": enriched_accs,
        "logs": bot_state.logs[-150:],
        "total_accounts": len(enriched_accs),
        "total_online": online,
        "total_matches": bot_state.total_matches,
        "total_matches_started": bot_state.matches_started,
        "total_active_matches": active_matches,
        "total_gained_exp": bot_state.total_exp_gained,
        "total_glory": real_weekly_glory if real_weekly_glory > 0 else real_bots_glory,
        "real_weekly_glory": real_weekly_glory,
        "real_weekly_gained": real_weekly_gained,
        "real_bots_glory": real_bots_glory,
        "uptime": uptime,
        "exp_per_hour": int(bot_state.total_exp_gained / uptime_h),
        "matches_per_hour": int(bot_state.matches_started / uptime_h),
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-30:],
        "team_size": sum(len(ts["peers"]) for ts in _team_states.values()),
        "max_concurrent_matches": br_engine.MAX_CONCURRENT_MATCHES,
        "clans": clan_summaries,
    }
    return aiohttp.web.Response(
        text=json.dumps(data, default=str, ensure_ascii=False),
        content_type="application/json",
        charset="utf-8"
    )


async def api_state(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    data = {
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-40:],
        "accounts": list(bot_state.accounts.values()),
        "team_groups": list(_team_states.keys()),
    }
    return aiohttp.web.json_response(data)


async def api_progress(request):
    if not _current_user(request):
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    return aiohttp.web.json_response({
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-50:],
    })


async def api_logs_clear(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    bot_state.logs = []
    return aiohttp.web.json_response({"ok": True})


async def api_create_team(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        region = str(body.get("region", "BD")).upper()
        clan_id = str(body.get("clan_id", "")).strip() or "3101807266"
        count = int(body.get("count", 4))
        if bot_state.creating:
            return aiohttp.web.json_response({"ok": False, "error": "Creation already in progress"})
        count = max(4, min(200, count))
        asyncio.create_task(create_four_accounts(region, clan_id, count, "NXKHIL"))
        return aiohttp.web.json_response({"ok": True, "msg": f"Creating {count} CGU bots for {region}..."})
    except Exception as e:
        return aiohttp.web.json_response({"ok": False, "error": str(e)})


async def api_account_add(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        uid = str(body.get("uid", "")).strip()
        pwd = str(body.get("password", "")).strip()
        if not uid or not pwd:
            return aiohttp.web.json_response({"status": "error", "error": "UID and password required"})
        task = asyncio.create_task(br_engine.account_loop_guest(uid, pwd))
        bot_state.account_workers[uid] = task
        return aiohttp.web.json_response({"status": "ok"})
    except Exception as e:
        return aiohttp.web.json_response({"status": "error", "error": str(e)})


async def api_account_delete(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        uid = str(body.get("uid", "")).strip()
        auth_uid = str(body.get("auth_uid", "")).strip()
        for k in (uid, auth_uid, bot_state.game_to_auth_id.get(uid), bot_state.auth_to_game_id.get(uid)):
            if not k:
                continue
            if k in bot_state.account_workers:
                bot_state.account_workers[k].cancel()
                bot_state.account_workers.pop(k, None)
            bot_state.accounts.pop(k, None)
            cache_invalidate(k)
            try:
                br_engine.cache_invalidate(k)
            except Exception:
                pass
        return aiohttp.web.json_response({"status": "ok"})
    except Exception as e:
        return aiohttp.web.json_response({"status": "error", "error": str(e)})


async def api_account_refresh(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        uid = str(body.get("uid", "")).strip()
        asyncio.create_task(br_engine.refresh_account_profile(bot_state._resolve_uid(uid)))
        return aiohttp.web.json_response({"status": "ok"})
    except Exception as e:
        return aiohttp.web.json_response({"status": "error", "error": str(e)})


async def api_account_pause(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        uid = str(body.get("uid", "")).strip()
        new_state = bot_state.toggle_pause(uid)
        return aiohttp.web.json_response({"status": "ok", "is_paused": new_state})
    except Exception as e:
        return aiohttp.web.json_response({"status": "error", "error": str(e)})


async def api_account_pause_all(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        accs = list(bot_state.accounts.keys())
        all_paused = all(bot_state.is_paused(u) for u in accs) if accs else False
        new_state = not all_paused
        for u in accs:
            bot_state.toggle_pause(u, new_state)
        return aiohttp.web.json_response({"status": "ok", "all_paused": new_state})
    except Exception as e:
        return aiohttp.web.json_response({"status": "error", "error": str(e)})


async def api_account_restart(request):
    _denied = _admin_only(_current_user(request))
    if _denied is not None:
        return _denied
    try:
        body = await request.json()
        uid = str(body.get("uid", "")).strip()
        if not uid:
            return aiohttp.web.json_response({"ok": False, "error": "UID required"})
        resolved_key = bot_state._resolve_uid(uid)
        alt_auth = bot_state.game_to_auth_id.get(resolved_key) or uid
        for k in {uid, resolved_key, alt_auth}:
            if k in bot_state.account_workers:
                try:
                    bot_state.account_workers[k].cancel()
                except Exception:
                    pass
                bot_state.account_workers.pop(k, None)

        pwd = ""
        reg = None
        clan = None
        gid = "default"
        launch_uid = alt_auth
        for a in load_accounts():
            if str(a.get("uid")) in (uid, alt_auth) or str(a.get("account_id")) in (uid, resolved_key):
                pwd = a.get("password", "")
                launch_uid = str(a.get("uid") or launch_uid)
                break
        if not pwd:
            for t in load_all_team_files():
                for a in t.get("accounts", []):
                    if str(a.get("uid")) in (uid, alt_auth) or str(a.get("account_id")) in (uid, resolved_key):
                        pwd = str(a.get("password", ""))
                        reg = t.get("region")
                        clan = t.get("clan_id")
                        gid = str(t.get("group_id") or t.get("clan_id") or "default")
                        launch_uid = str(a.get("uid") or launch_uid)
                        break
                if pwd:
                    break
        if not pwd:
            cred = bot_state.account_credentials.get(uid) or bot_state.account_credentials.get(resolved_key) or {}
            pwd = str(cred.get("auth_password") or cred.get("password") or "")
            launch_uid = str(cred.get("auth_uid") or cred.get("uid") or launch_uid)
            reg = reg or cred.get("region")
        if pwd:
            task = asyncio.create_task(br_engine.account_loop_guest(
                launch_uid, pwd, region_override=reg, clan_override=clan, group_id=gid
            ))
            bot_state.account_workers[launch_uid] = task
            bot_state.update_status(resolved_key, "CONNECTING", 0)
            bot_state.log(f"[RESTART] Restarted bot worker for UID {launch_uid}", "info")
            return aiohttp.web.json_response({"ok": True, "message": f"Worker restarted for {launch_uid}"})
        return aiohttp.web.json_response({"ok": False, "error": "Account not found"})
    except Exception as e:
        return aiohttp.web.json_response({"ok": False, "error": str(e)})


# User Auth APIs
async def api_register(request):
    body = await request.json()
    u = str(body.get("username", "")).strip().lower()
    p = str(body.get("password", "")).strip()
    if not u or len(p) < 4:
        return aiohttp.web.json_response({"ok": False, "error": "Invalid username or password"})
    users = load_users()
    if u in users:
        return aiohttp.web.json_response({"ok": False, "error": "Username already exists"})
    users[u] = {
        "password": _hash_password(p),
        "is_admin": False,
        "credits": 0,
        "guilds": [],
        "created": time.time(),
    }
    save_users(users)
    return aiohttp.web.json_response({"ok": True})


async def api_login(request):
    body = await request.json()
    u = str(body.get("username", "")).strip().lower()
    p = str(body.get("password", "")).strip()
    users = load_users()
    user_rec = users.get(u)
    if not user_rec or user_rec.get("password") != _hash_password(p):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid credentials"})
    tok = _make_session_token()
    _sessions[tok] = {"username": u, "is_admin": user_rec.get("is_admin", False)}
    resp = aiohttp.web.json_response({"ok": True, "is_admin": user_rec.get("is_admin", False)})
    resp.set_cookie("session", tok, max_age=86400 * 7, httponly=True)
    return resp


async def api_logout(request):
    tok = request.cookies.get("session")
    if tok and tok in _sessions:
        del _sessions[tok]
    resp = aiohttp.web.json_response({"ok": True})
    resp.del_cookie("session")
    return resp


async def api_me(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not authenticated"})
    users = load_users()
    user_rec = users.get(s["username"], {})
    return aiohttp.web.json_response({
        "ok": True,
        "username": s["username"],
        "is_admin": s.get("is_admin", False),
        "credits": user_rec.get("credits", 0),
        "guilds": user_rec.get("guilds", []),
    })


async def api_redeem(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"})
    body = await request.json()
    code = str(body.get("code", "")).strip().upper()
    coupons = load_coupons()
    if code not in coupons or coupons[code].get("used_by"):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid or expired coupon"})
    credits = coupons[code].get("credits", 0)
    coupons[code]["used_by"] = s["username"]
    coupons[code]["used_at"] = time.time()
    save_coupons(coupons)
    users = load_users()
    users[s["username"]]["credits"] = users[s["username"]].get("credits", 0) + credits
    save_users(users)
    return aiohttp.web.json_response({"ok": True, "credits_added": credits, "new_balance": users[s["username"]]["credits"]})


async def api_start_guild(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"})
    body = await request.json()
    guild_id = str(body.get("clan_id") or body.get("guild_id", "")).strip()
    count = max(4, min(200, int(body.get("count", 4))))
    region = str(body.get("region", "BD")).upper()
    if not guild_id:
        return aiohttp.web.json_response({"ok": False, "error": "Guild / Clan ID is required"})
    if bot_state.creating:
        return aiohttp.web.json_response({"ok": False, "error": "Another squad launch is already in progress. Wait a moment and retry."})
    users = load_users()
    u = users.get(s["username"])
    if not u or u.get("credits", 0) < count:
        return aiohttp.web.json_response({"ok": False, "error": f"Insufficient credits (Need {count}, Have {u.get('credits', 0)})"})
    u["credits"] -= count
    u.setdefault("guilds", []).append({
        "guild_id": guild_id,
        "clan_id": guild_id,
        "count": count,
        "region": region,
        "at": time.time()
    })
    save_users(users)
    asyncio.create_task(create_four_accounts(region, guild_id, count, "NXKHIL", owner_username=s["username"]))
    return aiohttp.web.json_response({"ok": True, "credits_left": u["credits"]})


async def api_teams(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    teams = [t for t in load_all_team_files() if _can_use_team(s, t)]
    hist = _load_clan_history()
    now = time.time()
    first_sync_clans = set()
    stale_clans = set()
    for t in teams:
        cid = str(t.get("clan_id") or "")
        reg = str(t.get("region") or "BD").upper()
        if not cid:
            continue
        cached_c = _clan_info_cache.get(cid)
        ch_rec_pre = hist.get(cid, {})
        if not cached_c or not ch_rec_pre.get("last_sync_ok"):
            first_sync_clans.add((cid, reg))
        elif (now - cached_c.get("ts", 0)) >= _CLAN_CACHE_TTL:
            stale_clans.add((cid, reg))

    if first_sync_clans:
        try:
            await asyncio.wait_for(
                asyncio.gather(*(fetch_clan_info_live(c, region=r) for c, r in first_sync_clans), return_exceptions=True),
                timeout=5.0,
            )
            hist = _load_clan_history()
            now = time.time()
        except Exception:
            pass

    enriched = []
    for t in teams:
        t_copy = dict(t)
        cid = str(t.get("clan_id") or "")
        reg = str(t.get("region") or "BD").upper()
        cached_c = _clan_info_cache.get(cid)
        c_data = dict((cached_c or {}).get("data") or hist.get(cid, {}).get("last_info") or {})
        ch_rec = hist.get(cid, {})
        member_glory_map = ch_rec.get("member_glory", {})
        init_member_glory_map = ch_rec.get("initial_member_glory", {})

        bots_live = []
        active_list = []
        played_list = []
        total_exp_gained = 0
        group_member_glory = 0
        group_member_gained = 0
        alive = 0
        for a in t.get("accounts", []):
            auid = str(a.get("uid", ""))
            gid = str(a.get("account_id", "") or auid)
            live = bot_state.get_account(auid) or bot_state.get_account(gid)
            st = str(live.get("status") or "CONNECTING").upper()
            paused = bool(live.get("is_paused") or st == "PAUSED")
            am = int(live.get("active_matches", 0) or 0)
            mp = int(live.get("matches_played", live.get("matches", 0)) or 0)
            gx = int(live.get("gained_exp", 0) or 0)
            in_guild = (gid in member_glory_map) or (auid in member_glory_map)
            mg = int(member_glory_map.get(gid) or member_glory_map.get(auid) or 0)
            img = int(init_member_glory_map.get(gid) or init_member_glory_map.get(auid) or 0)
            mg_gain = max(0, mg - img) if img > 0 else mg
            group_member_glory += mg
            group_member_gained += mg_gain
            if not paused and any(k in st for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING")):
                alive += 1
            active_list.append(am)
            played_list.append(mp)
            total_exp_gained += gx
            bots_live.append({
                "uid": str(live.get("uid") or gid),
                "auth_uid": auid,
                "nickname": live.get("nickname") or a.get("nickname") or f"SG_{auid[-4:]}",
                "status": st,
                "is_paused": paused,
                "active_matches": am,
                "matches_played": mp,
                "level": int(live.get("level") or a.get("level") or 2),
                "exp": int(live.get("exp") or a.get("exp") or 48),
                "gained_exp": gx,
                "clan_glory": mg,
                "gained_glory": mg_gain,
                "in_guild": in_guild,
                "last_match_time": live.get("last_match_time") or "Ready",
            })

        # 4 bots share 1 squad match -> deduplicate squad active/done counts using max across squad bots
        active_matches = max(active_list) if active_list else 0
        matches_played = max(played_list) if played_list else 0

        cur_t = int(c_data.get("total_glory", 0) or 0)
        cur_w = int(c_data.get("weekly_glory", 0) or 0)
        init_t = int(ch_rec.get("initial_total_glory") or cur_t or 0)
        init_w = _resolve_weekly_baseline(ch_rec, cur_t, cur_w)
        locked_w = bool(ch_rec.get("weekly_baseline_locked"))
        c_summary = {
            "clan_id": cid,
            "clan_name": c_data.get("clan_name") or f"Guild {cid}",
            "level": int(c_data.get("level", 1) or 1),
            "slogan": str(c_data.get("slogan") or ""),
            "captain_uid": int(c_data.get("captain_uid", 0) or 0),
            "member_count": int(c_data.get("member_count", 0) or 0),
            "capacity": int(c_data.get("capacity", 55) or 55),
            "region": str(c_data.get("region") or reg),
            "total_glory": cur_t,
            "weekly_glory": cur_w,
            "initial_total_glory": init_t,
            "initial_weekly_glory": init_w,
            "weekly_baseline_locked": locked_w,
            "total_gained": max(0, cur_t - init_t) if init_t > 0 else 0,
            "weekly_gained": max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0,
            "history": ch_rec.get("history", [])[-40:],
            "sync_ok": bool(c_data.get("sync_ok", ch_rec.get("last_sync_ok", False))),
            "updated_at": int(c_data.get("updated_at") or ch_rec.get("last_sync_at") or 0),
        }

        squad_gid = str(t.get("group_id") or cid or "default")
        matched_cnt = sum(1 for b in bots_live if b.get("in_guild"))
        t_copy["group_id"] = squad_gid
        t_copy["clan_name"] = c_summary["clan_name"]
        t_copy["clan_info"] = c_summary
        t_copy["group_glory"] = group_member_glory
        t_copy["group_glory_gained"] = group_member_gained
        t_copy["guild_members_matched"] = matched_cnt
        t_copy["bots_live"] = bots_live
        t_copy["alive_bots"] = alive
        t_copy["active_matches"] = active_matches
        t_copy["matches_played"] = matches_played
        t_copy["total_gained_exp"] = total_exp_gained
        t_copy["uptime_seconds"] = max(1, int(now - max(float(t.get("created_at") or bot_state.start_time), bot_state.start_time)))
        enriched.append(t_copy)

    for cid, reg in stale_clans:
        try:
            asyncio.create_task(fetch_clan_info_live(cid, region=reg))
        except Exception:
            pass
    return aiohttp.web.json_response({"ok": True, "teams": enriched, "max_concurrent_matches": br_engine.MAX_CONCURRENT_MATCHES})


async def api_team_delete(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    body = await request.json()
    group_id = str(body.get("group_id") or "").strip()
    clan_id = str(body.get("clan_id") or "").strip()
    if not group_id and not clan_id:
        return aiohttp.web.json_response({"ok": False, "error": "group_id or clan_id required"})
    paths = []
    if os.path.exists(TEAMS_DIR):
        for fname in os.listdir(TEAMS_DIR):
            if fname.startswith("group_") and fname.endswith(".json"):
                fp = os.path.join(TEAMS_DIR, fname)
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    if not _can_use_team(s, d):
                        continue
                    tgid = str(d.get("group_id") or d.get("clan_id") or "")
                    tcid = str(d.get("clan_id") or "")
                    if group_id:
                        if tgid == group_id or fname == f"group_{group_id}.json":
                            paths.append(fp)
                    elif clan_id and tcid == clan_id:
                        paths.append(fp)
                except Exception:
                    pass
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                del_gid = str(d.get("group_id") or "")
                if del_gid:
                    _team_states.pop(del_gid, None)
                    try:
                        br_engine._team_states.pop(del_gid, None)
                    except Exception:
                        pass
                for a in d.get("accounts", []):
                    u = str(a.get("uid", ""))
                    aid = str(a.get("account_id", ""))
                    for k in {u, aid, bot_state.auth_to_game_id.get(u), bot_state.game_to_auth_id.get(aid)}:
                        if not k:
                            continue
                        try:
                            br_engine.cancel_matches_for_uid(k)
                        except Exception:
                            pass
                        if k in bot_state.account_workers:
                            try:
                                bot_state.account_workers[k].cancel()
                            except Exception:
                                pass
                            bot_state.account_workers.pop(k, None)
                        bot_state.accounts.pop(k, None)
                os.remove(path)
                _invalidate_teams_memo()
            except Exception:
                pass
    return aiohttp.web.json_response({"ok": True, "deleted": len(paths)})


def _restart_team_accounts(t: dict) -> int:
    """Cancel existing workers/matches for a team dict and respawn fresh loops."""
    reg = str(t.get("region") or "BD").upper()
    clan = str(t.get("clan_id") or "")
    gid = str(t.get("group_id") or clan or "default")
    affected = 0
    for a in t.get("accounts", []):
        u = str(a.get("uid") or "")
        aid = str(a.get("account_id") or "")
        pwd = str(a.get("password") or "")
        resolved = bot_state._resolve_uid(u or aid)
        for k in {u, aid, resolved, bot_state.game_to_auth_id.get(resolved)}:
            if not k:
                continue
            try:
                br_engine.cancel_matches_for_uid(k)
            except Exception:
                pass
            if k in bot_state.account_workers:
                try:
                    bot_state.account_workers[k].cancel()
                except Exception:
                    pass
                bot_state.account_workers.pop(k, None)
        if u and pwd:
            task = asyncio.create_task(br_engine.account_loop_guest(
                u, pwd, region_override=reg, clan_override=clan, group_id=gid
            ))
            bot_state.account_workers[u] = task
            bot_state.update_status(resolved, "CONNECTING", 0)
            affected += 1
    bot_state.log(f"[SQUAD] Restarted squad #{gid} ({affected} bots)", "info")
    return affected


async def api_team_action(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    try:
        body = await request.json()
        group_id = str(body.get("group_id") or "").strip()
        clan_id = str(body.get("clan_id") or "").strip()
        action = str(body.get("action") or "").strip().lower()
        if action not in ("pause", "resume", "toggle_pause", "restart"):
            return aiohttp.web.json_response({"ok": False, "error": "Invalid action"})
        target_teams = []
        for t in load_all_team_files():
            if not _can_use_team(s, t):
                continue
            tgid = str(t.get("group_id") or t.get("clan_id") or "")
            tcid = str(t.get("clan_id") or "")
            if group_id and tgid == group_id:
                target_teams.append(t)
            elif not group_id and clan_id and tcid == clan_id:
                target_teams.append(t)
        if not target_teams:
            return aiohttp.web.json_response({"ok": False, "error": "Squad not found"})

        affected = 0
        for t in target_teams:
            accs = t.get("accounts", [])
            if action in ("pause", "resume", "toggle_pause"):
                if action == "toggle_pause":
                    all_paused = all(
                        bot_state.is_paused(str(a.get("uid") or a.get("account_id") or ""))
                        for a in accs
                    ) if accs else False
                    new_state = not all_paused
                else:
                    new_state = (action == "pause")
                for a in accs:
                    u = str(a.get("uid") or a.get("account_id") or "")
                    if u:
                        bot_state.toggle_pause(u, new_state)
                        affected += 1
            elif action == "restart":
                affected += _restart_team_accounts(t)
        return aiohttp.web.json_response({"ok": True, "affected": affected})
    except Exception as e:
        return aiohttp.web.json_response({"ok": False, "error": str(e)})


# ==================== ADDITIONAL USER & ADMIN APIS ====================
async def api_change_password(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"})
    body = await request.json()
    old_pw = str(body.get("old_password", "")).strip()
    new_pw = str(body.get("new_password", "")).strip()
    if not old_pw or not new_pw:
        return aiohttp.web.json_response({"ok": False, "error": "Password required"})
    if len(new_pw) < 4:
        return aiohttp.web.json_response({"ok": False, "error": "New password too short (min 4)"})
    users = load_users()
    u = users.get(s["username"])
    if not u or u.get("password") != _hash_password(old_pw):
        return aiohttp.web.json_response({"ok": False, "error": "Incorrect current password"})
    u["password"] = _hash_password(new_pw)
    users[s["username"]] = u
    save_users(users)
    return aiohttp.web.json_response({"ok": True})


async def api_squad_info(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"})
    clan_id = str(request.rel_url.query.get("clan_id", "")).strip()
    group_id = str(request.rel_url.query.get("group_id", "")).strip()
    if not clan_id and not group_id:
        return aiohttp.web.json_response({"ok": False, "error": "clan_id or group_id is required"})
    bots = []
    token_cache = _load_token_cache()
    for t in [x for x in load_all_team_files() if _can_use_team(s, x)]:
        tgid = str(t.get("group_id") or t.get("clan_id") or "")
        tcid = str(t.get("clan_id") or "")
        if group_id:
            if tgid != group_id:
                continue
        elif clan_id and tcid != clan_id:
            continue
        for a in t.get("accounts", []):
            auth_uid = str(a.get("uid", "")).strip()
            account_id = str(a.get("account_id", "")).strip()
            acc_info = bot_state.get_account(auth_uid) or bot_state.get_account(account_id)
            token = acc_info.get("token") or (token_cache.get(auth_uid) or {}).get("token") or a.get("jwt_token") or a.get("token") or ""
            nickname = acc_info.get("nickname") or a.get("nickname") or f"SG_{auth_uid[-4:]}"
            bots.append({
                "nickname": nickname,
                "account_id": account_id or auth_uid,
                "auth_uid": auth_uid,
                "password": str(a.get("password", "")),
                "token": token,
                "level": int(acc_info.get("level") or a.get("level") or 2),
                "region": str(acc_info.get("region") or t.get("region") or "BD"),
            })
    return aiohttp.web.json_response({"ok": True, "clan_id": clan_id, "group_id": group_id, "bots": bots})


async def api_history(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"})
    users = load_users()
    u = users.get(s["username"], {})
    guilds = list(u.get("guilds", []))
    guilds.sort(key=lambda g: g.get("at", 0), reverse=True)
    all_teams = load_all_team_files()
    for g in guilds:
        gid = str(g.get("clan_id") or g.get("guild_id", ""))
        g["current_bots"] = sum(len(t["accounts"]) for t in all_teams if str(t["clan_id"]) == gid)
    return aiohttp.web.json_response({"ok": True, "history": guilds})


async def api_notices(request):
    return aiohttp.web.json_response({
        "ok": True,
        "notices": [n for n in load_notices() if n.get("active", True)],
    })


_clan_info_cache: Dict[str, dict] = {}
_CLAN_CACHE_TTL = 8.0
_clan_match_refresh_ts: Dict[str, float] = {}
_CLAN_MATCH_REFRESH_COOLDOWN = 12.0
_clan_history_memo: Optional[dict] = None
_clan_history_memo_time: float = 0.0
_CLAN_HISTORY_MEMO_TTL = 5.0


async def _fast_refresh_clan_for_uid(uid: str):
    try:
        acc = bot_state.get_account(uid)
        cid = str(acc.get("clan_id") or "")
        reg = str(acc.get("region") or "BD").upper()
        if cid and cid.isdigit():
            now = time.time()
            if now - _clan_match_refresh_ts.get(cid, 0.0) < _CLAN_MATCH_REFRESH_COOLDOWN:
                return
            _clan_match_refresh_ts[cid] = now
            await fetch_clan_info_live(cid, region=reg, force=True)
    except Exception:
        pass


bot_state.on_match_complete_cb = _fast_refresh_clan_for_uid


def _load_clan_history() -> dict:
    global _clan_history_memo, _clan_history_memo_time
    now = time.time()
    if _clan_history_memo is not None and (now - _clan_history_memo_time) < _CLAN_HISTORY_MEMO_TTL:
        return _clan_history_memo
    if os.path.exists(CLAN_HISTORY_FILE):
        try:
            with open(CLAN_HISTORY_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    _clan_history_memo = d
                    _clan_history_memo_time = now
                    return d
        except Exception:
            pass
    return {}


def _save_clan_history(data: dict) -> None:
    global _clan_history_memo, _clan_history_memo_time
    _clan_history_memo = data
    _clan_history_memo_time = time.time()
    try:
        tmp = CLAN_HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, CLAN_HISTORY_FILE)
    except Exception:
        pass


def _jwt_is_fresh(tok: str, server_time: Any = None, cached_at: Any = None) -> Tuple[bool, str]:
    try:
        parts = str(tok).split(".")
        if len(parts) < 2:
            return False, ""
        p = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
        claims = json.loads(base64.urlsafe_b64decode(p))
        exp = float(claims.get("exp") or 0)
        jreg = str(claims.get("lock_region") or claims.get("noti_region") or "").upper()
        # Note: Windows host clock may differ from Garena server clock by days/weeks.
        # Compute elapsed time relative to server_time/cached_at when available rather than comparing raw exp against local time.time().
        try:
            st = float(server_time or 0)
            ca = float(cached_at or 0)
            if exp and st > 0 and ca > 0:
                est_server_now = st + max(0.0, time.time() - ca)
                if exp < est_server_now + 15:
                    return False, jreg
        except Exception:
            pass
        return True, jreg
    except Exception:
        return True, ""


def _pick_clan_auth_candidates(region: str = "BD") -> List[Tuple[str, str, int]]:
    reg = str(region or "BD").upper()
    default_url = _default_client_url(reg)
    raw_items = []
    for prio, src in enumerate((
        list(bot_state.account_credentials.values()),
        list(bot_state.accounts.values()),
        list(_load_token_cache().values()),
    )):
        for item in src:
            if isinstance(item, dict):
                tok = item.get("token") or item.get("jwt_token")
                if tok:
                    raw_items.append((
                        prio,
                        str(tok),
                        str(item.get("region") or "").upper(),
                        str(item.get("server_url") or ""),
                        item.get("server_time"),
                        item.get("cached_at") or item.get("updated_at"),
                    ))
    for t in load_all_team_files():
        treg = str(t.get("region") or "").upper()
        tcat = t.get("created_at")
        for a in t.get("accounts", []):
            tok = a.get("jwt_token") or a.get("token")
            if tok:
                raw_items.append((
                    3,
                    str(tok),
                    treg,
                    str(a.get("server_url") or ""),
                    a.get("server_time"),
                    tcat,
                ))

    same_region = []
    fallback = []
    seen = set()
    for prio, tok, ireg, isrv, st, ca in raw_items:
        ok, jreg = _jwt_is_fresh(tok, server_time=st, cached_at=ca)
        eff_reg = jreg or ireg or reg
        eff_url = _normalize_server_url(isrv or _default_client_url(eff_reg), eff_reg)
        key = (tok, eff_url)
        if key in seen:
            continue
        seen.add(key)
        entry = (tok, _normalize_server_url(isrv or default_url, reg) if eff_reg == reg else eff_url, int(st) if st and str(st).isdigit() else 0)
        if ok and eff_reg == reg:
            same_region.append(entry)
        elif eff_reg == reg:
            fallback.append(entry)
        elif ok:
            fallback.append(entry)
        else:
            fallback.append(entry)
    return same_region + fallback


def _pick_clan_auth(region: str = "BD") -> Tuple[str, str]:
    cands = _pick_clan_auth_candidates(region)
    if cands:
        return cands[0][0], cands[0][1]
    return "", _default_client_url(region)


def _extract_guild_main_info(raw_bytes: bytes, cid: str, default_region: str) -> Optional[Tuple[Dict[str, Any], Dict[str, int]]]:
    if not raw_bytes or len(raw_bytes) < 10:
        return None
    for off in (0, 64, 48, 32, 16):
        if len(raw_bytes) <= off + 6:
            continue
        chunk = raw_bytes[off:]
        try:
            resp_pb = infoClan_pb2.GuildInfoResponse()
            resp_pb.ParseFromString(chunk)
            gi = resp_pb.guildInfo
            if gi and (gi.clanName or gi.clanId):
                info = {
                    "clan_id": str(gi.clanId or cid),
                    "clan_name": str(gi.clanName or f"Guild {cid}"),
                    "captain_uid": int(gi.captainUid or 0),
                    "level": int(gi.clanLevel or 1),
                    "capacity": int(gi.capacity or 55),
                    "member_count": int(gi.memberNum or 0),
                    "slogan": str(gi.slogan or gi.description or ""),
                    "region": str(gi.region or default_region or "BD"),
                    "honor_points": int(gi.honorPoints or 0),
                    "total_glory": int(gi.totalActivity or 0),
                    "weekly_glory": int(gi.weeklyActivity or 0),
                    "next_reward_at": int(resp_pb.nextRewardAt or 0),
                }
                m_map: Dict[str, int] = {}
                for m in getattr(resp_pb, "members", []) or []:
                    muid = str(getattr(m.basicInfo, "uid", 0) or 0)
                    if muid and muid != "0":
                        m_map[muid] = int(getattr(m, "weeklyActivity", 0) or getattr(m, "contribution", 0) or getattr(m, "totalActivity", 0) or 0)
                return info, m_map
        except Exception:
            pass
    return None


async def fetch_clan_info_live(clan_id: str, region: str = "BD", force: bool = False) -> dict:
    cid = str(clan_id or "").strip()
    if not cid or not cid.isdigit():
        return {"ok": False, "clan_id": cid, "clan_name": f"Guild {cid}"}

    now = time.time()
    cached = _clan_info_cache.get(cid)
    if not force and cached and (now - cached.get("ts", 0)) < _CLAN_CACHE_TTL:
        return cached["data"]

    hist = _load_clan_history()
    ch = hist.setdefault(cid, {
        "initial_total_glory": None,
        "initial_weekly_glory": None,
        "started_at": now,
        "history": [],
        "last_info": {},
    })

    info_res: Dict[str, Any] = {}
    member_glory_map: Dict[str, int] = {}
    sync_ok = False
    cands = _pick_clan_auth_candidates(region)
    if cands:
        try:
            req_msg = infoClan_pb2.GuildReq()
            req_msg.guildId = int(cid)
            req_msg.garena = 1
            payload = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(req_msg.SerializeToString(), AES.block_size))
            hc = _get_app_http_client()
            if True:
                for tok, base_url, srv_t in cands[:4]:
                    hdrs = {
                        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                        "Accept": "*/*",
                        "Accept-Encoding": "deflate, gzip",
                        "Authorization": f"Bearer {tok}",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-GA": "v1 1",
                        "X-GA-SV": str(srv_t if srv_t > 0 else int(now)),
                        "ReleaseVersion": "OB55",
                        "X-Unity-Version": "2018.4.12f1",
                        "Host": base_url.replace("https://", "").replace("http://", "").split("/")[0],
                    }
                    try:
                        r = await hc.post(f"{base_url}/GetClanMainPageInfo", headers=hdrs, content=payload)
                        if r.status_code == 200 and r.content and len(r.content) >= 10:
                            parsed = _extract_guild_main_info(r.content, cid, region)
                            if parsed:
                                info_res, m_map = parsed
                                member_glory_map.update(m_map)
                                sync_ok = True
                        try:
                            rm = await hc.post(f"{base_url}/GetClanMembers", headers=hdrs, content=payload)
                            if rm.status_code == 200 and rm.content and len(rm.content) >= 6:
                                extracted = _extract_member_glory(rm.content)
                                if extracted:
                                    member_glory_map.update(extracted)
                                    sync_ok = True
                        except Exception:
                            pass
                        if sync_ok:
                            break
                    except Exception:
                        continue
        except Exception:
            pass

    if sync_ok:
        ch["last_sync_ok"] = True
        ch["last_sync_at"] = int(now)

    if not info_res:
        info_res = dict(ch.get("last_info") or {})
        info_res.setdefault("clan_id", cid)
        info_res.setdefault("clan_name", f"Guild {cid}")
        info_res.setdefault("captain_uid", 0)
        info_res.setdefault("level", 1)
        info_res.setdefault("capacity", 55)
        info_res.setdefault("member_count", 0)
        info_res.setdefault("slogan", "")
        info_res.setdefault("region", str(region or "BD").upper())
        info_res.setdefault("honor_points", 0)
        info_res.setdefault("total_glory", 0)
        info_res.setdefault("weekly_glory", 0)
        info_res.setdefault("next_reward_at", 0)

    cur_t = int(info_res.get("total_glory", 0) or 0)
    cur_w = int(info_res.get("weekly_glory", 0) or 0)

    if sync_ok and (cur_t > 0 or cur_w > 0):
        if (not ch.get("initial_total_glory")) and cur_t > 0:
            ch["initial_total_glory"] = cur_t
        prev_init_w = int(ch.get("initial_weekly_glory") or 0)
        if not ch.get("weekly_baseline_locked"):
            resolved_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
            ch["initial_weekly_glory"] = resolved_w
            ch["weekly_baseline_locked"] = True
        elif cur_w > 0 and prev_init_w > 0 and cur_w < prev_init_w:
            # Weekly glory rolled over (new week reset)
            ch["initial_weekly_glory"] = cur_w

    init_t = int(ch.get("initial_total_glory") or 0)
    init_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
    locked_w = bool(ch.get("weekly_baseline_locked"))
    total_gained = max(0, cur_t - init_t) if init_t > 0 else 0
    weekly_gained = max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0

    pts = list(ch.get("history") or [])
    last_pt = pts[-1] if pts else None
    should_append = (sync_ok or cur_t > 0 or cur_w > 0) and (
        last_pt is None
        or (now - float(last_pt.get("t", 0))) >= 45
        or last_pt.get("weekly_glory") != cur_w
        or last_pt.get("total_glory") != cur_t
    )
    if should_append:
        pts.append({
            "t": int(now),
            "time": datetime.now().strftime("%H:%M"),
            "total_glory": cur_t,
            "weekly_glory": cur_w,
            "weekly_gained": weekly_gained,
            "total_gained": total_gained,
        })
        if len(pts) > 40:
            pts = pts[-40:]
    ch["history"] = pts
    prev_li = ch.get("last_info") or {}
    if sync_ok or not prev_li or (cur_t > 0 or cur_w > 0):
        ch["last_info"] = info_res
    if member_glory_map:
        ch["member_glory"] = member_glory_map
        init_mg = ch.setdefault("initial_member_glory", {})
        for muid, mval in member_glory_map.items():
            if muid not in init_mg or (mval > 0 and init_mg.get(muid, 0) == 0):
                init_mg[muid] = int(mval)
    hist[cid] = ch
    _save_clan_history(hist)

    out = {
        "ok": True,
        **info_res,
        "initial_total_glory": init_t,
        "initial_weekly_glory": init_w,
        "weekly_baseline_locked": locked_w,
        "total_gained": total_gained,
        "weekly_gained": weekly_gained,
        "history": pts,
        "member_glory": ch.get("member_glory", {}),
        "sync_ok": bool(sync_ok or ch.get("last_sync_ok", False)),
        "updated_at": int(ch.get("last_sync_at") or 0),
    }
    _clan_info_cache[cid] = {
        "ts": now if sync_ok else (now - _CLAN_CACHE_TTL + 2.0),
        "data": out,
    }
    return out


async def api_clan_info(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Not logged in"}, status=401)
    clan_id = str(request.rel_url.query.get("clan_id", "")).strip()
    region = str(request.rel_url.query.get("region", "BD")).strip() or "BD"
    force = request.rel_url.query.get("refresh") in ("1", "true", "yes")
    if not _is_admin(s):
        mine = {
            str(t.get("clan_id") or "")
            for t in load_all_team_files() if _can_use_team(s, t)
        }
        if clan_id and clan_id not in mine:
            return aiohttp.web.json_response({"ok": False, "error": "Not your guild"}, status=403)
    data = await fetch_clan_info_live(clan_id, region=region, force=force)
    return aiohttp.web.json_response(data)


async def api_clan_reset_baseline(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    cid = str(body.get("clan_id") or "").strip()
    region = str(body.get("region") or "BD").strip() or "BD"
    if not cid or not cid.isdigit():
        return aiohttp.web.json_response({"ok": False, "error": "Invalid clan_id"})
    if not _is_admin(s):
        mine = {
            str(t.get("clan_id") or "")
            for t in load_all_team_files() if _can_use_team(s, t)
        }
        if cid not in mine:
            return aiohttp.web.json_response({"ok": False, "error": "Not your guild"}, status=403)
    live = await fetch_clan_info_live(cid, region=region, force=True)
    hist = _load_clan_history()
    ch = hist.get(cid, {})
    cur_t = int(live.get("total_glory") or (ch.get("last_info") or {}).get("total_glory") or 0)
    cur_w = int(live.get("weekly_glory") or (ch.get("last_info") or {}).get("weekly_glory") or 0)
    ch["initial_total_glory"] = cur_t
    ch["initial_weekly_glory"] = cur_w
    ch["weekly_baseline_locked"] = True
    ch["started_at"] = time.time()
    ch["initial_member_glory"] = {k: int(v) for k, v in (ch.get("member_glory") or {}).items()}
    hist[cid] = ch
    _save_clan_history(hist)
    _clan_info_cache.pop(cid, None)
    data = await fetch_clan_info_live(cid, region=region, force=False)
    return aiohttp.web.json_response(data)


# Admin Panel APIs
async def api_admin_login(request):
    try:
        body = await request.json()
        if str(body.get("password", "")) != ADMIN_PASSWORD:
            return aiohttp.web.json_response({"ok": False, "error": "Incorrect admin password"})
        token = _make_session_token()
        _sessions[token] = {"username": "__admin__", "is_admin": True, "created": time.time()}
        resp = aiohttp.web.json_response({"ok": True})
        resp.set_cookie("session", token, max_age=86400, httponly=True, samesite="Lax")
        return resp
    except Exception as e:
        return aiohttp.web.json_response({"ok": False, "error": str(e)})


async def api_admin_create_coupon(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    credits = max(1, int(body.get("credits", 1)))
    count = max(1, min(20, int(body.get("count", 1))))
    coupons = load_coupons()
    codes = []
    now_t = time.time()
    for _ in range(count):
        code = "NXKHIL-" + secrets.token_hex(4).upper()
        coupons[code] = {"credits": credits, "created": now_t, "used_by": None}
        codes.append(code)
    save_coupons(coupons)
    return aiohttp.web.json_response({"ok": True, "code": codes[0], "codes": codes, "credits": credits, "count": len(codes)})


async def api_admin_coupons(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    out = [{"code": k, **v} for k, v in load_coupons().items()]
    out.sort(key=lambda x: x.get("created", 0), reverse=True)
    return aiohttp.web.json_response({"ok": True, "coupons": out})


async def api_admin_users(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    fst = load_fund()["settings"]
    default_rate = _fund_rate(fst)
    out = []
    for k, v in load_users().items():
        try:
            own_rate = round(float(v.get("credit_rate") or 0), 2)
        except (TypeError, ValueError):
            own_rate = 0.0
        out.append({
            "username": k,
            "credits": v.get("credits", 0),
            "guilds": v.get("guilds", []),
            "created": v.get("created", 0),
            "credit_rate": own_rate if own_rate > 0 else 0,
            "custom_rate": own_rate > 0,
            "rate": _user_rate(v, fst),
            "default_rate": default_rate,
        })
    out.sort(key=lambda x: x.get("created", 0), reverse=True)
    return aiohttp.web.json_response({"ok": True, "users": out})


async def api_admin_add_credits(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    username = str(body.get("username", "")).strip().lower()
    try:
        amount = float(body.get("amount", 0) or 0)
    except (TypeError, ValueError):
        amount = 0
    users = load_users()
    if username not in users:
        return aiohttp.web.json_response({"ok": False, "error": "User not found"})
    users[username]["credits"] = round(float(users[username].get("credits", 0) or 0) + amount, 2)
    save_users(users)
    return aiohttp.web.json_response({"ok": True, "new_balance": users[username]["credits"]})


async def api_admin_notices(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    return aiohttp.web.json_response({"ok": True, "notices": load_notices()})


async def api_admin_notice_create(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    title = str(body.get("title", "")).strip()
    msg = str(body.get("message", "")).strip()
    if not title or not msg:
        return aiohttp.web.json_response({"ok": False, "error": "Title and message required"})
    notices = load_notices()
    notices.append({"id": secrets.token_hex(6), "title": title, "message": msg, "active": True, "created": time.time()})
    save_notices(notices)
    return aiohttp.web.json_response({"ok": True})


async def api_admin_notice_dismiss(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    nid = str(body.get("id", "")).strip()
    save_notices([n for n in load_notices() if n.get("id") != nid])
    return aiohttp.web.json_response({"ok": True})


async def api_admin_stats(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    users = load_users()
    coupons = load_coupons()
    total_spent = sum(sum(int(g.get("count", 0) or 0) for g in u.get("guilds", [])) for u in users.values())
    accs = list(bot_state.accounts.values())
    online_bots = sum(
        1 for a in accs
        if not a.get("is_paused")
        and any(k in str(a.get("status", "")).upper() for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING"))
    )
    active_matches = sum(int(a.get("active_matches", 0) or 0) for a in accs)
    clan_hist = _load_clan_history()
    live_weekly_glory = sum(int((ch.get("last_info") or {}).get("weekly_glory", 0) or 0) for ch in clan_hist.values())
    return aiohttp.web.json_response({
        "ok": True,
        "total_users": len(users),
        "total_credits": round(sum(float(u.get("credits", 0) or 0) for u in users.values()), 2),
        "total_spent": total_spent,
        "total_coupons": len(coupons),
        "total_coupon_credits": sum(int(c.get("credits", 0)) for c in coupons.values()),
        "total_glory": live_weekly_glory or _load_glory(),
        "total_matches": bot_state.total_matches,
        "online_bots": online_bots,
        "total_bots": len(accs),
        "active_matches": active_matches,
    })


async def api_admin_coupon_delete(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    mode = str(body.get("mode") or "single").strip().lower()
    code = str(body.get("code") or "").strip().upper()
    coupons = load_coupons()
    removed = 0
    if mode == "used":
        for k in [k for k, v in coupons.items() if v.get("used_by")]:
            del coupons[k]
            removed += 1
    elif code and code in coupons:
        del coupons[code]
        removed = 1
    else:
        return aiohttp.web.json_response({"ok": False, "error": "Coupon not found"})
    save_coupons(coupons)
    return aiohttp.web.json_response({"ok": True, "removed": removed})


async def api_admin_user_action(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    username = str(body.get("username") or "").strip().lower()
    action = str(body.get("action") or "").strip().lower()
    users = load_users()
    if action == "create_user":
        pw = str(body.get("password") or "").strip()
        cr = max(0, int(body.get("credits", 0) or 0))
        if len(username) < 3 or not username.isalnum():
            return aiohttp.web.json_response({"ok": False, "error": "Username must be ≥3 alphanumeric chars"})
        if len(pw) < 4:
            return aiohttp.web.json_response({"ok": False, "error": "Password must be at least 4 characters"})
        if username in users:
            return aiohttp.web.json_response({"ok": False, "error": "Username already exists"})
        users[username] = {"password": _hash_password(pw), "credits": cr, "created": time.time(), "guilds": [], "is_admin": False}
        save_users(users)
        return aiohttp.web.json_response({"ok": True, "username": username, "credits": cr})
    if username not in users:
        return aiohttp.web.json_response({"ok": False, "error": "User not found"})
    if action == "set_credits":
        try:
            val = max(0.0, round(float(body.get("credits", 0) or 0), 2))
        except (TypeError, ValueError):
            val = 0.0
        users[username]["credits"] = val
        save_users(users)
        return aiohttp.web.json_response({"ok": True, "new_balance": val})
    if action == "set_credit_rate":
        raw = body.get("credit_rate", 0)
        try:
            rate = round(float(raw or 0), 2)
        except (TypeError, ValueError):
            return aiohttp.web.json_response({"ok": False, "error": "Enter a correct price"})
        if rate < 0:
            return aiohttp.web.json_response({"ok": False, "error": "Price cannot be negative"})
        fst = load_fund()["settings"]
        default_rate = _fund_rate(fst)
        if rate > 0:
            users[username]["credit_rate"] = rate
        else:
            users[username].pop("credit_rate", None)
        save_users(users)
        eff = _user_rate(users[username], fst)
        bot_state.log(f"[PRICE] {username}: 1 credit = Rs {eff} (admin {s['username']})", "info")
        return aiohttp.web.json_response({"ok": True, "credit_rate": eff, "custom_rate": rate > 0,
                                          "default_rate": default_rate,
                                          "four_price": round(eff * 4, 2), "four_credits": 4})
    if action == "reset_password":
        pw = str(body.get("password") or "").strip()
        if len(pw) < 4:
            return aiohttp.web.json_response({"ok": False, "error": "Password must be at least 4 characters"})
        users[username]["password"] = _hash_password(pw)
        save_users(users)
        return aiohttp.web.json_response({"ok": True})
    if action == "delete_user":
        if users[username].get("is_admin"):
            return aiohttp.web.json_response({"ok": False, "error": "Cannot delete admin account"})
        del users[username]
        save_users(users)
        return aiohttp.web.json_response({"ok": True})
    return aiohttp.web.json_response({"ok": False, "error": "Invalid user action"})


async def api_admin_squads(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    res = await api_teams(request)
    return res


async def api_admin_settings(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    if request.method == "POST":
        body = await request.json()
        if "max_concurrent_matches" in body:
            br_engine.MAX_CONCURRENT_MATCHES = max(0, int(body["max_concurrent_matches"]))
        if "match_idle_timeout" in body:
            br_engine.MATCH_IDLE_TIMEOUT = max(8.0, float(body["match_idle_timeout"]))
        if "match_search_timeout" in body:
            br_engine.MATCH_SEARCH_TIMEOUT = max(15.0, float(body["match_search_timeout"]))
        if "token_cache_ttl" in body:
            v = max(300, int(body["token_cache_ttl"]))
            br_engine.TOKEN_CACHE_TTL = v
            globals()["TOKEN_CACHE_TTL"] = v
        bot_state.log(
            f"[ADMIN] Engine updated: MaxConc={br_engine.MAX_CONCURRENT_MATCHES}, Idle={br_engine.MATCH_IDLE_TIMEOUT}s, Search={br_engine.MATCH_SEARCH_TIMEOUT}s",
            "info",
        )
    return aiohttp.web.json_response({
        "ok": True,
        "max_concurrent_matches": int(br_engine.MAX_CONCURRENT_MATCHES),
        "match_idle_timeout": float(br_engine.MATCH_IDLE_TIMEOUT),
        "match_search_timeout": float(br_engine.MATCH_SEARCH_TIMEOUT),
        "token_cache_ttl": int(br_engine.TOKEN_CACHE_TTL),
    })


async def api_admin_bulk_action(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    action = str(body.get("action") or "").strip().lower()
    if action == "clear_logs":
        bot_state.logs = []
        return aiohttp.web.json_response({"ok": True, "message": "Logs cleared"})
    if action == "sync_guilds":
        teams = load_all_team_files()
        cids = {(str(t.get("clan_id") or ""), str(t.get("region") or "BD").upper()) for t in teams if t.get("clan_id")}
        if cids:
            await asyncio.gather(*(fetch_clan_info_live(c, region=r, force=True) for c, r in cids), return_exceptions=True)
        return aiohttp.web.json_response({"ok": True, "synced": len(cids)})
    if action in ("pause_all", "resume_all"):
        new_p = (action == "pause_all")
        for u in list(bot_state.accounts.keys()):
            bot_state.toggle_pause(u, new_p)
        return aiohttp.web.json_response({"ok": True, "paused": new_p, "affected": len(bot_state.accounts)})
    if action == "restart_all":
        teams = load_all_team_files()
        restarted = sum(_restart_team_accounts(t) for t in teams)
        return aiohttp.web.json_response({"ok": True, "restarted": restarted, "squads": len(teams)})
    return aiohttp.web.json_response({"ok": False, "error": "Invalid bulk action"})


async def api_admin_logs(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    logs = list(bot_state.logs[-150:])
    return aiohttp.web.json_response({"ok": True, "logs": logs})


async def api_admin_history(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    users = load_users()
    rows = []
    for uname, u in users.items():
        for g in u.get("guilds", []):
            rows.append({
                "username": uname,
                "guild_id": g.get("clan_id") or g.get("guild_id"),
                "count": g.get("count"),
                "region": g.get("region", "BD"),
                "at": g.get("at", 0),
            })
    rows.sort(key=lambda x: x.get("at", 0), reverse=True)
    return aiohttp.web.json_response({"ok": True, "history": rows[:500]})


# ==================== WEB APPLICATION INITIALIZATION ====================
async def api_fund_info(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"})
    data = load_fund()
    mine = [r for r in data["requests"] if r.get("username") == s["username"]]
    mine.sort(key=lambda r: r.get("created", 0), reverse=True)
    users = load_users()
    st = data["settings"]
    user = users.get(s["username"]) or {}
    fg_key, _fg_base = _fg_config()
    orders = [o for o in data.get("fg_orders") or [] if o.get("username") == s["username"]]
    orders.sort(key=lambda o: o.get("created", 0), reverse=True)
    rate = _user_rate(user, st)
    # Send the user price to the browser, but never the gateway API key.
    st_out = {k: v for k, v in st.items() if k not in ("famgateway_api", "fampay_api")}
    st_out["credit_rate"] = rate
    st_out["price"] = round(rate * 4, 2)
    st_out["credits"] = 4
    return aiohttp.web.json_response({
        "ok": True,
        "settings": st_out,
        "requests": mine[:20],
        "orders": orders[:10],
        "famgateway": {
            "enabled": False,
            "ready": False,
        },
        "fampay": {
            "enabled": bool(st.get("fampay_enabled", True)),
            "ready": _fampay_on(st),
        },
        "gateways": gateway_options(st),
        "credit_rate": rate,
        "default_rate": _fund_rate(st),
        "custom_rate": bool(user.get("credit_rate")),
        "min_amount": _fund_min_amount(st),
        "balance": int((users.get(s["username"]) or {}).get("credits", 0)),
    })


def _create_fund_request(username: str, amount, utr) -> dict:
    """Make one Add Fund request (used by the web dashboard and the bot)."""
    utr = "".join(ch for ch in str(utr or "").strip().upper() if ch.isalnum())
    if len(utr) < 6 or len(utr) > 40:
        return {"ok": False, "error": "Enter the correct UTR / transaction ID"}
    data = load_fund()
    st = data["settings"]
    users = load_users()
    fund_user = users.get(username) or {}
    if amount is None or str(amount).strip() == "":
        amount = int(st.get("price") or 50)
    else:
        try:
            amount = int(float(amount))
        except (TypeError, ValueError):
            amount = 0
    min_amt = _fund_min_amount(st)
    if amount < min_amt:
        return {"ok": False, "error": f"Minimum deposit is Rs {min_amt}"}
    if not str(st.get("upi_id") or "").strip():
        return {"ok": False, "error": "Payment is not set up yet. Contact admin."}
    for r in data["requests"]:
        if str(r.get("utr") or "").upper() == utr and r.get("status") in ("pending", "approved"):
            return {"ok": False, "error": "This UTR is already used"}
    pending = [r for r in data["requests"] if r.get("username") == username and r.get("status") == "pending"]
    if len(pending) >= 3:
        return {"ok": False, "error": "You already have 3 pending requests. Wait for admin."}
    req = {
        "id": secrets.token_hex(5),
        "username": username,
        "utr": utr,
        "credits": _fund_credits_for(amount, st, fund_user),
        "amount": amount,
        "status": "pending",
        "created": time.time(),
    }
    data["requests"].append(req)
    save_fund(data)
    bot_state.log(f"[FUND] {username} sent a payment request: {req['credits']} credits for Rs {req['amount']} (UTR {utr})", "info")
    return {"ok": True, "request": req}


async def api_fund_request(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"})
    body = await request.json()
    return aiohttp.web.json_response(_create_fund_request(s["username"], body.get("amount"), body.get("utr")))


async def api_admin_funds(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    data = load_fund()
    reqs = sorted(data["requests"], key=lambda r: r.get("created", 0), reverse=True)
    orders = sorted(data.get("fg_orders") or [], key=lambda o: o.get("created", 0), reverse=True)
    return aiohttp.web.json_response({"ok": True, "settings": data["settings"], "requests": reqs, "orders": orders[:100]})


async def api_admin_fund_action(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    body = await request.json()
    rid = str(body.get("id") or "").strip()
    action = str(body.get("action") or "").strip().lower()
    result = _handle_fund_request(rid, action, s["username"])
    return aiohttp.web.json_response(result)


async def api_admin_fund_settings(request):
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    data = load_fund()
    if request.method == "POST":
        body = await request.json()
        st = data["settings"]
        if "credits" in body:
            st["credits"] = max(1, int(body.get("credits") or 1))
        if "price" in body:
            st["price"] = max(1, int(body.get("price") or 1))
        if "credit_rate" in body:
            try:
                rate = float(body.get("credit_rate") or 0)
            except (TypeError, ValueError):
                rate = 0.0
            if rate > 0:
                st["credit_rate"] = round(rate, 2)
        if "min_amount" in body:
            st["min_amount"] = max(1, int(float(body.get("min_amount") or 1)))
        if "upi_id" in body:
            st["upi_id"] = str(body.get("upi_id") or "").strip()
        if "payee" in body:
            st["payee"] = str(body.get("payee") or "").strip() or "NXKHIL GLORY"
        if "note" in body:
            st["note"] = str(body.get("note") or "").strip()
        if "famgateway_enabled" in body:
            st["famgateway_enabled"] = bool(body.get("famgateway_enabled"))
        if "famgateway_api" in body:
            st["famgateway_api"] = _fg_clean_key(str(body.get("famgateway_api") or ""))
        if "famgateway_url" in body:
            st["famgateway_url"] = str(body.get("famgateway_url") or "https://famgateway.in").strip().rstrip("/") or "https://famgateway.in"
        if "fampay_enabled" in body:
            st["fampay_enabled"] = bool(body.get("fampay_enabled"))
        if "fampay_api" in body:
            st["fampay_api"] = str(body.get("fampay_api") or "").strip() or DEFAULT_FAMPAY_KEY
        if "fampay_url" in body:
            st["fampay_url"] = str(body.get("fampay_url") or "").strip() or DEFAULT_FAMPAY_URL
        if "credit_rate" not in body:
            st["credit_rate"] = round(float(st["price"]) / max(1.0, float(st["credits"])), 2)
        save_fund(data)
        bot_state.log(f"[FUND] Plan updated: 1 credit = Rs {_fund_rate(st)}, min Rs {_fund_min_amount(st)}, UPI {st['upi_id']}", "info")
    return aiohttp.web.json_response({"ok": True, "settings": data["settings"],
                                      "famgateway_ready": bool(_fg_config()[0]),
                                      "fampay_ready": bool(_fampay_config()[0]),
                                      "gateway": _auto_gateway(data["settings"])})


async def api_fund_fg_create(request):
    """Create an automatic UPI order (FamGateway, or FamPay when its key is used)."""
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"}, status=401)
    st = load_fund()["settings"]
    body = {}
    try:
        if request.can_read_body:
            body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    raw_amount = body.get("amount")
    if raw_amount is None or str(raw_amount).strip() == "":
        amount = int(st.get("price") or 50)
    else:
        try:
            amount = int(float(raw_amount))
        except (TypeError, ValueError):
            amount = 0
    gateway = str(body.get("gateway") or "").strip().lower()
    if not _auto_gateway(st) and not gateway:
        return aiohttp.web.json_response({"ok": False, "error": "Automatic payment is off. Contact admin."})
    result = await create_fund_order(s["username"], amount, gateway=gateway)
    if not result.get("ok"):
        return aiohttp.web.json_response(result)
    return aiohttp.web.json_response(result)


async def api_fund_fg_status(request):
    """Check the order on the gateway server. Credit the user only when it is paid."""
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"}, status=401)
    order_id = str(request.query.get("order_id") or "").strip()
    if not order_id:
        return aiohttp.web.json_response({"ok": False, "error": "Order id is missing"})
    order = next((o for o in load_fund().get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
    if not order:
        return aiohttp.web.json_response({"ok": False, "error": "Order not found"})
    if order.get("username") != s["username"] and not _is_admin(s):
        return aiohttp.web.json_response({"ok": False, "error": "This order is not yours"}, status=403)
    result = await check_fund_order(order_id)
    return aiohttp.web.json_response(result)


async def api_fund_fg_qr(request):
    """Send the FamGateway QR image through our server, so users stay on the site."""
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"}, status=401)
    order_id = str(request.query.get("order_id") or "").strip()
    data = load_fund()
    order = next((o for o in data.get("fg_orders") or [] if str(o.get("order_id")) == order_id), None)
    if not order:
        return aiohttp.web.json_response({"ok": False, "error": "Order not found"}, status=404)
    if order.get("username") != s["username"] and not _is_admin(s):
        return aiohttp.web.json_response({"ok": False, "error": "This order is not yours"}, status=403)
    qr_url = str(order.get("qr_url") or "").strip()
    if not qr_url.startswith("http"):
        return aiohttp.web.json_response({"ok": False, "error": "No QR image for this order"}, status=404)
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.get(qr_url, allow_redirects=True) as resp:
                ctype = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                body = await resp.read()
                if resp.status != 200 or not ctype.startswith("image/") or len(body) > 2_000_000:
                    return aiohttp.web.json_response({"ok": False, "error": "QR image is not available"}, status=404)
                return aiohttp.web.Response(body=body, content_type=ctype,
                                            headers={"Cache-Control": "private, max-age=300"})
    except Exception:
        return aiohttp.web.json_response({"ok": False, "error": "Could not load QR"}, status=404)


# ==================== RESELLER API (API KEYS) ====================
API_REGIONS = ["BD", "IND", "ID", "ME", "PK", "VN", "TH", "BR", "NA"]

def load_api_keys() -> dict:
    if not os.path.exists(API_KEYS_FILE):
        return {"enabled": True, "keys": {}}
    try:
        with open(API_KEYS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {"enabled": True, "keys": {}}
    if not isinstance(data, dict):
        return {"enabled": True, "keys": {}}
    data.setdefault("enabled", True)
    if not isinstance(data.get("keys"), dict):
        data["keys"] = {}
    return data


def save_api_keys(data: dict):
    with open(API_KEYS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_api_orders() -> list:
    if not os.path.exists(API_ORDERS_FILE):
        return []
    try:
        with open(API_ORDERS_FILE, "r", encoding="utf-8") as f:
            rows = json.load(f)
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def save_api_orders(rows: list):
    with open(API_ORDERS_FILE, "w", encoding="utf-8") as f:
        json.dump(rows[-500:], f, indent=2)


def _mask_key(key: str) -> str:
    k = str(key or "")
    return (k[:10] + "..." + k[-4:]) if len(k) > 16 else k


def _api_err(msg: str, status: int = 400):
    return aiohttp.web.json_response({"ok": False, "error": msg}, status=status)


def _api_auth(request):
    """Read the API key from the X-API-Key header or a Bearer token."""
    raw = str(request.headers.get("X-API-Key") or "").strip()
    if not raw:
        auth = str(request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            raw = auth[7:].strip()
    if not raw:
        return None, _api_err("Missing API key. Send the X-API-Key header.", 401)
    data = load_api_keys()
    if not data.get("enabled", True):
        return None, _api_err("API is turned off by the admin.", 403)
    rec = data["keys"].get(raw)
    if not rec or not rec.get("active", True):
        return None, _api_err("Invalid or revoked API key.", 401)
    username = str(rec.get("username") or "").strip().lower()
    users = load_users()
    if username not in users:
        return None, _api_err("The account for this key no longer exists.", 401)
    try:
        rec["calls"] = int(rec.get("calls") or 0) + 1
        rec["last_used"] = time.time()
        save_api_keys(data)
    except Exception:
        pass
    return {"key": raw, "rec": rec, "username": username, "user": users[username]}, None


def _public_order(o: dict, with_accounts: bool = True) -> dict:
    out = {
        "id": o.get("id"),
        "status": o.get("status"),
        "region": o.get("region"),
        "clan_id": o.get("clan_id"),
        "count": o.get("count"),
        "credits": o.get("credits"),
        "created": o.get("created"),
        "finished": o.get("finished"),
        "error": o.get("error") or "",
    }
    if with_accounts:
        out["accounts"] = o.get("accounts") or []
    return out


def _public_guild(info: dict) -> dict:
    """Guild glory block, same numbers the website shows."""
    if not info or not isinstance(info, dict):
        return {}
    return {
        "clan_id": str(info.get("clan_id") or ""),
        "clan_name": info.get("clan_name") or "",
        "region": info.get("region") or "",
        "level": int(info.get("level") or 0),
        "capacity": int(info.get("capacity") or 0),
        "member_count": int(info.get("member_count") or 0),
        "total_glory": int(info.get("total_glory") or 0),
        "weekly_glory": int(info.get("weekly_glory") or 0),
        "initial_total_glory": int(info.get("initial_total_glory") or 0),
        "initial_weekly_glory": int(info.get("initial_weekly_glory") or 0),
        "total_gained": int(info.get("total_gained") or 0),
        "weekly_gained": int(info.get("weekly_gained") or 0),
        "member_glory": {str(k): int(v or 0) for k, v in (info.get("member_glory") or {}).items()},
        "sync_ok": bool(info.get("sync_ok")),
        "updated_at": int(info.get("updated_at") or 0),
    }


async def _guild_for_order(order: dict, memo: Optional[dict] = None) -> dict:
    """Live guild glory for one order. Cached per request, at most 5 guilds."""
    cid = str(order.get("clan_id") or "").strip()
    if not cid.isdigit():
        return {}
    if memo is not None:
        if cid in memo:
            return memo[cid]
        if len(memo) >= 5:
            return {}
    try:
        info = await fetch_clan_info_live(
            cid, region=str(order.get("region") or "BD"), force=False
        )
        data = _public_guild(info)
    except Exception as exc:
        bot_state.log(f"[API] Guild glory read failed for clan {cid}: {exc}", "warn")
        data = {}
    if memo is not None:
        memo[cid] = data
    return data


async def _api_run_order(oid: str):
    """Make the accounts for one API order, or give the credits back."""
    rows = load_api_orders()
    order = next((o for o in rows if o.get("id") == oid), None)
    if not order:
        return
    accounts = []
    try:
        accounts = await create_four_accounts(
            order["region"], order["clan_id"], int(order["count"]),
            "NXKHIL", owner_username=order["username"],
        )
    except Exception as exc:
        bot_state.log(f"[API] Launch error for {order.get('username')}: {exc}", "error")
    rows = load_api_orders()
    order = next((o for o in rows if o.get("id") == oid), None)
    if not order:
        return
    if accounts:
        order["status"] = "done"
        order["finished"] = time.time()
        order["accounts"] = [
            {
                "uid": str(a.get("uid") or ""),
                "password": str(a.get("password") or ""),
                "nickname": str(a.get("nickname") or a.get("name") or ""),
            }
            for a in accounts
        ]
        bot_state.log(
            f"[API] Order {oid} ready: {len(accounts)} bots for {order['username']}", "success"
        )
    else:
        refund = int(order.get("count") or 0)
        _fund_grant_credits(order["username"], refund)
        order["status"] = "failed"
        order["finished"] = time.time()
        order["refunded"] = True
        order["error"] = "Could not make the accounts. Credits were refunded."
        bot_state.log(
            f"[API] Order {oid} failed, {refund} credits refunded to {order['username']}", "warn"
        )
    save_api_orders(rows)


async def api_v1_ping(request):
    return aiohttp.web.json_response({
        "ok": True,
        "service": "NXKHIL Reseller API",
        "version": "v1",
        "time": int(time.time()),
    })


async def api_v1_me(request):
    auth, err = _api_auth(request)
    if err is not None:
        return err
    user = auth["user"]
    st = load_fund()["settings"]
    rate = _user_rate(user, st)
    return aiohttp.web.json_response({
        "ok": True,
        "username": auth["username"],
        "credits": round(float(user.get("credits") or 0), 2),
        "price_per_credit": rate,
        "price_per_bot": rate,
        "currency": "INR",
        "key_label": auth["rec"].get("label") or "",
        "min_deposit": _fund_min_amount(st),
    })


async def api_v1_plans(request):
    auth, err = _api_auth(request)
    if err is not None:
        return err
    st = load_fund()["settings"]
    rate = _user_rate(auth["user"], st)
    return aiohttp.web.json_response({
        "ok": True,
        "currency": "INR",
        "price_per_credit": rate,
        "min_deposit": _fund_min_amount(st),
        "packs": [
            {"credits": c, "price": round(rate * c, 2), "bots": c}
            for c in (4, 8, 20, 40)
        ],
        "regions": API_REGIONS,
        "limits": {"max_bots_per_order": 4, "max_running_orders": 1},
        "note": "1 bot = 1 credit. Credits are taken from your account before the launch.",
    })


async def api_v1_launch(request):
    auth, err = _api_auth(request)
    if err is not None:
        return err
    try:
        body = await request.json()
    except Exception:
        return _api_err("Send a JSON body.")
    if not isinstance(body, dict):
        return _api_err("Send a JSON object.")
    region = str(body.get("region") or "BD").strip().upper()
    if region not in API_REGIONS:
        return _api_err("Unknown region. Use one of: " + ", ".join(API_REGIONS))
    clan_id = str(body.get("clan_id") or body.get("clan") or body.get("guild_id") or "").strip()
    if not clan_id:
        return _api_err("clan_id is required.")
    try:
        count = int(body.get("count") or 4)
    except (TypeError, ValueError):
        return _api_err("count must be a number from 4 to 200.")
    count = max(4, min(200, count))
    if bot_state.creating:
        return _api_err("Another launch is running. Try again in a moment.", 429)
    username = auth["username"]
    users = load_users()
    user = users.get(username)
    if not user:
        return _api_err("Account not found.", 401)
    balance = float(user.get("credits") or 0)
    if balance < count:
        return _api_err(
            f"Not enough credits. Need {count}, have {round(balance, 2)}. Add funds first.", 402
        )
    user["credits"] = round(balance - count, 2)
    user.setdefault("guilds", []).append({
        "guild_id": clan_id,
        "clan_id": clan_id,
        "count": count,
        "region": region,
        "at": time.time(),
        "source": "api",
    })
    save_users(users)
    order = {
        "id": "ord_" + secrets.token_hex(5),
        "username": username,
        "key": _mask_key(auth["key"]),
        "label": auth["rec"].get("label") or "",
        "region": region,
        "clan_id": clan_id,
        "count": count,
        "credits": count,
        "status": "running",
        "created": time.time(),
        "finished": 0,
        "error": "",
        "accounts": [],
    }
    rows = load_api_orders()
    rows.append(order)
    save_api_orders(rows)
    bot_state.log(f"[API] {username} started order {order['id']} ({count} bots, {region}, clan {clan_id})", "info")
    asyncio.create_task(_api_run_order(order["id"]))
    guild = await _guild_for_order(order)
    return aiohttp.web.json_response({
        "ok": True,
        "order": _public_order(order, with_accounts=False),
        "guild": guild,
        "credits_left": user["credits"],
        "poll": "/api/v1/orders/" + order["id"],
        "guild_api": "/api/v1/guild?clan_id=" + str(clan_id) + "&region=" + region,
    })


async def api_v1_orders(request):
    auth, err = _api_auth(request)
    if err is not None:
        return err
    rows = [o for o in load_api_orders() if o.get("username") == auth["username"]]
    rows.sort(key=lambda o: o.get("created", 0), reverse=True)
    memo: Dict[str, dict] = {}
    out = []
    for o in rows[:20]:
        item = _public_order(o)
        item["guild"] = await _guild_for_order(o, memo)
        out.append(item)
    return aiohttp.web.json_response({"ok": True, "orders": out})


async def api_v1_order(request):
    auth, err = _api_auth(request)
    if err is not None:
        return err
    oid = str(request.match_info.get("oid") or "").strip()
    rows = [o for o in load_api_orders()
            if o.get("id") == oid and o.get("username") == auth["username"]]
    if not rows:
        return _api_err("Order not found.", 404)
    order = rows[0]
    return aiohttp.web.json_response({
        "ok": True,
        "order": _public_order(order),
        "guild": await _guild_for_order(order),
    })


async def api_v1_guild(request):
    """Full guild glory for one clan_id, same numbers as the website."""
    auth, err = _api_auth(request)
    if err is not None:
        return err
    cid = str(request.rel_url.query.get("clan_id") or "").strip()
    region = (str(request.rel_url.query.get("region") or "BD").strip().upper() or "BD")
    if not cid.isdigit():
        return _api_err("clan_id is required.")
    user = load_users().get(auth["username"]) or {}
    mine = {str(g.get("clan_id") or g.get("guild_id") or "") for g in (user.get("guilds") or [])}
    mine |= {str(o.get("clan_id") or "") for o in load_api_orders()
             if o.get("username") == auth["username"]}
    if cid not in mine:
        return _api_err("This guild is not in your orders.", 403)
    force = request.rel_url.query.get("refresh") in ("1", "true", "yes")
    info = await fetch_clan_info_live(cid, region=region, force=force)
    return aiohttp.web.json_response({"ok": True, "guild": _public_guild(info)})


async def api_user_api_keys(request):
    """One user makes and lists their own reseller API keys."""
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"}, status=401)
    data = load_api_keys()
    mine = [(k, v) for k, v in data["keys"].items()
            if str(v.get("username") or "") == s["username"]]
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}
        label = str(body.get("label") or "").strip()[:40] or "My website"
        if len(mine) >= 5:
            return aiohttp.web.json_response({"ok": False, "error": "You already have 5 keys. Delete one first."})
        key = "nxk_" + secrets.token_hex(20)
        data["keys"][key] = {
            "username": s["username"],
            "label": label,
            "created": time.time(),
            "active": True,
            "calls": 0,
            "last_used": 0,
        }
        save_api_keys(data)
        bot_state.log(f"[API] {s['username']} made a new API key ({label})", "info")
        mine = [(k, v) for k, v in data["keys"].items()
                if str(v.get("username") or "") == s["username"]]
    out = []
    for k, v in mine:
        out.append({
            "key": k,
            "label": v.get("label") or "",
            "created": v.get("created") or 0,
            "calls": int(v.get("calls") or 0),
            "last_used": v.get("last_used") or 0,
            "active": bool(v.get("active", True)),
        })
    out.sort(key=lambda x: x.get("created", 0), reverse=True)
    return aiohttp.web.json_response({"ok": True, "keys": out, "enabled": bool(data.get("enabled", True))})


async def api_user_api_key_delete(request):
    s = _current_user(request)
    if not s:
        return aiohttp.web.json_response({"ok": False, "error": "Login required"}, status=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    key = str(body.get("key") or "").strip()
    data = load_api_keys()
    rec = data["keys"].get(key)
    if not rec or str(rec.get("username") or "") != s["username"]:
        return aiohttp.web.json_response({"ok": False, "error": "Key not found"})
    del data["keys"][key]
    save_api_keys(data)
    return aiohttp.web.json_response({"ok": True})


async def api_admin_api_keys(request):
    """Admin: see every reseller key, revoke one, or turn the API off."""
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    data = load_api_keys()
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}
        if "enabled" in body:
            data["enabled"] = bool(body.get("enabled"))
            bot_state.log(f"[API] Admin turned the API {'ON' if data['enabled'] else 'OFF'}", "warn")
        action = str(body.get("action") or "").strip().lower()
        key = str(body.get("key") or "").strip()
        if action and key:
            rec = data["keys"].get(key)
            if not rec:
                return aiohttp.web.json_response({"ok": False, "error": "Key not found"})
            if action == "revoke":
                rec["active"] = False
                bot_state.log(f"[API] Admin revoked key {_mask_key(key)}", "warn")
            elif action == "activate":
                rec["active"] = True
            elif action == "delete":
                del data["keys"][key]
            else:
                return aiohttp.web.json_response({"ok": False, "error": "Unknown action"})
        save_api_keys(data)
    rows = []
    for k, v in data["keys"].items():
        rows.append({
            "key": _mask_key(k),
            "full_key": k,
            "username": v.get("username") or "",
            "label": v.get("label") or "",
            "calls": int(v.get("calls") or 0),
            "created": v.get("created") or 0,
            "last_used": v.get("last_used") or 0,
            "active": bool(v.get("active", True)),
        })
    rows.sort(key=lambda x: x.get("created", 0), reverse=True)
    orders = load_api_orders()
    return aiohttp.web.json_response({
        "ok": True,
        "enabled": bool(data.get("enabled", True)),
        "keys": rows,
        "orders_total": len(orders),
        "orders_running": len([o for o in orders if o.get("status") == "running"]),
    })


@aiohttp.web.middleware
async def _api_cors_middleware(request, handler):
    """Reseller sites call this API from a browser, so allow CORS on /api/v1."""
    if not request.path.startswith("/api/v1/"):
        return await handler(request)
    if request.method == "OPTIONS":
        resp = aiohttp.web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except aiohttp.web.HTTPException as exc:
            resp = exc
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Max-Age"] = "86400"
    return resp


async def api_admin_bot_settings(request):
    """Save the Telegram bot token / admin IDs and show the live bot status."""
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return aiohttp.web.json_response({"ok": False, "error": "Unauthorized"})
    if request.method == "POST":
        body = await request.json()
        cfg = telegram_bot.load_config()
        if "token" in body:
            cfg["token"] = str(body.get("token") or "").strip()
        if "site_url" in body:
            cfg["site_url"] = str(body.get("site_url") or "").strip().rstrip("/")
        if "admins" in body:
            cfg["admins"] = telegram_bot._clean_admins(body.get("admins"))
        if "enabled" in body:
            cfg["enabled"] = bool(body.get("enabled"))
        telegram_bot.save_config(cfg)
        await telegram_bot.CONTROLLER.apply()
        bot_state.log("[BOT] Telegram settings saved (admin)", "info")
    cfg = telegram_bot.load_config()
    return aiohttp.web.json_response({
        "ok": True,
        "settings": {
            "token": cfg["token"],
            "enabled": cfg["enabled"],
            "admins": cfg["admins"],
            "site_url": cfg["site_url"],
        },
        "status": telegram_bot.CONTROLLER.status(),
    })


async def _start_telegram_bot(app):
    try:
        await telegram_bot.CONTROLLER.apply()
    except Exception as exc:
        print(f"[BOT] start failed: {exc}")


async def _stop_telegram_bot(app):
    try:
        await telegram_bot.CONTROLLER.stop()
    except Exception:
        pass


_FUND_AUTO_TASK = None


async def _auto_verify_orders():
    """Check pending FamPay orders in the background.

    The credits are added even if the user closed the page or the bot.
    """
    while True:
        try:
            await asyncio.sleep(20)
            data = load_fund()
            now = time.time()
            pending = [
                o for o in (data.get("fg_orders") or [])
                if o.get("status") == "pending"
                and now - float(o.get("created") or 0) < 1800
            ]
            for order in pending[:25]:
                try:
                    await check_fund_order(str(order.get("order_id")))
                except Exception as exc:
                    print(f"[FUND] auto check failed: {exc}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[FUND] auto verify loop: {exc}")


async def _start_fund_auto(app):
    global _FUND_AUTO_TASK
    if _FUND_AUTO_TASK is None or _FUND_AUTO_TASK.done():
        _FUND_AUTO_TASK = asyncio.create_task(_auto_verify_orders())


async def _stop_fund_auto(app):
    global _FUND_AUTO_TASK
    if _FUND_AUTO_TASK is not None:
        _FUND_AUTO_TASK.cancel()
        _FUND_AUTO_TASK = None


def create_web_app() -> aiohttp.web.Application:
    app = aiohttp.web.Application(middlewares=[_api_cors_middleware])
    _backfill_team_owners()
    app.on_startup.append(_start_telegram_bot)
    app.on_startup.append(_start_fund_auto)
    app.on_cleanup.append(_stop_telegram_bot)
    app.on_cleanup.append(_stop_fund_auto)

    # Route mappings
    app.router.add_get("/", serve_login)
    app.router.add_get("/login", serve_login)
    app.router.add_get("/dashboard", serve_dashboard)
    app.router.add_get("/index", serve_index)
    app.router.add_get("/admin-panel", serve_admin)
    app.router.add_get("/admin-panel/", serve_admin)
    app.router.add_get("/glory", serve_glory)

    # Static assets
    if os.path.exists(ASSETS_DIR):
        app.router.add_static("/assets/", ASSETS_DIR, name="assets")

    # REST APIs
    app.router.add_get("/health", api_ping)
    app.router.add_route("GET", "/api/glory/{tail:.*}", api_glory_proxy)
    app.router.add_route("POST", "/api/glory/{tail:.*}", api_glory_proxy)
    app.router.add_get("/healthz", api_ping)
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/stats", api_stats)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/progress", api_progress)
    app.router.add_post("/api/logs/clear", api_logs_clear)

    # Account and Squad APIs
    app.router.add_post("/api/create_team", api_create_team)
    app.router.add_post("/api/account/add", api_account_add)
    app.router.add_post("/api/account/delete", api_account_delete)
    app.router.add_post("/api/account/refresh", api_account_refresh)
    app.router.add_post("/api/account/pause", api_account_pause)
    app.router.add_post("/api/account/pause_all", api_account_pause_all)
    app.router.add_post("/api/account/restart", api_account_restart)
    app.router.add_get("/api/teams", api_teams)
    app.router.add_post("/api/team/action", api_team_action)
    app.router.add_post("/api/team/delete", api_team_delete)
    app.router.add_get("/api/clan/info", api_clan_info)
    app.router.add_post("/api/clan/reset_baseline", api_clan_reset_baseline)

    # User & Auth APIs
    app.router.add_post("/api/auth/register", api_register)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_post("/api/auth/logout", api_logout)
    app.router.add_get("/api/auth/me", api_me)
    app.router.add_post("/api/user/redeem", api_redeem)
    app.router.add_post("/api/user/start_guild", api_start_guild)
    app.router.add_post("/api/user/change_password", api_change_password)
    app.router.add_get("/api/user/squad_info", api_squad_info)
    app.router.add_get("/api/user/history", api_history)
    app.router.add_get("/api/notices", api_notices)
    app.router.add_get("/api/fund/info", api_fund_info)
    app.router.add_post("/api/fund/request", api_fund_request)
    app.router.add_post("/api/fund/famgateway/create", api_fund_fg_create)
    app.router.add_get("/api/fund/famgateway/status", api_fund_fg_status)
    app.router.add_get("/api/fund/famgateway/qr", api_fund_fg_qr)

    # Admin APIs
    app.router.add_post("/api/admin/login", api_admin_login)
    app.router.add_post("/api/admin/coupon/create", api_admin_create_coupon)
    app.router.add_post("/api/admin/coupon/delete", api_admin_coupon_delete)
    app.router.add_get("/api/admin/coupons", api_admin_coupons)
    app.router.add_get("/api/admin/users", api_admin_users)
    app.router.add_post("/api/admin/user/action", api_admin_user_action)
    app.router.add_post("/api/admin/credits/add", api_admin_add_credits)
    app.router.add_get("/api/admin/notices", api_admin_notices)
    app.router.add_post("/api/admin/notice/create", api_admin_notice_create)
    app.router.add_post("/api/admin/notice/dismiss", api_admin_notice_dismiss)
    app.router.add_get("/api/admin/stats", api_admin_stats)
    app.router.add_get("/api/admin/history", api_admin_history)
    app.router.add_get("/api/admin/squads", api_admin_squads)
    app.router.add_get("/api/admin/settings", api_admin_settings)
    app.router.add_post("/api/admin/settings", api_admin_settings)
    app.router.add_post("/api/admin/bulk", api_admin_bulk_action)
    app.router.add_get("/api/admin/logs", api_admin_logs)
    app.router.add_get("/api/admin/funds", api_admin_funds)
    app.router.add_post("/api/admin/fund/action", api_admin_fund_action)
    app.router.add_get("/api/admin/fund/settings", api_admin_fund_settings)
    app.router.add_post("/api/admin/fund/settings", api_admin_fund_settings)
    app.router.add_get("/api/admin/bot/settings", api_admin_bot_settings)
    app.router.add_post("/api/admin/bot/settings", api_admin_bot_settings)

    # Reseller API (API key auth, CORS open)
    app.router.add_get("/api/v1/ping", api_v1_ping)
    app.router.add_get("/api/v1/me", api_v1_me)
    app.router.add_get("/api/v1/plans", api_v1_plans)
    app.router.add_post("/api/v1/launch", api_v1_launch)
    app.router.add_get("/api/v1/orders", api_v1_orders)
    app.router.add_get("/api/v1/orders/{oid}", api_v1_order)
    app.router.add_get("/api/v1/guild", api_v1_guild)
    app.router.add_route("OPTIONS", "/api/v1/{tail:.*}", api_v1_ping)
    app.router.add_get("/api/user/api/keys", api_user_api_keys)
    app.router.add_post("/api/user/api/keys", api_user_api_keys)
    app.router.add_post("/api/user/api/keys/delete", api_user_api_key_delete)
    app.router.add_get("/api/admin/api/keys", api_admin_api_keys)
    app.router.add_post("/api/admin/api/keys", api_admin_api_keys)

    return app


async def main():
    print_colored("========================================================", Colors.MAGENTA)
    print_colored("          J X E   B R   R A N K   G L O R Y             ", Colors.MAGENTA)
    print_colored("        Modern Web System - Free Fire Automation        ", Colors.CYAN)
    print_colored("========================================================", Colors.MAGENTA)

    br_engine.MAX_CONCURRENT_MATCHES = MAX_CONCURRENT_PER_MEMBER
    br_engine.MAX_TOTAL_MATCHES = MAX_CONCURRENT_MATCHES
    app = create_web_app()
    runner = aiohttp.web.AppRunner(app)
    await runner.setup()
    site = aiohttp.web.TCPSite(runner, WEB_HOST, WEB_PORT)
    await site.start()

    print_success(f"SG BR Rank Glory Web Server Online -> http://localhost:{WEB_PORT}")
    print_info(f"User Portal      : http://localhost:{WEB_PORT}/")
    print_info(f"Guild Dashboard  : http://localhost:{WEB_PORT}/dashboard")
    print_info(f"Live Console     : http://localhost:{WEB_PORT}/index")
    print_info(f"Admin Panel      : http://localhost:{WEB_PORT}/admin-panel")

    # Autoload active squad files
    existing_teams = load_all_team_files()
    if existing_teams:
        print_info(f"Auto-loading {len(existing_teams)} active squad teams from {TEAMS_DIR}...")
        for team in existing_teams:
            gid = team.get("group_id", "default")
            reg = team.get("region", "BD")
            clan = team.get("clan_id", "")
            for a in team.get("accounts", []):
                uid = str(a.get("uid"))
                pwd = str(a.get("password"))
                if uid and pwd and uid not in bot_state.account_workers:
                    ak_val = a.get("aes_ak")
                    if isinstance(ak_val, str) and ak_val:
                        try: ak_val = bytes.fromhex(ak_val)
                        except Exception: ak_val = AES_KEY
                    elif not isinstance(ak_val, (bytes, bytearray)):
                        ak_val = AES_KEY

                    iv_val = a.get("iv_i")
                    if isinstance(iv_val, str) and iv_val:
                        try: iv_val = bytes.fromhex(iv_val)
                        except Exception: iv_val = AES_IV
                    elif not isinstance(iv_val, (bytes, bytearray)):
                        iv_val = AES_IV

                    st_val = int(a.get("server_time") or time.time())
                    tok_val = a.get("jwt_token") or a.get("token")

                    cached_entry = {
                        "uid": uid,
                        "password": pwd,
                        "account_id": str(a.get("account_id") or uid),
                        "nickname": str(a.get("nickname") or f"SG_{uid[-4:]}"),
                        "region": reg,
                        "level": int(a.get("level", 2) or 2),
                        "exp": int(a.get("exp", 48) or 48),
                        "likes": 0,
                        "token": tok_val,
                        "server_url": _normalize_server_url(a.get("server_url"), reg),
                        "functional_addrs": a.get("functional_addrs") or ("" if str(reg).upper() == "IND" else "202.81.106.94:39699"),
                        "informational_addrs": a.get("informational_addrs") or ("" if str(reg).upper() == "IND" else "202.81.106.13:39801"),
                        "access_token": a.get("access_token"),
                        "auth_type": "guest",
                        "auth_uid": uid,
                        "auth_password": pwd,
                        "release_version": "OB55",
                        "client_version": "1.132.21",
                        "aes_ak": ak_val,
                        "iv_i": iv_val,
                        "server_time": st_val,
                    }
                    _is_team_tok_fresh = (time.time() - float(team.get("created_at") or 0)) < br_engine.TOKEN_CACHE_TTL
                    _existing_c = br_engine.cache_get(uid) or cache_get(uid)
                    if not cached_entry.get("access_token") and isinstance(_existing_c, dict) and _existing_c.get("access_token"):
                        cached_entry["access_token"] = _existing_c["access_token"]
                    if tok_val and cached_entry.get("access_token") and _is_team_tok_fresh:
                        cache_set(uid, cached_entry)
                        br_engine.cache_set(uid, cached_entry)
                    bot_state.register_account(
                        uid=str(cached_entry["account_id"]),
                        nickname=cached_entry["nickname"],
                        region=reg,
                        level=cached_entry["level"],
                        exp=cached_entry["exp"],
                        likes=0,
                        token=tok_val,
                        auth_uid=uid,
                        group_id=gid,
                        clan_id=str(clan),
                    )
                    bot_state.update_status(str(cached_entry["account_id"]), "CONNECTING", 0)

                    task = asyncio.create_task(br_engine.account_loop_guest(uid, pwd, region_override=reg, clan_override=clan, group_id=gid))
                    bot_state.account_workers[uid] = task
                    print_success(f"Autoloaded squad bot UID: {uid} | Clan: {clan}")

    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print_warning("SG Web System stopped.")
