"""
xc.py - Bulk guild (clan) join tool.

Reads JWTs from a JSON file and sends RequestJoinClan for every account.
Default file is this project's accounts.json.

Standalone use:
    python3 xc.py
Or from code:
    from xc import bulk_join_from_accounts
    stats = bulk_join_from_accounts("3101807266", workers=200)
"""

import os
import re
import sys
import json
import time
import base64
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# Same key/iv that app.py uses for the clan payload.
AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

OB_VERSION = "OB56"
# The clan server only accepts the release that signed the account JWT.
# After an OB update the JWT carries the new release, so try both.
JOIN_RELEASES = ("OB56", "OB55", "OB54")
REGION_BASES = {
    "IND": "https://client.ind.freefiremobile.com",
    "BD": "https://clientbp.ggblueshark.com",
    "SG": "https://clientbp.ggblueshark.com",
    "ID": "https://clientbp.ggblueshark.com",
    "PK": "https://clientbp.ggblueshark.com",
    "ME": "https://clientbp.ggblueshark.com",
    "BR": "https://client.us.freefiremobile.com",
    "US": "https://client.us.freefiremobile.com",
}

MAX_WORKERS = 200
DEFAULT_ACCOUNTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "accounts.json")

_print_lock = threading.Lock()


def log(msg):
    with _print_lock:
        print(msg, flush=True)


def ok(m):
    log(f"   \033[92m✅\033[0m {m}")


def err(m):
    log(f"   \033[91m❌\033[0m {m}")


def info(m):
    log(f"   \033[96mℹ\033[0m {m}")


def warn(m):
    log(f"   \033[93m⚠\033[0m {m}")


_session = requests.Session()
_session.verify = False
_adapter = HTTPAdapter(
    pool_connections=MAX_WORKERS,
    pool_maxsize=MAX_WORKERS,
    max_retries=0,
    pool_block=False,
)
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)


def RishuxEncryption(data: bytes) -> bytes:
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(data, AES.block_size))


def RishuxVarint(number: int) -> bytes:
    result = bytearray()
    while number > 127:
        result.append((number & 127) | 128)
        number >>= 7
    result.append(number)
    return bytes(result)


def RishuxGuildPayload(guild_id: int) -> bytes:
    return (RishuxVarint(8) + RishuxVarint(guild_id) +
            RishuxVarint(16) + RishuxVarint(1))


def decode_jwt(jwt: str) -> dict:
    try:
        p = jwt.split(".")[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p))
    except Exception:
        return {}


def jwt_expired(jwt: str) -> bool:
    d = decode_jwt(jwt)
    exp = d.get("exp", 0)
    return exp != 0 and exp <= time.time()


def jwt_release(jwt: str) -> str:
    """Release version that the login server signed this JWT with."""
    r = str(decode_jwt(jwt).get("release_version") or "").strip().upper()
    return r if r.startswith("OB") else ""


def _collect_jwts(obj, out):
    if isinstance(obj, list):
        for item in obj:
            _collect_jwts(item, out)
        return
    if not isinstance(obj, dict):
        return

    jwt = None
    for k in ("jwt", "jwt_token", "token", "access_token_jwt"):
        v = obj.get(k)
        if isinstance(v, str) and v.count(".") == 2 and v.startswith("eyJ"):
            jwt = v
            break

    if jwt:
        meta = decode_jwt(jwt)
        acc_id = (obj.get("account_id")
                  or meta.get("account_id")
                  or meta.get("external_id"))
        nickname = (obj.get("nickname")
                    or obj.get("name")
                    or meta.get("nickname")
                    or str(acc_id or "?"))
        out.append({
            "jwt": jwt,
            "account_id": acc_id,
            "nickname": nickname,
            "region": str(obj.get("region") or "IND").upper(),
            "server_url": obj.get("server_url") or "",
        })
        return

    for k in ("accounts", "users", "data", "list", "jwt_list"):
        if k in obj:
            _collect_jwts(obj[k], out)
            return


