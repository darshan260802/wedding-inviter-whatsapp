# Inviter

A single-user Mac trial for personalized wedding invitations. React and TypeScript run in the browser. FastAPI renders the PDFs and a single Python worker drives a dedicated Chromium profile. No external AI service or WhatsApp Business account is required.

## Start

Open `Start.command` from Finder, keep Terminal open, and visit http://127.0.0.1:8765. Use that same address and browser to return to your draft. The launcher uses macOS caffeinate to prevent idle sleep. Leave the lid open. Stop with Control-C after the queue stops.

On a fresh checkout install uv and Node 24 with npm first, then run the following in the project directory. Repeat these commands when the dependencies or frontend change.

```sh
uv sync --locked
npm ci
npm run build
PLAYWRIGHT_BROWSERS_PATH="$PWD/.inviter/browsers" .venv/bin/playwright install chromium --no-shell
./Start.command
```

## Trial checklist

1. Use a trusted unlocked PDF under 25 MB, up to 50 pages. Replacing it clears the fields. Use UTF-8 CSV or the first sheet of an XLSX under 3 MB. Include unique headings. Use plain text for phone numbers and names. Indian numbers default to +91. Include + and the country code for other countries. Up to 2,000 guests and 50 columns are supported.
2. Confirm the name and phone mappings. Drag any column to a page, move it or use the lower right corner to resize it. Click a column to add a centered field. Arrow keys nudge focused fields. The design view approximates fit. Check the Message view and downloaded PDF for exact output, particularly the longest names. Each field holds one line. Names are shaped with HarfBuzz and drawn as vector outlines, so they do not require fonts on the recipient's device and cannot be selected as text. The original PDF is retained, including its existing content. Do not use overlays to redact information.
3. Compose the document caption, for example `પ્રિય {{Name}}, આપને લગ્નમાં હાર્દિક આમંત્રણ છે.` The placeholders must match the column headings. Check different recipients. Export one PDF or a ZIP in spreadsheet order. Split large lists if the ZIP exceeds 150 MB.
4. In Review & send, link your personal WhatsApp account by scanning the QR from Linked devices. The Chromium window closes after linking. Use English WhatsApp Web controls. Keep the dedicated profile private. Start by importing a one-row list for a number you control. Confirm the sender, PDF and caption before importing the real list. Only approve guests who expect your messages.
5. Approve a selection of up to 15 guests. The first attempt can begin immediately. The worker waits 5–8 minutes after the last recorded attempt before preparing the next one. Loading and verification can take longer. The limit uses this Mac's calendar day and counts uncertain attempts too. Leave the browser untouched. Stop prevents subsequent clicks, but a click already underway cannot be recalled. Login and browser waits can take up to three minutes to finish.
6. A sent entry indicates a WhatsApp check mark was observed, not delivery or reading. If the outcome is uncertain, inspect the chat before resolving it. Never clear a record unless you confirmed the PDF was not sent. Restarting discards pending approvals and preserves attempts. Re-select remaining guests. The ledger blocks repeated numbers across imports for this wedding.

## Limits and privacy

[WhatsApp's guidance](https://faq.whatsapp.com/361005896189245/?eea=0&locale=en_US) warns that automated or bulk messages may result in bans. No known safe interval exists. Automation is unofficial and can break when WhatsApp Web changes. The worker stops on unverified chats, missing controls or missing confirmation. Saved contacts whose number cannot be read in contact info may need manual sending. For manual use, download each PDF and send through your usual WhatsApp client.

Use one server process and one browser tab. This trial has no multi-user authentication. Keep it bound to loopback. The current draft and guests are in browser local storage. Uploaded PDFs, the unencrypted SQLite ledger and the sensitive Chromium session are under .inviter. Older uploads remain there. Secure this Mac and its backups. To retire the account, unlink the device from the phone, stop the app, clear site data and remove the private files after retaining any needed records. Removing history removes duplicate protection.

Git is for source and lockfiles. Never commit guest files, session cookies, login QR codes, PDFs or the database. A hosted version would need a persistent worker, private storage, access controls, session management, and a remote login flow. A Git push alone cannot run this queue with the Mac off.

## Checks

```sh
.venv/bin/ruff check *.py
TEST_BROWSER=1 .venv/bin/python -m pytest -q
PLAYWRIGHT_BROWSERS_PATH="$PWD/.inviter/browsers" npm test
```

The tests use synthetic data and a simulated chat. They do not verify authenticated WhatsApp delivery. Fonts are distributed with the licenses in fonts/. Review PyMuPDF's AGPL/commercial licensing before distributing or hosting.
