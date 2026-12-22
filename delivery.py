"""Single local dispatch worker. Never replay a send after the click boundary."""

import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from playwright.sync_api import sync_playwright


def same_number(text, phone):
    return bool(re.fullmatch(r"[+\d\s().-]+", text)) and re.sub(
        r"\D", "", text
    ) == phone.lstrip("+")


class WhatsApp:
    url = "https://web.whatsapp.com/"

    def __init__(self, profile):
        self.profile = profile

    def __enter__(self):
        os.environ.setdefault(
            "PLAYWRIGHT_BROWSERS_PATH",
            str(Path(__file__).resolve().parent / ".inviter" / "browsers"),
        )
        self.driver = sync_playwright().start()
        try:
            self.browser = self.driver.chromium.launch_persistent_context(
                str(self.profile),
                headless=False,
                channel="chromium",
                locale="en-US",
                accept_downloads=False,
            )
            self.page = self.browser.pages[0]
            self.page.set_default_timeout(25000)
            self.page.goto(self.url, wait_until="domcontentloaded")
            self.page.locator("#pane-side").wait_for(timeout=180000)
            return self
        except Exception:
            self.driver.stop()
            raise

    def __exit__(self, *args):
        try:
            self.browser.close()
        finally:
            self.driver.stop()

    def verify(self, phone):
        page = self.page
        header = page.locator("#main header")
        header.wait_for()
        if same_number(header.locator("span[title]").first.inner_text(), phone):
            return
        header.locator("span[title]").first.click()
        panel = page.locator(
            '[data-testid="drawer-right"],[data-animate-drawer="true"]'
        ).last
        panel.wait_for(timeout=8000)
        if not any(
            same_number(line, phone) for line in panel.inner_text().splitlines()
        ):
            raise ValueError("The phone number could not be verified in contact info.")
        page.keyboard.press("Escape")
        panel.wait_for(state="hidden", timeout=4000)

    def deliver(self, phone, payload, caption, filename, before_click):
        p = self.page
        p.goto(self.url + "send?phone=" + phone[1:], wait_until="domcontentloaded")
        p.locator("#main footer").wait_for(timeout=60000)
        self.verify(phone)
        header = p.locator("#main header span[title]").first
        title = header.get_attribute("title")
        p.locator(
            '#main footer [data-icon="plus-rounded"], #main footer [data-icon="plus"], #main footer [data-icon="clip"]'
        ).first.click()
        document = p.locator('input[type=file][accept="*"]')
        if document.count() == 1:
            upload = document.set_input_files
        else:
            with p.expect_file_chooser() as chooser:
                p.get_by_text("Document", exact=True).last.click()
            upload = chooser.value.set_files
        upload({"name": filename, "mimeType": "application/pdf", "buffer": payload})
        p.get_by_text(filename, exact=False).last.wait_for()
        if caption:
            editor = (
                p.locator("[contenteditable=true][role=textbox]:visible")
                .filter(visible=True)
                .last
            )
            editor.evaluate(
                """el => {if(el.closest('footer,#side')) throw Error('Not a caption')}"""
            )
            editor.fill(caption)
            if editor.inner_text().strip() != caption.strip():
                raise ValueError("Could not verify the document caption.")
        send = p.locator(
            '[data-icon="send"]:visible,[data-icon="wds-ic-send-filled"]:visible'
        )
        send.wait_for()
        send.evaluate(
            "el => {if(el.closest('footer')) throw Error('Wrong Send button')}"
        )
        if not title or header.get_attribute("title") != title:
            raise ValueError("The selected chat changed.")
        before_click()
        send.click(timeout=3000)
        bubble = p.locator("#main .message-out").filter(has_text=filename).last
        bubble.locator(
            '[data-icon="msg-check"],[data-icon="msg-dblcheck"]'
        ).first.wait_for(state="attached", timeout=90000)


