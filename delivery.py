"""Single local dispatch worker. Never replay a send after the click boundary."""

import base64
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, suppress
from datetime import date
from pathlib import Path

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import sync_playwright


def same_number(text, phone):
    text = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text).strip()
    return bool(re.fullmatch(r"[+\d\s().-]+", text)) and re.sub(
        r"\D", "", text
    ) == phone.lstrip("+")


# Describes the controls on screen after a failure. Reads WhatsApp's own labels
# only, never messages, chat names or the composer. Digits are masked.
SNAPSHOT = """() => {
  const clean = x => /\\.pdf/i.test(x) ? 'a PDF' : (x || '').replace(/\\d/g, '#').trim().slice(0, 60);
  const seen = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const all = (q, root = document) => [...root.querySelectorAll(q)].filter(seen).slice(0, 12);
  const brief = e => e && ({tag: e.tagName, role: e.getAttribute('role'),
    testid: clean(e.dataset.testid), icon: clean(e.dataset.icon)});
  const label = e => clean(e.getAttribute('aria-label') || e.dataset.icon || e.innerText);
  return {
    attach: all('#main footer [aria-label="Attach"], #main footer [data-icon^="plus"], #main footer [data-icon="clip"]').map(e => {
      const r = e.getBoundingClientRect();
      const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return {...brief(e), expanded: e.getAttribute('aria-expanded'), covered: !(top && (e.contains(top) || top.contains(e))),
        top: brief(top), topIn: brief(top && top.closest('[role=dialog],[data-testid],[role=menu]'))};
    }),
    footer: all('#main footer button, #main footer [role=button], #main footer [data-icon]').map(label),
    dialogs: all('[role=dialog]').map(e => ({...brief(e),
      title: clean(all('h1,h2', e).map(h => h.innerText).join(' | ')),
      buttons: all('button,[role=button]', e).map(label)})),
    menu: all('[role=menu] [role=menuitem], [role=menu] li, [role=application] li, [data-testid^=mi-attach]').map(label),
    floating: [...document.querySelectorAll('button,[role=button],[role=menuitem],li,span')].filter(
      e => seen(e) && !e.closest('#main,#side,#pane-side,header,[data-testid^=drawer],[contenteditable]')).slice(0, 25).map(label),
    documentText: [...document.querySelectorAll('span,div,button,li')].filter(
      e => !e.children.length && e.textContent.trim() === 'Document').map(seen),
    fileInputs: [...document.querySelectorAll('input[type=file]')].map(e => clean(e.accept)),
  };
}"""


# Describes a contact panel without its text: section ids, and how many digits
# each number-like line has.
PANEL = r"""panel => ({
  sections: [...new Set([...panel.querySelectorAll('[data-testid]')].map(e => e.dataset.testid.replace(/\d/g, '#')))].slice(0, 40),
  numbers: [...panel.querySelectorAll('*')].filter(e => !e.children.length && /^[+\d\s().-]{7,}$/.test(e.textContent.trim()))
    .map(e => ({digits: e.textContent.replace(/\D/g, '').length, section: e.closest('[data-testid]')?.dataset.testid.replace(/\d/g, '#')})),
  lines: panel.innerText.split('\n').filter(x => x.trim()).length,
})"""


