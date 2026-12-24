"""Private, encrypted Supabase records in production. SQLite on the Mac."""

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

cloud = bool(os.getenv("SUPABASE_URL"))
home = Path(
    os.getenv(
        "INVITER_HOME", "/tmp/inviter" if cloud else Path(__file__).parent / ".inviter"
    )
)
home.mkdir(parents=True, exist_ok=True, mode=0o700)
if os.getenv("VERCEL") and not cloud:
    raise RuntimeError("Missing database configuration")
if cloud:
    store_function = os.environ.get("INVITER_STORE_FUNCTION", "inviter_store")
    if not store_function.isidentifier():
        raise RuntimeError("Invalid storage function name")
    secret = os.environ["INVITER_SECRET"]
    cipher = AESGCM(hashlib.sha256(("records/" + secret).encode()).digest())
    client = httpx.Client(
        base_url=os.environ["SUPABASE_URL"],
        headers={"apikey": os.environ["SUPABASE_KEY"]},
        timeout=20,
    )
else:
    with closing(sqlite3.connect(home / "app.db")) as db:
        db.execute(
            "create table if not exists records(k text primary key,v text,expires real)"
        )


def rpc(op, key="", value=None, ttl=None):
    if cloud:
        # Repeating these is harmless. "create" and "take" must run only once.
        tries = 3 if op in ("put", "read", "delete") else 1
        for attempt in range(1, tries + 1):
            try:
                res = client.post(
                    f"/rest/v1/rpc/{store_function}",
                    json={
                        "token": secret,
                        "op": op,
                        "item": key,
                        "payload": value,
                        "ttl": ttl,
                    },
                )
            except httpx.TransportError as exc:
                print(f"Storage {op} failed: {type(exc).__name__}", flush=True)
                if attempt == tries:
                    raise
            else:
                if not res.is_error:
                    break
                try:
                    reason = res.json()
                    reason = f"{reason.get('code')} {reason.get('message')}"
                except (ValueError, AttributeError):
                    reason = "no details"
                print(f"Storage {op} failed: {res.status_code} {reason}", flush=True)
                if res.status_code < 500:
                    break
            if attempt < tries:
                time.sleep(attempt / 2)
        res.raise_for_status()
        return res.json() if res.content else None
    with closing(sqlite3.connect(home / "app.db", timeout=10)) as db:
        db.execute("begin immediate")
        db.execute("delete from records where expires<=?", (time.time(),))
        if op == "read":
            result = db.execute("select v from records where k=?", (key,)).fetchone()
            db.commit()
            return result[0] if result else None
        if op == "delete":
            db.execute("delete from records where k=?", (key,))
        else:
            action = "ignore" if op == "create" else "replace"
            cur = db.execute(
                f"insert or {action} into records values(?,?,?)",
                (key, value, time.time() + ttl if ttl else None),
            )
            if not cur.rowcount:
                return None
        db.commit()
        return "ok"


def put(key, val, ttl=None, unique=False):
    raw = json.dumps(val, ensure_ascii=False, separators=(",", ":"))
    if cloud:
        nonce = secrets.token_bytes(12)
        label = "cmd" if key.startswith("cmd/") else key
        raw = base64.b64encode(
            nonce + cipher.encrypt(nonce, raw.encode(), label.encode())
        ).decode()
    return rpc("create" if unique else "put", key, raw, ttl) == "ok"


def get(key, default=None):
    raw = rpc("take" if key == "cmd" else "read", key)
    if not raw:
        return default
    if cloud:
        data = base64.b64decode(raw)
        raw = cipher.decrypt(data[:12], data[12:], key.encode())
    return json.loads(raw)


def delete(key):
    rpc("delete", key)


# Large files are split because Supabase rejects a single record of about 14 MB.
CHUNK = 3_000_000


def put_file(key, data):
    starts = range(0, len(data), CHUNK)
    for n, start in enumerate(starts):
        put(f"{key}/{n}", base64.b64encode(data[start : start + CHUNK]).decode())
    # Written last, so an interrupted save never looks complete.
    put(key, {"parts": len(starts)})


def get_file(key):
    saved = get(key)
    if not saved:
        return None
    if isinstance(saved, str):  # Files saved whole, before splitting was added.
        return base64.b64decode(saved)
    blocks = [get(f"{key}/{n}") for n in range(saved["parts"])]
    if not all(blocks):
        return None
    return b"".join(base64.b64decode(b) for b in blocks)
