# Inviter

Create personalized wedding invitations from a PDF and a guest spreadsheet. Place and resize fields on any page, preview the final layout, and add a Gujarati or English WhatsApp caption. Each user can manage several senders.

## Set up a wedding

1. Choose **Create account**. Pick a username and a password of at least 10 characters. Signup is open, without email verification or email recovery. Keep the password in a password manager.
2. Add your WhatsApp number and a short sender label. For example, use **Me · Friends**, **Dad · Relatives 1**, and **Mom · Relatives 2**. Include the country code for international numbers. Indian numbers default to +91.
3. Choose **Link WhatsApp**. On the phone that owns this number, open WhatsApp → Linked devices → Link a device. Scan the QR on your own dashboard using a second screen. Only link a phone with the owner's permission. The app checks the sender through the self-chat before allowing a batch.
4. Upload a trusted, unlocked PDF up to 25 MB and 50 pages. Import a UTF-8 CSV or the first worksheet of an XLSX up to 3 MB, 2,000 guests and 50 columns. Use unique headings and text-formatted phone numbers. Confirm the name and phone mappings. You can also type in several guests at once with **Add guests**, and edit or remove them with the pencil and bin buttons next to each guest. The first guests you add replace the samples. When you import another file, choose whether to add only guests whose number is not in the list yet or to replace the whole list. **Gujarati names** writes English names in Gujarati script in a new column, such as `Name (Gujarati)`, and keeps the English column. It runs on this server with the IndicXlit model in models/gujarati, plus the known spellings in gujarati.py. Check every name, because English spelling is ambiguous. Corrections are remembered for that sender.
5. Drag a column to a page or click to insert it. Drag the lower-right handle to resize. Arrow keys nudge a focused field. A field fits one line. Review long names and Gujarati text in **Message** or a downloaded PDF. The design view approximates the final layout. The new text uses vector outlines. Existing content remains, so overlays are unsuitable for redaction.
6. Write a caption such as `પ્રિય {{Name}}, આપને લગ્નમાં હાર્દિક આમંત્રણ છે.` Use exact column headings. Only the name and phone are required. Any other blank detail is left out of the message and the PDF. Fields on the PDF are optional. Set **PDF name** the same way, such as `Darshita_Pranshav_{{Name}}`. It is used for sent and downloaded files. To insert a column as Base64 without the trailing `=`, write `{{btoa(Phone)}}`. **Download all** exports in spreadsheet order. Split large exports into smaller lists if they exceed 40 MB in the cloud or 150 MB locally.
7. Test with a recipient you control first. Review the sender, recipients, document and caption. **Send now** skips the wait for just one guest. A batch waits 8–10 minutes between attempts, plus browser preparation time. The cap is 25 attempts per sender per day, including uncertain sends. Stop cannot recall an in-progress send.
8. Switch senders at the top to import another list and approve its batch separately. The first sender continues while you switch. Drafts, documents, history and queues are separate. Duplicate checking applies within a sender. Check your lists for overlaps across senders.
9. A sent entry indicates a WhatsApp check mark was observed. If an attempt is uncertain, check the chat before resolving it. Never clear an attempt unless you verified it was not sent. Pending approvals are discarded on worker restart. Re-link and approve remaining guests if necessary. No automatic next-day approvals.

## Account and hosting limits

WhatsApp Web automation is unofficial. [WhatsApp warns that automated and bulk messaging can lead to restrictions](https://faq.whatsapp.com/361005896189245/?eea=0&locale=en_US). Timing and volume limits do not guarantee account safety. Use only for expected invitations. Browser controls can change. A manual option is to download the PDF and send it through your usual client.

**Treat the QR as sensitive.** Linking grants the server a WhatsApp Web session with access to chats. Only use a deployment and operator you trust. Never share a pairing QR. Sign-out ends the web login, while approved work continues. Close browser releases the browser slot. To revoke access, unlink the device on the phone. The hosted worker closes idle browsers after 15 minutes. A new worker or deployment may require a fresh QR.

The hosted worker allows up to three browser sessions across the entire deployment. Each user can configure up to six sender entries. Vercel Hobby's [daemon quotas](https://vercel.com/docs/daemons/limits) apply even while idle. At 2 GiB, a continuously running instance uses the 420 GB-hour allowance in roughly nine days. Active CPU and other service quotas can run out earlier. Monitor usage and scale the daemon to zero when finished. The app is a trial for personal use. Public signup can exhaust shared resources.

## Local Mac setup

Install uv and Node 24 first. From a fresh checkout run the following, repeating after source changes.

```sh
uv sync --locked
npm ci
npm run build
PLAYWRIGHT_BROWSERS_PATH="$PWD/.inviter/browsers" .venv/bin/playwright install chromium --no-shell
./Start.command
```

Visit http://127.0.0.1:8765 and keep the Mac awake for local sending. The local server uses one process. Account records and drafts live in SQLite in .inviter. Local PDFs and browser profiles are private files on this Mac. Old single-user trial data is not automatically assigned to a new account. Local accounts are independent of hosted accounts.

## Hosting architecture

- React and TypeScript dashboard served by Vercel. Python FastAPI functions handle authentication, draft storage, PDF rendering, validation and queue requests.
- Username/password login uses Argon2id and a revocable HTTP-only cookie. Server routes check sender ownership. Each sender gets its own browser profile and queue thread.
- Supabase Postgres stores encrypted record values and timed commands. The worker checks the queue and publishes status and short-lived QR previews. The send ledger is saved before a click to guard against accidental replay. The original PDF and current draft stay in storage until removed by the operator. Browser profiles remain on the worker filesystem.
- One worker runs Chromium with a virtual display and owns the active sessions. It runs in Docker on a separate x86 server, set up and updated with `deploy/ec2.sh`. The Vercel daemon in vercel.json is set to zero instances. Never run two workers at once. The service needs outbound access to WhatsApp Web and Supabase. Avoid deployments during active batches.

For a new deployment generate a random 32-byte secret, encoded as hex. In a dedicated Supabase project apply schema.sql after replacing the __DIGEST__ marker with the SHA-256 hex digest of the exact secret string. Configure production-only Vercel secrets INVITER_SECRET, SUPABASE_URL and SUPABASE_KEY (publishable key). Back up the secret securely. Changing it without migrating the records makes existing encrypted data unreadable. Deploy the repository with the Vite preset using vercel.json. Check worker availability and test with synthetic data first. Never commit guest files, QR codes, login profiles, database dumps or environment files.

## Checks

```sh
.venv/bin/ruff check *.py
TEST_BROWSER=1 .venv/bin/python -m pytest -q
npm test
```

Tests use synthetic data and a simulated chat. They cover cross-account denial, sender separation, parallel queues, duplicate prevention, uncertain delivery, captions, PDF rendering and per-guest review. Gujarati fonts include their licenses in fonts/. Review PyMuPDF licensing before redistribution or hosting.

### Independent installations

For another deployment on the same Supabase project, use a new private schema, a distinct RPC function name, and a new random secret. Change the schema and function names throughout the SQL template before applying it. Set `INVITER_STORE_FUNCTION` on that deployment to its RPC name. The default is `inviter_store`. Never point two active workers at the same records table. Separate installations share the database project's resource quotas.