class WhatsApp:
    url = "https://web.whatsapp.com/"
    menu_wait = 4000
    verify_wait = 10
    qr_wait = 4000
    you_wait = 15000

    def __init__(self, profile):
        self.profile = profile
        self.checked = None
        self.progress = lambda stage: None

    def install_handlers(self):
        # Only dismiss known informational popups. Never accept arbitrary dialogs.
        for text, buttons in (
            (
                r"What[’']s new on WhatsApp Web|Welcome to WhatsApp Web|WhatsApp Web has a (new|fresh) look",
                r"Close|Continue|Got it|OK",
            ),
            (
                r"(Turn on|Enable|Allow)( desktop)? notifications|Get notified of new messages",
                r"Close|Not now|Dismiss|No thanks|Maybe later",
            ),
        ):
            button = self.page.get_by_role(
                "button", name=re.compile(rf"^\s*({buttons})\s*$", re.IGNORECASE)
            )
            popup = (
                self.page.locator('[role="dialog"]')
                .filter(has_text=re.compile(text, re.IGNORECASE))
                .filter(has=button)
            )
            self.page.add_locator_handler(
                popup.first,
                lambda found, button=button: found.locator(button).first.click(),
            )

    def alive(self):
        try:
            return not self.page.is_closed() and self.page.evaluate("true")
        except BrowserError:
            return False

    def snapshot(self):
        try:
            return json.dumps(self.page.evaluate(SNAPSHOT))
        except BrowserError:
            return "unavailable"

    def __enter__(self):
        os.environ.setdefault(
            "PLAYWRIGHT_BROWSERS_PATH",
            str(Path(__file__).resolve().parent / ".inviter" / "browsers"),
        )
        if os.getenv("SUPABASE_URL"):
            # A stopped container leaves Chromium's lock behind. The hosted worker
            # is the only user of this profile, so the lock is always stale here.
            for lock in Path(self.profile).glob("Singleton*"):
                lock.unlink(missing_ok=True)
        self.driver = sync_playwright().start()
        try:
            self.browser = self.driver.chromium.launch_persistent_context(
                str(self.profile),
                headless=os.getenv("INVITER_HEADLESS", "0") == "1",
                channel="chromium",
                locale="en-US",
                accept_downloads=False,
            )
            self.page = self.browser.pages[0]
            self.page.set_default_timeout(12000)
            self.install_handlers()
            self.page.goto(self.url, wait_until="domcontentloaded", timeout=60000)

            return self
        except Exception:
            self.driver.stop()
            raise

    def __exit__(self, *args):
        try:
            self.browser.close()
        finally:
            self.driver.stop()

    def link(self, expected, report, cancel):
        page = self.page
        self.checked = None
        started = time.monotonic()
        last_seen = None
        try:
            while not page.locator("#pane-side").is_visible():
                if cancel.is_set():
                    raise ValueError("Linking stopped.")
                qr = page.locator(
                    '[data-testid="link-device-qr-code"] canvas,canvas[aria-label*="QR" i]'
                ).first
                if qr.is_visible():
                    if time.monotonic() - started > 180:
                        raise ValueError("Link expired. Request another QR code.")
                    last_seen = time.monotonic()
                    # A scan removes the code, sometimes while it is being captured.
                    with suppress(BrowserError):
                        image = qr.screenshot(timeout=self.qr_wait)
                        report(
                            "data:image/png;base64," + base64.b64encode(image).decode()
                        )
                else:
                    if time.monotonic() - (last_seen or started) > 180:
                        raise ValueError(
                            "WhatsApp took too long to load. Choose Link WhatsApp again."
                        )
                    if last_seen:
                        report(None)
                        self.progress("Waiting for WhatsApp to load your chats")
                page.wait_for_timeout(1500)
        finally:
            report(None)
        self.check_number(expected)

    def check_number(self, expected):
        # WhatsApp marks a chat "(You)" only when it belongs to the linked account.
        # Opening it by number avoids menus that announcements can cover.
        self.progress("Checking sender number")
        # Reloading WhatsApp is heavy. The account can only change after a logout,
        # which hides the chat list, so one check per login is enough.
        if self.checked == expected and self.page.locator("#pane-side").is_visible():
            return
        self.checked = None
        self.goto_chat(expected)
        try:
            self.page.locator('#main header [data-testid="you-label"]').wait_for(
                timeout=self.you_wait
            )
        except BrowserTimeout:
            print("No (You) label. On screen:", self.snapshot(), flush=True)
            raise ValueError(
                "The linked phone does not match this sender. Unlink the device on your phone, then link the correct number."
            ) from None
        self.checked = expected

    def identity(self):
        header = self.page.locator("#main header")
        name = header.locator(
            '[data-testid="conversation-info-header-chat-title"]'
        ).first
        if not name.count():
            name = header.locator("span[title]").first
        return name.inner_text().strip()

    def verify(self, phone):
        page = self.page
        page.locator("#main header").wait_for()
        title = self.identity()
        composer = page.locator("#main footer [contenteditable=true][aria-label]").first
        if composer.count():
            label = composer.get_attribute("aria-label") or ""
            if label.startswith("Type a message to ") and same_number(
                label.removeprefix("Type a message to "), phone
            ):
                return title
        if same_number(title, phone):
            return title
        opener = page.locator(
            '#main header [data-testid="conversation-info-header-button"]'
        )
        if not opener.count():
            opener = page.locator("#main header span[title]").first
        opener.click()
        panel = page.locator('[data-testid="drawer-right"]').last
        panel.wait_for(timeout=8000)
        # Saved contacts show a name first, and the number can load later or sit
        # lower in the panel. A whole line must equal the number to count.
        deadline = time.monotonic() + self.verify_wait
        while not (
            verified := any(
                same_number(line, phone) for line in panel.inner_text().splitlines()
            )
        ):
            if time.monotonic() > deadline:
                break
            page.wait_for_timeout(300)
        if not verified:
            with suppress(Exception):
                print("Contact info:", json.dumps(panel.evaluate(PANEL)), flush=True)
        page.keyboard.press("Escape")
        panel.wait_for(state="hidden", timeout=4000)
        if not verified:
            raise ValueError(
                "Nothing was sent. The phone number could not be verified in contact info."
            )
        return title

    def attach(self, file):
        """Open the attach menu and add the file. Nothing is sent here."""
        p = self.page
        button = p.locator(
            '#main footer [aria-label="Attach"], #main footer [data-icon="plus-rounded"], #main footer [data-icon="plus"], #main footer [data-icon="clip"]'
        ).first
        document = p.locator('input[type=file][accept="*"]')
        choice = (
            p.get_by_text("Document", exact=True)
            .and_(
                p.locator(
                    ':not(#side *, [data-testid="msg-container"] *, .message-in *, .message-out *)'
                )
            )
            .last
        )
        # While a chat loads, WhatsApp can ignore the click or close the menu again.
        attempts = 5
        for attempt in range(1, attempts + 1):
            self.progress("Opening the Document menu")
            try:
                if attempt % 2:
                    button.click(timeout=self.menu_wait)
                else:
                    button.press("Enter", timeout=self.menu_wait)
                self.progress("Choosing Document from the menu")
                document.or_(choice).first.wait_for(
                    state="attached", timeout=self.menu_wait
                )
                if document.count() == 1:
                    upload = document.set_input_files
                else:
                    with p.expect_file_chooser(timeout=self.menu_wait * 2) as chooser:
                        choice.click(timeout=self.menu_wait)
                    upload = chooser.value.set_files
                break
            except BrowserTimeout:
                if attempt == attempts:
                    raise
        self.progress("Attaching the invitation PDF")
        upload(file)

    def goto_chat(self, phone):
        """Open a chat by number, so the guest need not be a saved contact."""
        p = self.page
        p.goto(
            self.url + "send?phone=" + phone[1:],
            wait_until="domcontentloaded",
            timeout=60000,
        )
        missing = p.locator('[role="dialog"]').filter(
            has_text=re.compile(
                r"shared via url is invalid|(isn[’']t|is not|not) (on|registered on) WhatsApp",
                re.IGNORECASE,
            )
        )
        p.locator("#main footer").or_(missing).first.wait_for(timeout=60000)
        if missing.count():
            raise ValueError(
                f"Nothing was sent. {phone} isn’t on WhatsApp. Check the number or remove this guest."
            )

    def open_chat(self, phone):
        self.progress("Opening the WhatsApp chat")
        self.goto_chat(phone)
        self.progress("Verifying the recipient")
        return self.verify(phone)

    def deliver(self, phone, payload, caption, filename, before_click):
        p = self.page
        title = self.open_chat(phone)
        self.attach(
            {"name": filename, "mimeType": "application/pdf", "buffer": payload}
        )
        self.attached(filename).wait_for()
        if caption:
            self.progress("Adding the document caption")
            editor = p.locator(
                "[contenteditable=true]:visible:not(footer *,#side *,[role=searchbox])"
            )
            editor.wait_for()
            editor.fill(caption)
            if editor.inner_text().strip() != caption.strip():
                raise ValueError("Could not verify the document caption.")
        self.send_preview(title, filename, before_click)

    def send_preview(self, title, filename, before_click):
        p = self.page
        self.progress("Locating the single-document Send button")
        # WhatsApp Web labels the attachment action "Send 1 selected".
        # Match exactly one file and exclude the normal text composer.
        send = p.locator(
            '[aria-label="Send 1 selected"]:visible:not(footer *, #side *), '
            '[aria-label="Send"]:visible:not(footer *, #side *)'
        )
        send.wait_for(timeout=6000)
        self.progress("Checking that the document Send button is clickable")
        send.click(trial=True, timeout=5000)
        self.progress("Rechecking the recipient and PDF")
        if (
            not title
            or self.identity() != title
            or not self.attached(filename).is_visible()
        ):
            raise ValueError("The chat or attachment changed.")
        earlier = self.sent_ids(filename)
        before_click()
        self.progress("Pressing Send")
        send.click(timeout=3000)
        self.progress("Waiting for WhatsApp confirmation")
        self.wait_for_confirmation(filename, earlier)

    def attached(self, filename):
        # Earlier messages in the chat can hold a PDF with the same name.
        return (
            self.page.get_by_text(filename, exact=False)
            .and_(
                self.page.locator(
                    ':not([data-testid="msg-container"], [data-testid="msg-container"] *, .message-in *, .message-out *)'
                )
            )
            .last
        )

    def sent_bubble(self, filename):
        return self.page.locator(
            '#main [data-testid="msg-container"], #main .message-out, #main [data-id^="true_"]'
        ).filter(has_text=filename)

    def sent_ids(self, filename, confirmed=False):
        """Ids of messages with this PDF. Nested or unnamed ones share an entry."""
        return self.sent_bubble(filename).evaluate_all(
            """(found, confirmed) => {
              const ticks = '[data-icon="msg-check"],[data-icon="msg-dblcheck"]';
              const done = e => e.querySelector(ticks) ||
                [...e.querySelectorAll('[aria-label]')].some(x =>
                  ['Sent', 'Delivered', 'Read'].includes(x.getAttribute('aria-label').trim()));
              const outer = found.filter(e => !found.some(o => o !== e && o.contains(e)));
              return outer.filter(e => !confirmed || done(e)).map(e =>
                (e.closest('[data-id]') || e.querySelector('[data-id]'))?.dataset.id || '');
            }""",
            confirmed,
        )

    def wait_for_confirmation(self, filename, earlier=(), timeout=300000):
        # Allow for slow uploads of large PDFs from the hosted worker.
        # The PDF and receipt must belong to one message that is new since Send.
        deadline = time.monotonic() + timeout / 1000
        while True:
            now = self.sent_ids(filename, confirmed=True)
            if any(i and i not in earlier for i in now) or (
                "" in now and len(now) > len(earlier)
            ):
                return
            if time.monotonic() > deadline:
                raise BrowserTimeout("No confirmation from WhatsApp.")
            self.page.wait_for_timeout(300)

    def receipt(self, filename):
        """Icons on the sent message, such as a clock, for logs. Never its text."""
        try:
            return json.dumps(
                self.sent_bubble(filename).evaluate_all(
                    """found => found.map(e => [...e.querySelectorAll('[data-icon]')]
                      .map(i => i.dataset.icon))"""
                )
            )
        except BrowserError:
            return "unavailable"


