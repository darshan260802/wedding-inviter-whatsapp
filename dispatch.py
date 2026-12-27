import base64
import faulthandler
import re
import secrets
import threading
import time
from contextlib import closing
from datetime import date
from functools import partial
from pathlib import Path

from fastapi import HTTPException

import storage as db
from document import Box, build
from guests import phone_number

queues = {}
lock = threading.Lock()


def read_pdf(uid, doc):
    if doc == "sample":
        return (Path(__file__).parent / "sample.pdf").read_bytes()
    if not re.fullmatch("[0-9a-f]{32}", doc):
        raise HTTPException(422, "Invalid document")
    value = db.get_file(f"pdf/{uid}/{doc}")
    if not value:
        raise HTTPException(404, "Upload the invitation again.")
    return value


def personalize(message, row):
    def replace(m):
        space, key = m.groups()
        # {{btoa(column)}} is the column as Base64 without the trailing "=".
        encoded = None if key in row else re.fullmatch(r"btoa\((.+)\)", key, re.DOTALL)
        if encoded:
            key = encoded[1]
        if key not in row:
            raise ValueError(f"Unknown message field {key}.")
        # A blank detail is left out together with the space before it.
        if not row[key].strip():
            return ""
        if encoded:
            return space + base64.b64encode(row[key].encode()).decode().rstrip("=")
        return space + row[key]

    if re.search(r"[{}]", re.sub(r"\{\{([^{}]+)\}\}", "", message)):
        raise ValueError("Use {{column}} for each field.")
    caption = re.sub(r"( ?)\{\{([^{}]+)\}\}", replace, message)
    if len(caption) > 1000:
        raise ValueError("Shorten the caption to 1,000 characters.")
    return caption


def file_name(template, row):
    """Fill a PDF name such as Invitation_{{Name}} and drop unsafe characters."""
    name = re.sub(r"\.pdf\s*$", "", template, flags=re.IGNORECASE)
    name = personalize(name, row)
    name = re.sub(
        r'[\x00-\x1f\x7f/\\:*?"<>|\u200e\u200f\u202a-\u202e\u2066-\u2069]', " ", name
    )
    name = " ".join(name.split())[:80].strip(" .")
    return (name or "Invitation") + ".pdf"


def prepare(uid, b):
    data = read_pdf(uid, b["doc"])
    jobs = []
    boxes = [Box(**v) for v in b["boxes"]]
    for row in b["rows"]:
        number = phone_number(row.get(b["phone"], ""), "IN")
        if not number:
            raise ValueError("Invalid number.")
        caption = personalize(b["message"], row)
        make = partial(build, data, boxes, row)
        make()
        name = file_name(b.get("filename", ""), row)
        jobs.append((number, caption, make, name))
    return jobs


def get_queue(sender):
    # Only the worker sends, so the website can leave Playwright out.
    from delivery import Queue

    sid = sender["id"]
    with lock:
        if sid not in queues:
            path = db.home / sid
            path.mkdir(exist_ok=True, mode=0o700)
            q = Queue(path)
            q.expected = sender["phone"]
            if db.cloud:
                with closing_db(q) as conn:
                    saved = db.get("ledger/" + sid)
                    if saved:
                        conn.execute("delete from attempts")
                        conn.executemany(
                            "insert into attempts values(?,?,?,?,?)", saved
                        )
                        conn.execute(
                            "update attempts set status='uncertain' where status='sending'"
                        )
                        conn.commit()
                q.persist = partial(snapshot, q, sid)
            queues[sid] = q
        return queues[sid]


def closing_db(q):
    import sqlite3

    return closing(sqlite3.connect(q.file))


def snapshot(q, sid):
    with closing_db(q) as conn:
        db.put(
            "ledger/" + sid,
            conn.execute("select * from attempts order by rowid").fetchall(),
        )


def operate(sender, op, data):
    q = get_queue(sender)
    if op in ("link", "start"):
        if op == "link" and q.client and not q.linked and not q.running:
            q.close_window()
        if (
            not q.client
            and db.cloud
            and sum(x.running or x.client is not None for x in queues.values()) >= 3
        ):
            raise ValueError(
                "All three browser slots are busy. Close idle windows or try again later."
            )
        if op == "start" and not q.linked:
            raise ValueError("Link this WhatsApp number first.")
        jobs = prepare(sender["owner"], data) if op == "start" else []
        q.start(jobs, data.get("immediate", False))
    elif op == "stop":
        q.stop()
    elif op == "close-window":
        q.close_window()
    elif op == "resolve":
        q.resolve(data["phone"], data["sent"])
    elif op == "expedite":
        q.expedite(data["phone"], data["wait_id"])
    return q.state()


