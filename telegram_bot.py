"""Telegram bot for NXKHIL.

The bot runs inside the web app (long polling), so the admin only has to
paste the BotFather token in the Admin Panel. Users launch squads and add
funds inside Telegram. The admin gets full access to users, credits,
prices and fund requests.
"""

import asyncio
import json
import os
import time

import aiohttp

DATA_DIR = os.environ.get("DATA_DIR") or ("/data" if os.path.isdir("/data") else os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(DATA_DIR, "telegram.json")

DEFAULT_SITE = (os.environ.get("PUBLIC_URL") or "https://nxkhil-production.up.railway.app").rstrip("/")
API_URL = "https://api.telegram.org/bot{token}/{method}"

REGIONS = [
    ("IND", "India"),
    ("BD", "Bangladesh"),
    ("ID", "Indonesia"),
    ("PK", "Pakistan"),
    ("ME", "Middle East"),
    ("VN", "Vietnam"),
    ("TH", "Thailand"),
    ("BR", "Brazil"),
    ("NA", "North America"),
]
BOT_COUNTS = [1, 2, 3, 4]


def _defaults() -> dict:
    return {
        "token": "",
        "enabled": True,
        "admins": [],
        "site_url": DEFAULT_SITE,
        "offset": 0,
        "updated": 0,
    }


def _clean_admins(raw) -> list:
    out = []
    if isinstance(raw, str):
        raw = raw.replace(";", ",").replace(" ", ",").split(",")
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        try:
            value = int(str(item).strip())
        except (TypeError, ValueError):
            continue
        if value > 0 and value not in out:
            out.append(value)
    return out


def load_config() -> dict:
    cfg = _defaults()
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    cfg["token"] = str(cfg.get("token") or "").strip()
    cfg["site_url"] = str(cfg.get("site_url") or DEFAULT_SITE).strip().rstrip("/") or DEFAULT_SITE
    cfg["admins"] = _clean_admins(cfg.get("admins"))
    cfg["enabled"] = bool(cfg.get("enabled", True))
    try:
        cfg["offset"] = int(cfg.get("offset") or 0)
    except (TypeError, ValueError):
        cfg["offset"] = 0
    return cfg


def save_config(cfg: dict):
    cfg = dict(cfg)
    cfg["token"] = str(cfg.get("token") or "").strip()
    cfg["site_url"] = str(cfg.get("site_url") or DEFAULT_SITE).strip().rstrip("/") or DEFAULT_SITE
    cfg["admins"] = _clean_admins(cfg.get("admins"))
    cfg["enabled"] = bool(cfg.get("enabled", True))
    cfg["updated"] = time.time()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def is_admin(uid) -> bool:
    try:
        return int(uid) in set(load_config()["admins"])
    except (TypeError, ValueError):
        return False


def _app():
    """Web app module (imported late to avoid a circular import)."""
    import app as webapp
    return webapp


def _user_keyboard(site: str) -> list:
    return [
        [{"text": "🚀 Launch Bot", "callback_data": "launch"}],
        [{"text": "💰 Add Funds", "callback_data": "addfund"}],
    ]


def _admin_keyboard(site: str) -> list:
    return [
        [{"text": "📊 Stats", "callback_data": "stats"}, {"text": "💳 Pending Funds", "callback_data": "funds"}],
        [{"text": "👥 Users", "callback_data": "users"}],
        [{"text": "🚀 Launch Bot", "callback_data": "launch"}, {"text": "💰 Add Funds", "callback_data": "addfund"}],
        [{"text": "🛠 Admin Panel", "url": f"{site}/admin-panel"}],
    ]


def _region_keyboard() -> list:
    rows, row = [], []
    for code, label in REGIONS:
        row.append({"text": label, "callback_data": f"lreg:{code}"})
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": "❌ Cancel", "callback_data": "lq"}])
    return rows


def _count_keyboard() -> list:
    return [
        [{"text": "1 Bot", "callback_data": "lcnt:1"}, {"text": "2 Bots", "callback_data": "lcnt:2"}],
        [{"text": "3 Bots", "callback_data": "lcnt:3"}, {"text": "4 Bots (Full Squad)", "callback_data": "lcnt:4"}],
        [{"text": "❌ Cancel", "callback_data": "lq"}],
    ]


def _launch_confirm_keyboard() -> list:
    return [
        [{"text": "✅ Launch", "callback_data": "lgo"}],
        [{"text": "❌ Cancel", "callback_data": "lq"}],
    ]


def _find_user_by_tg(uid) -> str:
    webapp = _app()
    for name, u in webapp.load_users().items():
        if str(u.get("tg_id") or "") == str(uid):
            return name
    return ""


def _ensure_user(uid, chat: dict = None) -> str:
    """Username linked to this Telegram ID. Makes an account when needed."""
    name = _find_user_by_tg(uid)
    if name:
        return name
    webapp = _app()
    users = webapp.load_users()
    name = f"tg{uid}"
    if name in users:
        users[name]["tg_id"] = str(uid)
    else:
        chat = chat or {}
        users[name] = {
            "password": webapp._hash_password(webapp.secrets.token_hex(8)),
            "is_admin": False,
            "credits": 0,
            "guilds": [],
            "created": time.time(),
            "tg_id": str(uid),
            "tg_name": str(chat.get("username") or chat.get("first_name") or "")[:40],
        }
    webapp.save_users(users)
    return name


def _welcome(admin: bool, site: str, name: str = "") -> str:
    balance = ""
    if name:
        webapp = _app()
        user = webapp.load_users().get(name) or {}
        balance = f"\n💰 Aapka balance: {_fmt_credits(user.get('credits', 0))} credits"
    if not admin:
        return (
            "🚀 NXKHIL\n\n"
            "Sab kuch yahin Telegram par hota hai.\n\n"
            "🚀 Launch Bot — region, clan ID aur bots chuno. Launch yahin hoga.\n"
            "💰 Add Funds — UPI se paisa bhejo, credits apne aap add ho jayenge.\n\n"
            f"1 bot = 1 credit.{balance}\n\n"
            "Website par pehle se account hai? /link <username> <password>\n"
            "Apni Telegram ID: /id"
        )
    return (
        "🚀 NXKHIL ADMIN\n\n"
        "Aapko pura access hai. Launch aur Add Funds bhi yahin chalte hain.\n\n"
        "Commands:\n"
        "/stats — site stats\n"
        "/users — user list\n"
        "/user <name> — ek user ki detail\n"
        "/add <name> <credits> — credits add\n"
        "/set <name> <credits> — credits set\n"
        "/price <name> <rupees> — user ka price (0 = default)\n"
        "/funds — pending Add Fund requests\n"
        "/approve <id> — fund request approve\n"
        "/reject <id> — fund request reject\n"
        "/notice <text> — website notice bhejo\n"
        "/id — apni Telegram ID"
    )


def _fmt_credits(value) -> str:
    try:
        num = float(value or 0)
    except (TypeError, ValueError):
        return "0"
    if abs(num - round(num)) < 0.005:
        return str(int(round(num)))
    return f"{num:.2f}".rstrip("0").rstrip(".")


def _user_line(name: str) -> str:
    webapp = _app()
    users = webapp.load_users()
    st = webapp.load_fund()["settings"]
    user = users.get(name) or {}
    rate = webapp._user_rate(user, st)
    return (
        f"👤 {name}\n"
        f"💰 Balance: {_fmt_credits(user.get('credits', 0))} credits\n"
        f"🤖 1 bot = 1 credit · 1 credit = Rs {_fmt_credits(rate)}"
    )


def _fund_plan_text(name: str) -> str:
    webapp = _app()
    users = webapp.load_users()
    st = webapp.load_fund()["settings"]
    user = users.get(name) or {}
    rate = webapp._user_rate(user, st)
    min_amt = webapp._fund_min_amount(st)
    note = str(st.get("note") or "").strip()
    lines = [
        "💰 Add Funds",
        "",
        f"Balance: {_fmt_credits(user.get('credits', 0))} credits",
        f"1 credit = Rs {_fmt_credits(rate)} · minimum Rs {min_amt}",
        f"4 credits = Rs {_fmt_credits(rate * 4)} · 8 credits = Rs {_fmt_credits(rate * 8)}",
        "",
    ]
    if note:
        lines.append(f"Note: {note}")
    lines += ["Payment UPI se hogi. Pay karne ke baad credits apne aap add ho jayenge.",
              "", "Kitne rupees bhejne hain? Sirf number likho (jaise 50)."]
    return "\n".join(lines)


def _squads_text(name: str) -> str:
    webapp = _app()
    teams = [t for t in webapp.load_all_team_files() if webapp._team_owner(t) == name]
    if not teams:
        return "🏰 Abhi koi squad nahi hai.\n\n🚀 Launch Bot se naya squad banao."
    teams.sort(key=lambda t: float(t.get("created_at") or t.get("created") or 0), reverse=True)
    lines = [f"🏰 Aapke squads ({len(teams)}):", ""]
    for t in teams[:20]:
        bots = t.get("accounts") or []
        lines.append(
            f"• Clan {t.get('clan_id') or '—'} · {str(t.get('region') or '').upper()} · "
            f"{len(bots)} bots · #{t.get('group_id') or '—'}"
        )
    return "\n".join(lines)


def _launch_summary(region: str, clan: str, count: int, balance: float) -> str:
    return (
        "🚀 Launch confirm karo\n\n"
        f"🌍 Region: {region}\n"
        f"🎯 Clan ID: {clan}\n"
        f"🤖 Bots: {count}\n"
        f"💳 Cost: {count} credits\n"
        f"💰 Balance: {_fmt_credits(balance)} credits\n"
        f"➡️ Launch ke baad: {_fmt_credits(max(0, balance - count))} credits"
    )


def _stats_text() -> str:
    webapp = _app()
    users = webapp.load_users()
    fund = webapp.load_fund()
    accs = list(webapp.bot_state.accounts.values())
    online = 0
    for a in accs:
        if a.get("is_paused"):
            continue
        status = str(a.get("status", "")).upper()
        if any(k in status for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING")):
            online += 1
    pending = [r for r in fund.get("requests") or [] if r.get("status") == "pending"]
    credits = round(sum(float(u.get("credits", 0) or 0) for u in users.values()), 2)
    return (
        "📊 NXKHIL Stats\n\n"
        f"👥 Users: {len(users)}\n"
        f"💰 Credits: {_fmt_credits(credits)}\n"
        f"💳 Pending funds: {len(pending)}\n"
        f"🤖 Bots: {len(accs)} (online {online})\n"
        f"🏆 Matches: {webapp.bot_state.total_matches}"
    )


def _users_text(limit: int = 25) -> str:
    webapp = _app()
    users = webapp.load_users()
    fst = webapp.load_fund()["settings"]
    rows = sorted(users.items(), key=lambda kv: kv[1].get("created", 0), reverse=True)[:limit]
    if not rows:
        return "Koi user nahi hai."
    lines = [f"👥 Users ({len(users)} total, latest {len(rows)}):", ""]
    for name, u in rows:
        rate = webapp._user_rate(u, fst)
        tag = " (own price)" if u.get("credit_rate") else ""
        lines.append(f"• {name} — {_fmt_credits(u.get('credits', 0))} credits — Rs {_fmt_credits(rate)}/credit{tag}")
    return "\n".join(lines)


def _user_text(name: str) -> str:
    webapp = _app()
    users = webapp.load_users()
    fst = webapp.load_fund()["settings"]
    name = (name or "").strip().lower()
    u = users.get(name)
    if not u:
        return f"❌ User '{name}' nahi mila."
    rate = webapp._user_rate(u, fst)
    default_rate = webapp._fund_rate(fst)
    admin = " (admin)" if u.get("is_admin") else ""
    return (
        f"👤 {name}{admin}\n\n"
        f"💰 Credits: {_fmt_credits(u.get('credits', 0))}\n"
        f"🏷 Price: Rs {_fmt_credits(rate)} per credit"
        + (" (own price)" if u.get("credit_rate") else f" (default Rs {_fmt_credits(default_rate)})")
        + f"\n🏰 Squads: {len(u.get('guilds') or [])}"
    )


def _funds_text() -> str:
    webapp = _app()
    data = webapp.load_fund()
    pending = [r for r in data.get("requests") or [] if r.get("status") == "pending"]
    pending.sort(key=lambda r: r.get("created", 0), reverse=True)
    if not pending:
        return "✅ Koi pending fund request nahi hai."
    lines = [f"💳 Pending requests ({len(pending)}):", ""]
    for r in pending[:15]:
        utr = str(r.get("utr") or "").strip()
        lines.append(
            f"• {r.get('username')} — {_fmt_credits(r.get('credits'))} credits — Rs {r.get('amount')}\n"
            f"  {('UTR ' + utr + ' · ') if utr else ''}id {r.get('id')}"
        )
    lines.append("\nApprove: /approve <id>\nReject: /reject <id>")
    return "\n".join(lines)


class TelegramBot:
    def __init__(self):
        self.task = None
        self.http = None
        self.running = False
        self.username = ""
        self.error = ""
        self.last_poll = 0
        self.handled = 0
        self._key = None
        self._state = {}
        self._launch_tasks = set()

    def status(self) -> dict:
        return {
            "running": bool(self.running and self.task and not self.task.done()),
            "username": self.username,
            "error": self.error,
            "last_poll": self.last_poll,
            "handled": self.handled,
        }

    async def apply(self):
        cfg = load_config()
        key = (cfg["token"], bool(cfg["enabled"]), tuple(cfg["admins"]), cfg["site_url"])
        if self.task and not self.task.done() and key == self._key:
            return
        await self.stop()
        self._key = key
        if cfg["enabled"] and cfg["token"]:
            self.task = asyncio.create_task(self._run(cfg["token"]))

    async def stop(self):
        task = self.task
        self.task = None
        self.running = False
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        if self.http is not None:
            try:
                await self.http.close()
            except Exception:
                pass
            self.http = None

    async def _api(self, token: str, method: str, payload: dict, timeout: int = 20):
        if self.http is None or getattr(self.http, "closed", False):
            self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout + 10))
        try:
            async with self.http.post(API_URL.format(token=token, method=method), json=payload,
                                      timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                data = await resp.json(content_type=None)
                if not isinstance(data, dict):
                    return {"ok": False, "description": f"HTTP {resp.status}"}
                if resp.status == 401:
                    self.error = "Bot token galat hai (Unauthorized)."
                elif resp.status == 409:
                    self.error = "Is token par pehle se koi bot chal raha hai."
                return data
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.error = str(exc)[:200]
            return None

    async def _send(self, token: str, chat_id, text: str, keyboard=None):
        payload = {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}
        if keyboard:
            payload["reply_markup"] = {"inline_keyboard": keyboard}
        return await self._api(token, "sendMessage", payload)

    async def _notify_admins(self, token: str, text: str, keyboard=None):
        for aid in load_config()["admins"]:
            await self._send(token, aid, text, keyboard)

    async def _notify_user(self, token: str, username: str, text: str):
        webapp = _app()
        tg_id = str((webapp.load_users().get(username) or {}).get("tg_id") or "")
        if tg_id.isdigit():
            await self._send(token, tg_id, text, _user_keyboard(load_config()["site_url"]))

    async def _run(self, token: str):
        self.running = True
        self.error = ""
        me = await self._api(token, "getMe", {})
        if not me or not me.get("ok"):
            self.error = (me or {}).get("description") or self.error or "Bot token check failed."
            self.running = False
            return
        self.username = str((me.get("result") or {}).get("username") or "")
        self.error = ""
        try:
            while True:
                cfg = load_config()
                if not cfg["enabled"] or cfg["token"] != token:
                    return
                updates = await self._api(
                    token,
                    "getUpdates",
                    {"offset": cfg["offset"] + 1, "timeout": 25, "allowed_updates": ["message", "callback_query"]},
                    timeout=40,
                )
                self.last_poll = time.time()
                if updates is None:
                    await asyncio.sleep(3)
                    continue
                if not updates.get("ok"):
                    self.error = str(updates.get("description") or "getUpdates failed")
                    await asyncio.sleep(5)
                    continue
                self.error = ""
                for upd in updates.get("result") or []:
                    try:
                        await self._on_update(token, upd)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        self.error = str(exc)[:200]
                    self.handled += 1
                    try:
                        cfg = load_config()
                        cfg["offset"] = max(int(cfg.get("offset") or 0), int(upd.get("update_id") or 0))
                        save_config(cfg)
                    except Exception:
                        pass
                await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            raise
        finally:
            self.running = False

    async def _on_update(self, token: str, upd: dict):
        if "message" in upd:
            await self._on_message(token, upd["message"])
        elif "callback_query" in upd:
            await self._on_callback(token, upd["callback_query"])

    async def _handle_input(self, token: str, chat_id, uid, text: str, state: dict):
        webapp = _app()
        site = load_config()["site_url"]
        step = state.get("step")
        if step == "clan":
            clan = "".join(ch for ch in text if ch.isdigit())
            if len(clan) < 5 or len(clan) > 20:
                await self._send(token, chat_id, "❌ Clan ID sirf numbers hota hai (5 se 20 digits).", _user_keyboard(site))
                return
            self._state[chat_id] = {"step": "count", "region": state.get("region") or "BOSS", "clan": clan}
            await self._send(token, chat_id, f"🎯 Clan ID: {clan}\n\nKitne bots launch karne hain?", _count_keyboard())
            return
        if step == "amount":
            raw = text.replace(",", "").replace("₹", "").replace("rs", "").replace("RS", "").strip()
            try:
                amount = int(float(raw))
            except (TypeError, ValueError):
                await self._send(token, chat_id, "❌ Sirf number likho, jaise 50")
                return
            st = webapp.load_fund()["settings"]
            min_amt = webapp._fund_min_amount(st)
            if amount < min_amt:
                await self._send(token, chat_id, f"❌ Minimum Rs {min_amt} hai. Dobara likho.")
                return
            name = _ensure_user(uid)
            ready = [g for g in webapp.gateway_options(st) if g.get("ready")]
            if not ready:
                self._state.pop(chat_id, None)
                await self._send(token, chat_id, "❌ Koi payment gateway on nahi hai. Admin se baat karo.",
                                 _user_keyboard(site))
                return
            if len(ready) > 1:
                self._state[chat_id] = {"step": "choose_gw", "amount": amount}
                rows = [[{"text": f"💳 {g['label']}", "callback_data": f"fgw:{g['name']}:{amount}"}] for g in ready]
                rows.append([{"text": "❌ Cancel", "callback_data": "lq"}])
                await self._send(
                    token, chat_id,
                    f"💸 Rs {amount} ka payment\n\nGateway chuno — dono alag hain:",
                    rows,
                )
                return
            self._state.pop(chat_id, None)
            await self._make_order(token, chat_id, name, amount, ready[0]["name"])
            return
        if step == "choose_gw":
            self._state.pop(chat_id, None)
            await self._send(token, chat_id, "❌ Gateway chuno (buttons se).", _user_keyboard(site))
            return
        self._state.pop(chat_id, None)

    async def _make_order(self, token: str, chat_id, name: str, amount: int, gateway: str):
        """Create the payment order on one gateway and show the QR."""
        webapp = _app()
        result = await webapp.create_fund_order(name, amount, token, chat_id, gateway=gateway)
        if not result.get("ok"):
            await self._send(token, chat_id, f"❌ {result.get('error') or 'Payment order failed'}",
                             _user_keyboard(load_config()["site_url"]))
            return
        order_id = str(result.get("order_id") or "")
        credits = _fmt_credits(result.get("credits"))
        label = str(result.get("gateway") or gateway)
        label = "FamPay" if label == "fampay" else "FamGateway"
        caption = (
            f"💸 Rs {amount} ka payment — {label}\n\n"
            f"🤖 {credits} credits milenge\n"
            f"💰 Abhi balance: {_fmt_credits((webapp.load_users().get(name) or {}).get('credits', 0))} credits\n\n"
            "QR scan karke ya link se pay karo. Payment ke baad credits apne aap add ho jayenge."
        )
        buttons = []
        pay_url = str(result.get("checkout_url") or "")
        if pay_url.startswith("http"):
            buttons.append([{"text": "💳 Pay karo", "url": pay_url}])
        buttons.append([{"text": "✅ Payment check karo", "callback_data": f"fpchk:{order_id}"}])
        qr_url = str(result.get("qr_url") or "")
        sent = None
        if qr_url.startswith("http"):
            sent = await self._api(token, "sendPhoto", {
                "chat_id": chat_id, "photo": qr_url, "caption": caption[:1000],
                "reply_markup": {"inline_keyboard": buttons},
            })
        if not sent or not sent.get("ok"):
            await self._send(token, chat_id, caption, buttons)
        task = asyncio.create_task(self._watch_order(token, chat_id, name, order_id))
        self._launch_tasks.add(task)
        task.add_done_callback(self._launch_tasks.discard)

    async def _watch_order(self, token: str, chat_id, name: str, order_id: str):
        """Wait for the gateway to confirm the payment, then tell the user."""
        webapp = _app()
        site = load_config()["site_url"]
        for _ in range(100):
            await asyncio.sleep(8)
            try:
                result = await webapp.check_fund_order(order_id)
            except Exception:
                continue
            status = str(result.get("status") or "")
            if status == "paid":
                await self._send(
                    token, chat_id,
                    f"✅ Payment mil gaya!\n\n+{_fmt_credits(result.get('credits'))} credits add ho gaye.\n"
                    f"💰 Naya balance: {_fmt_credits(result.get('balance'))} credits",
                    _user_keyboard(site),
                )
                await self._notify_admins(
                    token,
                    f"💳 Payment auto-approved\n\n{name} — +{_fmt_credits(result.get('credits'))} credits\n"
                    f"Balance: {_fmt_credits(result.get('balance'))} credits",
                )
                return
            if status in ("expired", "failed"):
                await self._send(token, chat_id,
                                 "⌛ Payment confirm nahi hua. Order band ho gaya.\n\nAdd Funds dobara try karo.",
                                 _user_keyboard(site))
                return

    async def _start_launch(self, token: str, chat_id, uid):
        name = _ensure_user(uid)
        webapp = _app()
        site = load_config()["site_url"]
        user = webapp.load_users().get(name) or {}
        balance = float(user.get("credits", 0) or 0)
        if balance < 1:
            await self._send(
                token, chat_id,
                "❌ Aapke paas credits nahi hain.\n\nPehle Add Funds se credits lo.",
                _user_keyboard(site),
            )
            return
        self._state[chat_id] = {"step": "region"}
        await self._send(
            token, chat_id,
            f"🚀 Launch Bot\n\n💰 Balance: {_fmt_credits(balance)} credits\n🤖 1 bot = 1 credit\n\nRegion chuno:",
            _region_keyboard(),
        )

    async def _start_fund(self, token: str, chat_id, uid):
        name = _ensure_user(uid)
        webapp = _app()
        site = load_config()["site_url"]
        st = webapp.load_fund()["settings"]
        if not webapp._auto_gateway(st):
            await self._send(token, chat_id, "❌ Admin ne payment set nahi kiya. Admin se baat karo.", _user_keyboard(site))
            return
        self._state[chat_id] = {"step": "amount"}
        await self._send(token, chat_id, _fund_plan_text(name), _user_keyboard(site))

    async def _launch_task(self, token: str, chat_id, name: str, region: str, clan: str, count: int):
        webapp = _app()
        try:
            accounts = await webapp.create_four_accounts(region, clan, count, "NXKHIL", owner_username=name)
        except Exception as exc:
            accounts = []
            webapp.bot_state.log(f"[BOT] Launch error for {name}: {exc}", "error")
        site = load_config()["site_url"]
        if not accounts:
            balance = webapp._fund_grant_credits(name, count)
            await self._send(
                token, chat_id,
                f"❌ Launch fail hua. {count} credits wapas kar diye.\nBalance: {_fmt_credits(balance)} credits",
                _user_keyboard(site),
            )
            return
        lines = [
            "✅ Squad ready!",
            "",
            f"🌍 {region} · 🎯 Clan {clan} · 🤖 {len(accounts)} bots",
            "",
        ]
        for a in accounts[:10]:
            lines.append(f"• UID {a.get('uid')} · Pass {a.get('password')}")
        await self._send(token, chat_id, "\n".join(lines), _user_keyboard(site))

    async def _on_message(self, token: str, msg: dict):
        chat_id = (msg.get("chat") or {}).get("id")
        uid = (msg.get("from") or {}).get("id")
        if chat_id is None:
            return
        text = str(msg.get("text") or "").strip()
        site = load_config()["site_url"]
        if not text:
            await self._send(token, chat_id, "Sirf text commands chalti hain.", _user_keyboard(site))
            return
        state = self._state.get(chat_id) or {}
        if not text.startswith("/") and state.get("step") in ("clan", "amount", "choose_gw"):
            await self._handle_input(token, chat_id, uid, text, state)
            return
        if text.startswith("/"):
            self._state.pop(chat_id, None)
        parts = text.split()
        if parts[0].startswith("/"):
            cmd = parts[0].split("@")[0].lower()
            args = parts[1:]
        else:
            cmd, args = "", parts
        admin = is_admin(uid)

        if cmd in ("/start", "/help", ""):
            name = _ensure_user(uid, msg.get("from") or {})
            await self._send(token, chat_id, _welcome(admin, site, name),
                             _admin_keyboard(site) if admin else _user_keyboard(site))
            return
        if cmd == "/id":
            await self._send(token, chat_id, f"Aapki Telegram ID: {uid}\nChat ID: {chat_id}")
            return
        if cmd == "/link":
            if len(args) < 2:
                await self._send(token, chat_id, "Use: /link <website username> <password>")
                return
            name = args[0].strip().lower()
            password = " ".join(args[1:]).strip()
            webapp = _app()
            users = webapp.load_users()
            if name not in users or users[name].get("password") != webapp._hash_password(password):
                await self._send(token, chat_id, "❌ Username ya password galat hai.", _user_keyboard(site))
                return
            for other, rec in users.items():
                if other != name and str(rec.get("tg_id") or "") == str(uid):
                    rec.pop("tg_id", None)
            users[name]["tg_id"] = str(uid)
            webapp.save_users(users)
            await self._send(token, chat_id, "✅ Account link ho gaya.\n\n" + _user_line(name), _user_keyboard(site))
            return
        if cmd in ("/balance", "/bal"):
            name = _ensure_user(uid)
            await self._send(token, chat_id, _user_line(name), _user_keyboard(site))
            return
        if cmd in ("/launch", "/startbot"):
            await self._start_launch(token, chat_id, uid)
            return
        if cmd in ("/addfunds", "/fund", "/addfund"):
            await self._start_fund(token, chat_id, uid)
            return
        if cmd in ("/squads", "/mybots"):
            name = _ensure_user(uid)
            await self._send(token, chat_id, _squads_text(name), _user_keyboard(site))
            return
        if not admin:
            await self._send(token, chat_id, "❌ Ye command sirf admin ke liye hai.\n\n🚀 Launch Bot ya 💰 Add Funds use karo.",
                             _user_keyboard(site))
            return

        webapp = _app()
        if cmd == "/stats":
            await self._send(token, chat_id, _stats_text(), _admin_keyboard(site))
            return
        if cmd == "/users":
            await self._send(token, chat_id, _users_text(), _admin_keyboard(site))
            return
        if cmd == "/user":
            if not args:
                await self._send(token, chat_id, "Use: /user <username>")
                return
            await self._send(token, chat_id, _user_text(args[0]))
            return
        if cmd in ("/add", "/set"):
            if len(args) < 2:
                await self._send(token, chat_id, f"Use: {cmd} <username> <credits>")
                return
            name = args[0].strip().lower()
            try:
                amount = round(float(args[1]), 2)
            except (TypeError, ValueError):
                await self._send(token, chat_id, "❌ Credits ki sahi number daalo.")
                return
            users = webapp.load_users()
            if name not in users:
                await self._send(token, chat_id, f"❌ User '{name}' nahi mila.")
                return
            if cmd == "/add":
                balance = webapp._fund_grant_credits(name, amount)
            else:
                users[name]["credits"] = max(0.0, amount)
                webapp.save_users(users)
                balance = users[name]["credits"]
            webapp.bot_state.log(f"[BOT] {cmd} {name}: {amount} credits (balance {balance})", "info")
            await self._send(token, chat_id, f"✅ {name} ka balance: {_fmt_credits(balance)} credits")
            return
        if cmd == "/price":
            if len(args) < 2:
                await self._send(token, chat_id, "Use: /price <username> <rupees per credit>\n0 = default price")
                return
            name = args[0].strip().lower()
            try:
                rate = round(float(args[1]), 2)
            except (TypeError, ValueError):
                await self._send(token, chat_id, "❌ Price ki sahi number daalo.")
                return
            if rate < 0:
                await self._send(token, chat_id, "❌ Price negative nahi ho sakta.")
                return
            users = webapp.load_users()
            if name not in users:
                await self._send(token, chat_id, f"❌ User '{name}' nahi mila.")
                return
            if rate > 0:
                users[name]["credit_rate"] = rate
            else:
                users[name].pop("credit_rate", None)
            webapp.save_users(users)
            fst = webapp.load_fund()["settings"]
            eff = webapp._user_rate(users[name], fst)
            webapp.bot_state.log(f"[BOT] Price {name}: 1 credit = Rs {eff}", "info")
            await self._send(token, chat_id, f"✅ {name}: 1 credit = Rs {_fmt_credits(eff)}")
            return
        if cmd == "/funds":
            await self._send(token, chat_id, _funds_text(), _admin_keyboard(site))
            return
        if cmd in ("/approve", "/reject"):
            if not args:
                await self._send(token, chat_id, f"Use: {cmd} <request id>")
                return
            action = "approve" if cmd == "/approve" else "reject"
            result = webapp._handle_fund_request(args[0].strip(), action, f"tg:{uid}")
            if result.get("ok"):
                if action == "approve":
                    await self._send(token, chat_id,
                                     f"✅ {result.get('username')} ko {_fmt_credits(result.get('credits'))} credits diye.\n"
                                     f"Naya balance: {_fmt_credits(result.get('new_balance'))}")
                    await self._notify_user(
                        token, str(result.get("username") or ""),
                        f"✅ {_fmt_credits(result.get('credits'))} credits add ho gaye.\n"
                        f"Balance: {_fmt_credits(result.get('new_balance'))} credits",
                    )
                else:
                    await self._send(token, chat_id, f"✅ {result.get('username')} ka request reject ho gaya.")
            else:
                await self._send(token, chat_id, f"❌ {result.get('error') or 'Failed'}")
            return
        if cmd == "/notice":
            message = " ".join(args).strip()
            if not message:
                await self._send(token, chat_id, "Use: /notice <message>")
                return
            notices = webapp.load_notices()
            notices.append({"id": webapp.secrets.token_hex(6), "title": "Admin Notice",
                            "message": message[:500], "active": True, "created": time.time()})
            webapp.save_notices(notices)
            await self._send(token, chat_id, "✅ Website par notice lag gaya.")
            return
        await self._send(token, chat_id, "❓ Command samajh nahi aayi. /help dekho.", _admin_keyboard(site))

    async def _on_callback(self, token: str, cb: dict):
        uid = (cb.get("from") or {}).get("id")
        chat_id = (((cb.get("message") or {}).get("chat")) or {}).get("id")
        data = str(cb.get("data") or "")
        try:
            await self._api(token, "answerCallbackQuery", {"callback_query_id": cb.get("id")})
        except Exception:
            pass
        if chat_id is None:
            return
        site = load_config()["site_url"]
        webapp = _app()

        if data == "launch":
            await self._start_launch(token, chat_id, uid)
            return
        if data == "addfund":
            await self._start_fund(token, chat_id, uid)
            return
        if data == "bal":
            await self._send(token, chat_id, _user_line(_ensure_user(uid)), _user_keyboard(site))
            return
        if data.startswith("fpchk:"):
            order_id = data[6:].strip()
            name = _ensure_user(uid)
            result = await webapp.check_fund_order(order_id, name)
            if result.get("status") == "paid":
                await self._send(
                    token, chat_id,
                    f"✅ Payment mil gaya!\n\n+{_fmt_credits(result.get('credits'))} credits\n"
                    f"💰 Naya balance: {_fmt_credits(result.get('balance'))} credits",
                    _user_keyboard(site),
                )
            elif result.get("status") == "pending":
                await self._send(token, chat_id, "⏳ Payment abhi confirm nahi hua. Thodi der baad check karo.",
                                 _user_keyboard(site))
            else:
                await self._send(token, chat_id, f"❌ {result.get('error') or result.get('status') or 'Check failed'}",
                                 _user_keyboard(site))
            return
        if data == "squads":
            await self._send(token, chat_id, _squads_text(_ensure_user(uid)), _user_keyboard(site))
            return
        if data == "lq":
            self._state.pop(chat_id, None)
            await self._send(token, chat_id, "❌ Cancel ho gaya.", _user_keyboard(site))
            return
        if data.startswith("fgw:"):
            parts = data.split(":")
            if len(parts) != 3:
                await self._send(token, chat_id, "❌ Gateway galat hai.", _user_keyboard(site))
                return
            state = self._state.pop(chat_id, None) or {}
            if state.get("step") != "choose_gw":
                await self._send(token, chat_id, "Ye payment purana ho gaya. /addfunds dobara bhejo.",
                                 _user_keyboard(site))
                return
            gw = parts[1].strip().lower()
            try:
                amount = int(parts[2])
            except ValueError:
                amount = int(state.get("amount") or 0)
            if gw not in ("fampay", "famgateway") or amount <= 0:
                await self._send(token, chat_id, "❌ Gateway galat hai.", _user_keyboard(site))
                return
            name = _ensure_user(uid)
            await self._make_order(token, chat_id, name, amount, gw)
            return
        if data.startswith("lreg:"):
            code = data[5:].strip().upper()
            if code not in [c for c, _ in REGIONS]:
                await self._send(token, chat_id, "❌ Region galat hai.", _region_keyboard())
                return
            self._state[chat_id] = {"step": "clan", "region": code}
            await self._send(token, chat_id, f"🌍 Region: {code}\n\nAb Clan ID bhejo (sirf numbers).")
            return
        if data.startswith("lcnt:"):
            state = self._state.get(chat_id) or {}
            if state.get("step") != "count":
                await self._send(token, chat_id, "Ye launch purana ho gaya. /launch dobara bhejo.", _user_keyboard(site))
                return
            try:
                count = int(data[5:])
            except ValueError:
                count = 4
            if count not in BOT_COUNTS:
                count = 4
            name = _ensure_user(uid)
            user = webapp.load_users().get(name) or {}
            balance = float(user.get("credits", 0) or 0)
            self._state[chat_id] = {"step": "confirm", "region": state.get("region"), "clan": state.get("clan"), "count": count}
            await self._send(token, chat_id, _launch_summary(state.get("region") or "BD", state.get("clan") or "", count, balance),
                             _launch_confirm_keyboard())
            return
        if data == "lgo":
            state = self._state.pop(chat_id, None) or {}
            if state.get("step") != "confirm":
                await self._send(token, chat_id, "Ye launch purana ho gaya. /launch dobara bhejo.", _user_keyboard(site))
                return
            name = _ensure_user(uid)
            region = str(state.get("region") or "BD")
            clan = str(state.get("clan") or "")
            count = int(state.get("count") or 1)
            users = webapp.load_users()
            user = users.get(name) or {}
            balance = float(user.get("credits", 0) or 0)
            if balance < count:
                await self._send(token, chat_id,
                                 f"❌ Credits kam hain.\nNeed {count}, have {_fmt_credits(balance)}.", _user_keyboard(site))
                return
            if webapp.bot_state.creating:
                await self._send(token, chat_id, "⏳ Pehla launch chal raha hai. Thodi der baad try karo.", _user_keyboard(site))
                return
            user["credits"] = round(balance - count, 2)
            user.setdefault("guilds", []).append({
                "guild_id": clan, "clan_id": clan, "count": count, "region": region, "at": time.time()
            })
            users[name] = user
            webapp.save_users(users)
            webapp.bot_state.log(f"[BOT] {name} launched {count} bots for clan {clan} ({region})", "info")
            await self._send(
                token, chat_id,
                f"⏳ Launch shuru...\n\n🌍 {region} · 🎯 Clan {clan} · 🤖 {count} bots\n"
                f"💰 Balance: {_fmt_credits(user['credits'])} credits\n\nSquad ban jaane par bot account bhej dunga.",
                _user_keyboard(site),
            )
            task = asyncio.create_task(self._launch_task(token, chat_id, name, region, clan, count))
            self._launch_tasks.add(task)
            task.add_done_callback(self._launch_tasks.discard)
            return

        if not is_admin(uid):
            await self._send(token, chat_id, "❌ Sirf admin.", _user_keyboard(site))
            return
        if data == "stats":
            await self._send(token, chat_id, _stats_text(), _admin_keyboard(site))
        elif data == "users":
            await self._send(token, chat_id, _users_text(), _admin_keyboard(site))
        elif data == "funds":
            await self._send(token, chat_id, _funds_text(), _admin_keyboard(site))
        elif data.startswith("ap:") or data.startswith("rj:"):
            action = "approve" if data.startswith("ap:") else "reject"
            rid = data[3:].strip()
            result = webapp._handle_fund_request(rid, action, f"tg:{uid}")
            if result.get("ok") and action == "approve":
                await self._send(token, chat_id,
                                 f"✅ {result.get('username')} ko {_fmt_credits(result.get('credits'))} credits diye.\n"
                                 f"Naya balance: {_fmt_credits(result.get('new_balance'))}")
                await self._notify_user(
                    token, str(result.get("username") or ""),
                    f"✅ {_fmt_credits(result.get('credits'))} credits add ho gaye.\n"
                    f"Balance: {_fmt_credits(result.get('new_balance'))} credits",
                )
            elif result.get("ok"):
                await self._send(token, chat_id, f"✅ {result.get('username')} ka request reject ho gaya.")
            else:
                await self._send(token, chat_id, f"❌ {result.get('error') or 'Failed'}")


CONTROLLER = TelegramBot()