class Queue:
    def __init__(self, home: Path):
        self.home = home
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.running = False
        self.note = "Ready"
        self.next_at = 0
        self.file = home / "history.db"
        with closing(sqlite3.connect(self.file)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts(phone TEXT,day TEXT,at REAL,status TEXT,filename TEXT)"
            )
            db.execute("UPDATE attempts SET status='uncertain' WHERE status='sending'")
            db.commit()

    def state(self):
        with self.lock, closing(sqlite3.connect(self.file)) as db:
            history = db.execute(
                "SELECT phone,day,status FROM attempts ORDER BY rowid"
            ).fetchall()
            return {
                "running": self.running,
                "note": self.note,
                "next": self.next_at,
                "history": {p: s for p, d, s in history},
                "today": sum(d == date.today().isoformat() for p, d, s in history),
            }

    def resolve(self, phone, sent):
        with self.lock, closing(sqlite3.connect(self.file)) as db:
            if self.running:
                raise ValueError("Stop the queue first.")
            if sent:
                db.execute(
                    "UPDATE attempts SET status='sent' WHERE phone=? AND status='uncertain'",
                    (phone,),
                )
            else:
                db.execute(
                    "UPDATE attempts SET status='cleared' WHERE phone=? AND status='uncertain'",
                    (phone,),
                )
            db.commit()

    def start(self, jobs):
        with self.lock:
            state = self.state()
            if self.running:
                raise ValueError("Queue already running.")
            if len(jobs) > 15 - state["today"]:
                raise ValueError("This batch exceeds today's limit.")
            if len({j[0] for j in jobs}) != len(jobs) or any(
                state["history"].get(j[0]) not in (None, "cleared") for j in jobs
            ):
                raise ValueError(
                    "Already attempted or duplicate number. Refresh the queue."
                )
            self.cancel.clear()
            self.running = True
            self.note = "Scan the QR code if prompted. Leave the browser untouched."
            threading.Thread(target=self.run, args=(jobs,), daemon=True).start()

    def run(self, jobs):
        clicked = False
        try:
            with (
                WhatsApp(self.home / "whatsapp") as client,
                closing(sqlite3.connect(self.file)) as db,
            ):
                for phone, caption, render in jobs:
                    previous = (
                        db.execute("SELECT max(at) FROM attempts").fetchone()[0] or 0
                    )
                    self.next_at = previous + 300 + secrets.randbelow(181)
                    self.note = f"Waiting to prepare {phone}"
                    if self.cancel.wait(max(0, self.next_at - time.time())):
                        break
                    self.next_at = 0
                    self.note = f"Verifying {phone} and preparing the attachment"
                    filename = f"Invitation-{secrets.token_hex(4)}.pdf"

                    def reserve(phone=phone, filename=filename):
                        nonlocal clicked
                        with self.lock:
                            if self.cancel.is_set() or self.state()["today"] >= 15:
                                raise ValueError("Stopped before sending.")
                            db.execute(
                                "INSERT INTO attempts VALUES(?,?,?,?,?)",
                                (
                                    phone,
                                    date.today().isoformat(),
                                    time.time(),
                                    "sending",
                                    filename,
                                ),
                            )
                            db.commit()
                            clicked = True

                    client.deliver(phone, render(), caption, filename, reserve)
                    db.execute(
                        "UPDATE attempts SET status='sent' WHERE phone=? AND status='sending'",
                        (phone,),
                    )
                    db.commit()
                    clicked = False
                self.note = (
                    "Stopped"
                    if self.cancel.is_set()
                    else ("Batch complete" if jobs else "WhatsApp linked")
                )
        except Exception as exc:  # noqa: BLE001 - persist uncertain delivery on any worker failure
            if clicked:
                with closing(sqlite3.connect(self.file)) as db:
                    db.execute(
                        "UPDATE attempts SET status='uncertain' WHERE status='sending'"
                    )
                    db.commit()
                self.note = "Send uncertain. Check the WhatsApp chat before resolving."
            else:
                self.note = (
                    "Stopped"
                    if self.cancel.is_set()
                    else (
                        str(exc)
                        if isinstance(exc, ValueError)
                        else "Stopped before sending. Check QR login, browser installation and WhatsApp Web controls."
                    )
                )
        finally:
            with self.lock:
                self.running = False
                self.next_at = 0