def load_jwt_json(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    content = re.sub(r",\s*([}\]])", r"\1", content)

    records = []
    try:
        _collect_jwts(json.loads(content), records)
    except json.JSONDecodeError:
        pass

    if not records:
        for m in re.finditer(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', content):
            jwt = m.group(0)
            meta = decode_jwt(jwt)
            records.append({
                "jwt": jwt,
                "account_id": meta.get("account_id"),
                "nickname": meta.get("nickname", "?"),
                "region": str(meta.get("noti_region") or "IND").upper(),
                "server_url": "",
            })

    seen, out = set(), []
    for r in records:
        if r["jwt"] in seen:
            continue
        seen.add(r["jwt"])
        out.append(r)
    return out


def RishuxRequest(base_url: str, jwt: str, payload: bytes, release: str = None):
    headers = {
        "Host": base_url.replace("https://", "").replace("http://", "").split("/")[0],
        "User-Agent": "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "X-GA-SV": str(int(time.time())),
        "Authorization": f"Bearer {jwt}",
        "X-GA": "v1 1",
        "ReleaseVersion": release or OB_VERSION,
        "Content-Type": "application/octet-stream",
        "X-Unity-Version": "2022.3.47f1",
    }
    try:
        r = _session.post(f"{base_url}/RequestJoinClan",
                          headers=headers,
                          data=RishuxEncryption(payload),
                          timeout=15)
        return r.status_code, r.content
    except requests.RequestException as e:
        return None, str(e)


def process_record(rec, guild_id, stats, total):
    jwt = rec["jwt"]
    acc_id = rec.get("account_id") or "?"
    nickname = rec.get("nickname") or "?"

    if jwt_expired(jwt):
        with stats["lock"]:
            stats["processed"] += 1
            stats["failed"] += 1
            n = stats["processed"]
        err(f"[{n}/{total}] {acc_id} ({nickname}) — JWT expired")
        return

    payload = RishuxGuildPayload(int(guild_id))
    status, body = None, None

    bases = []
    if rec.get("server_url"):
        bases.append(str(rec["server_url"]).rstrip("/"))
    reg = str(rec.get("region") or "IND").upper()
    if REGION_BASES.get(reg) and REGION_BASES[reg] not in bases:
        bases.append(REGION_BASES[reg])
    for base in REGION_BASES.values():
        if base not in bases:
            bases.append(base)

    releases = []
    for r in (jwt_release(jwt),) + JOIN_RELEASES:
        if r and r not in releases:
            releases.append(r)

    for base in bases:
        for rel in releases:
            status, body = RishuxRequest(base, jwt, payload, rel)
            if status == 200:
                break
            txt = body if isinstance(body, str) else (body or b"").decode("utf-8", errors="ignore")
            if "PROTOCOL_NOT_AVAILABLE" in txt or "signature is invalid" in txt.lower():
                # This release does not match the account JWT or the server;
                # try the other release on the same host.
                continue
            # Any other answer is the same on every host.
            break
        if status == 200:
            break
        if isinstance(body, bytes) and b"PROTOCOL_NOT_AVAILABLE" in body:
            # Other hosts give the same answer, no point in retrying them.
            break

    with stats["lock"]:
        stats["processed"] += 1
        n = stats["processed"]
        if status == 200:
            stats["success"] += 1
            ok(f"[{n}/{total}] {acc_id} ({nickname}) → guild {guild_id} ✓")
        else:
            stats["failed"] += 1
            extra = ""
            if isinstance(body, bytes) and body:
                extra = f"  body={body[:40].hex()}"
                try:
                    stats["last_error"] = body[:120].decode("utf-8", errors="ignore").strip()
                except Exception:
                    pass
            elif isinstance(body, str) and body:
                stats["last_error"] = body[:120]
            err(f"[{n}/{total}] {acc_id} ({nickname}) → guild {guild_id} ✗ HTTP {status}{extra}")


def bulk_join(guild_id, records, workers: int = MAX_WORKERS, quiet: bool = False) -> dict:
    """Join every record's account to guild_id. Returns a stats dict."""
    total = len(records)
    if not total:
        return {"processed": 0, "success": 0, "failed": 0, "total": 0, "elapsed": 0.0}

    workers = max(1, min(int(workers or MAX_WORKERS), MAX_WORKERS, total))
    stats = {"processed": 0, "success": 0, "failed": 0, "last_error": "", "lock": threading.Lock()}

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process_record, rec, guild_id, stats, total) for rec in records]
        for _ in as_completed(futures):
            pass
    elapsed = time.time() - t0

    if not quiet:
        print()
        print("=" * 62)
        print("📊 SUMMARY")
        print(f"   Guild ID : {guild_id}")
        print(f"   ✅ Success: {stats['success']}")
        print(f"   ❌ Failed : {stats['failed']}")
        print(f"   📦 Total  : {stats['processed']}")
        print(f"   ⏱  Time   : {elapsed:.1f}s")
        if elapsed > 0:
            print(f"   ⚡ Rate   : {stats['processed'] / elapsed:.0f} req/s")
        print("=" * 62)

    return {
        "processed": stats["processed"],
        "success": stats["success"],
        "failed": stats["failed"],
        "total": total,
        "elapsed": round(elapsed, 2),
        "last_error": stats.get("last_error", ""),
    }


def bulk_join_from_accounts(guild_id, path: str = None, workers: int = MAX_WORKERS, quiet: bool = False) -> dict:
    """Load JWTs from path (default: project accounts.json) and join guild_id."""
    path = path or DEFAULT_ACCOUNTS_FILE
    records = load_jwt_json(path)
    if not quiet:
        info(f"Loaded {len(records)} JWT(s) from {path}")
        print(f"  Guild ID  : {guild_id}")
    return bulk_join(guild_id, records, workers=workers, quiet=quiet)


def print_banner():
    os.system("cls" if os.name == "nt" else "clear")
    print("\n\033[1;36m")
    print("██████╗ ██╗███████╗██╗  ██╗██╗   ██╗")
    print("██╔══██╗██║██╔════╝██║  ██║██║   ██║")
    print("██████╔╝██║███████╗███████║██║   ██║")
    print("██╔══██╗██║╚════██║██╔══██║██║   ██║")
    print("██║  ██║██║███████║██║  ██║╚██████╔╝")
    print("╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝ ╚═════╝")
    print("\033[0m   \033[1;33mCREATED BY RISHU 👑\033[0m\n")


def main():
    print_banner()

    while True:
        path = input(f"Path Of Ur Jwt Json File [{DEFAULT_ACCOUNTS_FILE}]: ").strip() or DEFAULT_ACCOUNTS_FILE
        if not os.path.exists(path):
            err(f"File not found: {path}")
            continue
        try:
            records = load_jwt_json(path)
        except Exception as e:
            err(f"Failed to read: {e}")
            continue
        if not records:
            err("No JWTs found in that file")
            continue
        info(f"Loaded {len(records)} JWT(s) from {path}")
        break

    while True:
        raw = input("[?] Enter Guild ID: ").strip()
        if raw.isdigit() and int(raw) > 0:
            guild_id = int(raw)
            break
        err("Invalid Guild Id")

    bulk_join(guild_id, records)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[!] Stopped.")
        sys.exit(0)