class Queue:
    def __init__(self, home: Path):
        self.expected = None
        self.linked = False
        self.qr = None
        self.last_use = time.time()
        self.persist = lambda: None
        self.home = home
        # Playwright sync objects must stay on their original thread.
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whatsapp")
        self.resources = ExitStack()
        self.client = None
        self.stage = "Opening the WhatsApp browser"
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.wake = threading.Event()
        self.pending = {}
        self.priority = None
        self.wait_id = None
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
                "window_open": self.client is not None,
                "linked": self.linked,
                "qr": self.qr,
                "note": self.note,
                "next": self.next_at,
                "waiting": self.pending.copy(),
                "wait_id": self.wait_id,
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

        self.persist()

    def stop(self):
        with self.lock:
            self.cancel.set()
            self.wake.set()

    def expedite(self, phone, wait_id):
        with self.lock:
            if (
                not self.running
                or self.cancel.is_set()
                or not self.wait_id
                or wait_id != self.wait_id
                or phone not in self.pending
            ):
                raise ValueError("Queue changed. Check this guest’s status.")
            self.priority = phone
            self.pending = {}
            self.wait_id = None
            self.wake.set()

    def start(self, jobs, immediate=False):
        if immediate and len(jobs) != 1:
            raise ValueError("Send now requires exactly one guest.")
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
            self.worker.submit(self.run, jobs, immediate)

    def _progress(self, stage):
        self.stage = stage
        self.note = stage + "…"

    def _close(self):
        self.client = None
        self.linked = False
        self.qr = None
        with suppress(BrowserError):
            self.resources.close()

    def close_window(self):
        with self.lock:
            if self.running:
                raise ValueError("Stop the queue first.")
            self.worker.submit(self._close).result(timeout=15)
            self.note = "WhatsApp window closed"

    def _log(self, exc, filename=None):
        # Only for diagnosis, so a failure here must never affect the queue.
        with suppress(Exception):
            # First line only. Later lines can quote page content.
            reason = (str(exc).splitlines() or [""])[0]
            print(
                f"Stopped during {self.stage}: {type(exc).__name__} {reason}",
                flush=True,
            )
            if filename:
                print("Message:", self.client.receipt(filename), flush=True)
            print("On screen:", self.client.snapshot(), flush=True)

    def run(self, jobs, immediate=False):
        clicked = False
        try:
            self._progress("Opening WhatsApp Web and checking login")
            if self.client is not None and not self.client.alive():
                self._close()
            if self.client is None:
                self.client = self.resources.enter_context(
                    WhatsApp(self.home / "whatsapp")
                )
            client = self.client
            client.progress = self._progress
            if self.expected:
                self.linked = False
                if not jobs:
                    self._progress("Waiting for QR login and verifying the sender")
                    client.link(
                        self.expected, lambda qr: setattr(self, "qr", qr), self.cancel
                    )
                else:
                    self._progress("Checking sender number")
                    client.check_number(self.expected)
                self.linked = True
            with closing(sqlite3.connect(self.file)) as db:
                remaining = list(jobs)
                while remaining:
                    with self.lock:
                        if self.cancel.is_set():
                            break
                        previous = (
                            db.execute("SELECT max(at) FROM attempts").fetchone()[0]
                            or 0
                        )
                        due = (
                            0 if immediate else previous + 480 + secrets.randbelow(121)
                        )
                        delay = max(0, due - time.time())
                        self.priority = None
                        self.wake.clear()
                        if delay:
                            self.next_at = due
                            self.pending = {p: caption for p, caption, *_ in remaining}
                            self.wait_id = secrets.token_hex(16)
                            self.note = f"Waiting to prepare {remaining[0][0]}"
                    if delay:
                        self.wake.wait(delay)
                    with self.lock:
                        self.pending = {}
                        self.wait_id = None
                        self.next_at = 0
                        if self.cancel.is_set():
                            break
                        index = next(
                            (
                                i
                                for i, j in enumerate(remaining)
                                if j[0] == self.priority
                            ),
                            0,
                        )
                        phone, caption, render, filename = remaining.pop(index)
                    self._progress("Preparing the invitation PDF")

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
                            self.persist()
                            clicked = True

                    client.deliver(phone, render(), caption, filename, reserve)
                    db.execute(
                        "UPDATE attempts SET status='sent' WHERE phone=? AND status='sending'",
                        (phone,),
                    )
                    db.commit()
                    clicked = False
                    self.persist()
                self.note = (
                    "Stopped"
                    if self.cancel.is_set()
                    else (
                        "Invitation sent"
                        if immediate
                        else "Batch complete"
                        if jobs
                        else "WhatsApp linked"
                    )
                )
        except Exception as exc:  # noqa: BLE001 - persist uncertain delivery on any worker failure
            if clicked:
                with closing(sqlite3.connect(self.file)) as db:
                    db.execute(
                        "UPDATE attempts SET status='uncertain' WHERE status='sending'"
                    )
                    db.commit()
                self.persist()
                self.note = "Send uncertain. Check the WhatsApp chat before resolving."
                self._log(exc, filename)
            else:
                if not isinstance(exc, ValueError):
                    self._log(exc)
                if not self.linked and self.client and self.expected:
                    self._close()
                advice = (
                    "Link WhatsApp again if asked, then retry."
                    if os.getenv("SUPABASE_URL")
                    else "Check the WhatsApp window."
                )
                self.note = (
                    "Stopped"
                    if self.cancel.is_set()
                    else (
                        str(exc)
                        if isinstance(exc, ValueError)
                        else f"Stopped before sending during {self.stage.lower()} ({type(exc).__name__}). {advice}"
                    )
                )
        finally:
            with self.lock:
                self.last_use = time.time()
                self.running = False
                self.next_at = 0