def cached(sid):
    state = db.get(
        "status/" + sid,
        {
            "running": False,
            "window_open": False,
            "linked": False,
            "note": "Link WhatsApp to begin",
            "today": 0,
            "history": {},
            "waiting": {},
            "next": 0,
        },
    )

    active = db.get("worker/alive")
    if not active or state.get("instance") != active:
        state.update(
            running=False,
            linked=False,
            qr=None,
            window_open=False,
            next=0,
            waiting={},
            note="Worker offline" if not active else "Link WhatsApp to begin",
        )
        if state.get("instance"):
            attempts = db.get("ledger/" + sid, [])
            state["history"] = {
                p: ("uncertain" if status == "sending" else status)
                for p, _, _, status, _ in attempts
            }
            state["today"] = sum(
                day == date.today().isoformat() for _, day, *_ in attempts
            )
    return state


def dispatch(sender, op, data=None):
    sid = sender["id"]
    if not db.cloud:
        try:
            return operate(sender, op, data or {})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    status = cached(sid)
    if op == "status":
        if not status["running"] and db.get("busy/" + sid):
            status.update(running=True, note="Preparing request…")
        return status
    if not db.get("worker/alive"):
        raise HTTPException(503, "Sender worker offline. Please try again later.")
    if op == "start" and not status["linked"]:
        raise HTTPException(409, "Please link this sender again.")
    if op in ("start", "link") and status["running"]:
        raise HTTPException(409, "Already running.")
    if not db.put("busy/" + sid, 1, 45, True):
        raise HTTPException(409, "Previous request still processing.")
    db.put(
        "cmd/" + secrets.token_hex(16), {"sid": sid, "op": op, "data": data or {}}, 40
    )
    return {**status, "running": True, "note": "Waiting for worker…"}


def memory():
    """Container memory in MB as used/limit, for logs."""
    for used, limit in (
        ("memory.current", "memory.max"),
        ("memory/memory.usage_in_bytes", "memory/memory.limit_in_bytes"),
    ):
        try:
            root = Path("/sys/fs/cgroup")
            now, top = (root / used).read_text(), (root / limit).read_text().strip()
            top = f"{int(top) >> 20}" if top.isdigit() else top
            return f"{int(now) >> 20}/{top} MB"
        except (OSError, ValueError):
            continue
    try:
        info = dict(
            line.split(":", 1)
            for line in Path("/proc/meminfo").read_text().splitlines()
        )
        total, free = (
            int(info[k].split()[0]) >> 10 for k in ("MemTotal", "MemAvailable")
        )
        return f"{total - free}/{total} MB"
    except (OSError, KeyError, ValueError):
        return "unknown"


def worker():
    instance = secrets.token_hex(10)
    last = {}
    heartbeat = reported = 0
    while True:
        try:
            # If one pass takes over a minute, log where every thread is stuck.
            faulthandler.dump_traceback_later(60, repeat=True)
            if queues and time.time() - reported > 60:
                print("Memory", memory(), flush=True)
                reported = time.time()
            if time.time() - heartbeat > 10:
                db.put("worker/alive", instance, 45)
                heartbeat = time.time()
            cmd = db.get("cmd")
            if cmd:
                sid = cmd["sid"]
                print("Request", cmd["op"], "memory", memory(), flush=True)
                try:
                    operate(db.get("sender/" + sid), cmd["op"], cmd["data"])
                except Exception as exc:  # noqa: BLE001 - isolate failed commands from other senders
                    q = queues.get(sid)
                    if q:
                        q.note = (
                            str(exc)
                            if isinstance(exc, ValueError)
                            else "Request failed. Check the file and retry."
                        )
                finally:
                    last.pop(sid, None)
                    db.delete("busy/" + sid)
            for sid, q in list(queues.items()):
                if q.client and not q.running and time.time() - q.last_use > 900:
                    q.close_window()
                state = {**q.state(), "instance": instance}
                if state != last.get(sid):
                    db.put("status/" + sid, state, 200 if state.get("qr") else None)
                    last[sid] = state
            time.sleep(1)
        except Exception as exc:  # noqa: BLE001 - isolate failed commands from other senders
            print("Worker error", type(exc).__name__, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    worker()
