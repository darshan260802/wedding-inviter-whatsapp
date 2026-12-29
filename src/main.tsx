import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Flower2,
  FileText,
  Users,
  Upload,
  GripVertical,
  Plus,
  Minus,
  Trash2,
  AlignLeft,
  AlignCenter,
  AlignRight,
  ChevronRight,
  ChevronLeft,
  Download,
  ArrowRight,
  MessageCircle,
  ShieldCheck,
  PenLine,
  Send,
  Eye,
  X,
  Type,
  ScanLine,
  Languages,
} from "lucide-react";
import "@fontsource-variable/dm-sans";
import "@fontsource-variable/newsreader";
import "./style.css";
type Row = Record<string, string>;
type Box = {
  id: string;
  key: string;
  x: number;
  y: number;
  w: number;
  h: number;
  font: string;
  align: "left" | "center" | "right";
  size: number;
  weight?: number;
  color: string;
  page: number;
};
type Draft = {
  doc: string;
  title: string;
  sizes: number[][];
  rows: Row[];
  example: boolean;
  boxes: Box[];
  phone: string;
  name: string;
  message: string;
  filename?: string;
  // Corrected Gujarati spellings by lowercase English word.
  spellings?: Row;
};
const basic: Box = {
  id: "first",
  key: "Name",
  page: 0,
  x: 100,
  y: 406,
  w: 300,
  h: 50,
  size: 25,
  weight: 400,
  font: "serif",
  align: "center",
  color: "#8b4835",
};
const sample: Draft = {
  doc: "sample",
  title: "Wedding invitation.pdf",
  sizes: [[500, 700]],
  rows: [
    "Priya Shah",
    "શ્રી કૃષ્ણ પટેલ અને પરિવાર",
    "Aditi Mehta",
    "Rohan Desai",
  ].map((Name, i) => ({
    Name,
    Phone: "+91 00000 0000" + i,
    City: ["Ahmedabad", "Surat", "Rajkot", "Mumbai"][i],
  })),
  example: true,
  boxes: [basic],
  phone: "Phone",
  name: "Name",
  message:
    "Dear {{Name}},\n\nWe would love to have you with us on our wedding day! Please find your invitation attached. 💌",
};
type Status = {
  linked: boolean;
  qr?: string;
  running: boolean;
  window_open: boolean;
  note: string;
  next: number;
  history: Row;
  waiting: Row;
  wait_id: string | null;
  today: number;
};
const clamp = (x: number, max: number, min = 0) =>
  Math.max(min, Math.min(x, max));
// Mirrors personalize in dispatch.py: {{column}} or {{btoa(column)}}.
const parseField = (token: string, row: Row) => {
  const call = Object.hasOwn(row, token) ? null : /^btoa\((.+)\)$/s.exec(token);
  return { key: call ? call[1] : token, encoded: !!call };
};
// Base64 of the UTF-8 text, since btoa alone rejects Gujarati, without "=".
const encode = (value: string) =>
  btoa(
    Array.from(new TextEncoder().encode(value), (b) =>
      String.fromCharCode(b),
    ).join(""),
  ).replace(/=+$/, "");
const renameField = (template: string, from: string, to: string) =>
  template
    .replaceAll("{{" + from + "}}", () => "{{" + to + "}}")
    .replaceAll("{{btoa(" + from + ")}}", () => "{{btoa(" + to + ")}}");
async function request(path: string, data?: unknown, sid = ""): Promise<any> {
  const file = data instanceof File;
  const r = await fetch("/api/" + path, {
    method: data === undefined ? "GET" : "POST",
    headers: {
      "x-sender": sid,
      "x-inviter": "1",
      "content-type": file ? "application/octet-stream" : "application/json",
    },
    body: file ? data : JSON.stringify(data),
  });
  if (r.status === 401 && sid) location.reload();
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : "Check file size, field positions and input values.",
    );
  }
  if (path.startsWith("export/")) return r.blob();
  if (!path.startsWith("render")) return r.json();
  if (!r.headers.get("content-type")?.includes("application/json"))
    return r.blob();
  const { transfer, count, mime } = await r.json();
  const parts: Blob[] = [];
  for (let i = 0; i < count; i++)
    parts.push(await request("export/" + transfer + "/" + i, undefined, sid));
  return new Blob(parts, { type: mime });
}
type Sender = { id: string; label: string; phone: string };
type User = { username: string; senders: Sender[]; cloud: boolean };
function Loading({ children }: { children: string }) {
  return (
    <span className="loading" role="status">
      <i aria-hidden="true" />
      {children}
    </span>
  );
}
const weights = [
  "Thin",
  "Extra light",
  "Light",
  "Regular",
  "Medium",
  "Semi-bold",
  "Bold",
  "Extra bold",
  "Black",
];
function Account() {
  const [user, login] = useState<User | null>(),
    [current, choose] = useState<Sender>(),
    [error, fail] = useState(""),
    [signup, mode] = useState(false),
    [busy, block] = useState(false),
    [leaving, leave] = useState(false),
    [initial, load] = useState<Draft>();
  async function switchTo(sender?: Sender) {
    choose(sender);
    load(undefined);
    fail("");
    if (sender) {
      block(true);
      try {
        load((await request("draft", undefined, sender.id)) || sample);
      } catch (e) {
        fail(String(e));
        choose(undefined);
      } finally {
        block(false);
      }
    }
  }
  async function session() {
    const account: User = await request("me");
    login(account);
    await switchTo(account.senders[0]);
  }
  useEffect(() => {
    session().catch(() => login(null));
  }, []);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    block(true);
    fail("");
    const values = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (!user) {
        await request("auth/" + (signup ? "signup" : "login"), values);
        await session();
      } else {
        const next: Sender = await request("senders", values);
        login({ ...user, senders: [...user.senders, next] });
        await switchTo(next);
      }
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e));
    } finally {
      block(false);
    }
  }
  async function logout() {
    try {
      leave(true);
      await request("logout", {});
      location.reload();
    } catch {
      leave(false);
      fail("Sign out failed. Please reload.");
    }
  }
  if (leaving || user === undefined || (current && !initial))
    return (
      <div className="access">
        <Loading>
          {leaving
            ? "Signing out…"
            : current
              ? "Loading sender…"
              : "Opening Inviter…"}
        </Loading>
      </div>
    );
  if (user && current && initial)
    return (
      <App key={current.id} {...{ user, current, switchTo, logout, initial }} />
    );
  return (
    <div className="access">
      <form key={user?.username || "login"} onSubmit={submit}>
        <strong className="brand">
          <Flower2 />
          Inviter
        </strong>
        {user ? (
          <>
            <h1>Add a sender</h1>
            <p>
              Each WhatsApp number gets its own guest list, invitation and
              queue. Only link numbers you have permission to use.
            </p>
            <label>
              Sender label
              <input
                required
                name="label"
                placeholder="Dad · Relatives"
                maxLength={48}
              />
            </label>
            <label>
              WhatsApp number
              <input
                name="phone"
                type="tel"
                required
                placeholder="+91 98765 43210"
              />
            </label>
            <p>Link this phone from the sender panel after adding it.</p>
            <button disabled={busy} className="primary wide">
              {busy ? <Loading>Adding sender…</Loading> : "Add sender"}
            </button>
            {user.senders.length > 0 && (
              <button
                type="button"
                className="wide"
                onClick={() => switchTo(user.senders[0])}
              >
                Back to editor
              </button>
            )}
            <button type="button" className="plain" onClick={logout}>
              Sign out of {user.username}
            </button>
          </>
        ) : (
          <>
            <h1>{signup ? "Create account" : "Sign in"}</h1>
            <p>
              {signup
                ? "No email or verification code required. Save your password. There’s no email recovery."
                : "Open your private invitations and guest lists."}
            </p>
            <label>
              Username
              <input
                name="username"
                autoComplete="username"
                pattern={"[a-zA-Z0-9._\\-]{3,40}"}
                title="3–40 letters, digits, dots, underscores or hyphens"
                required
              />
            </label>
            <label>
              Password
              <input
                name="password"
                type="password"
                minLength={10}
                maxLength={128}
                autoComplete={signup ? "new-password" : "current-password"}
                placeholder="At least 10 characters"
                required
              />
            </label>
            <button className="primary wide" disabled={busy}>
              {busy ? (
                <Loading>
                  {signup ? "Creating account…" : "Signing in…"}
                </Loading>
              ) : signup ? (
                "Create account"
              ) : (
                "Sign in"
              )}
            </button>
            <button
              type="button"
              className="plain"
              onClick={() => {
                mode(!signup);
                fail("");
              }}
            >
              {signup
                ? "Already registered? Sign in"
                : "New here? Create account"}
            </button>
          </>
        )}
        {error && (
          <p className="failure" role="alert">
            {error}
          </p>
        )}
      </form>
    </div>
  );
}
type Incoming = { data: Row[]; merged: Row[]; added: number };
function ImportChoice({
  incoming: { data, merged, added },
  current,
  append,
  replace,
  close,
}: {
  incoming: Incoming;
  current: number;
  append: () => void;
  replace: () => void;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  useEffect(() => modal.current!.showModal(), []);
  const count = (n: number, kind = "") =>
      n + " " + kind + (n === 1 ? "guest" : "guests"),
    skipped = data.length - added,
    full = merged.length > 2000;
  return (
    <dialog ref={modal} onClose={close}>
      <h2>Import {count(data.length)}</h2>
      <p>
        {count(added, "new ")}
        {skipped > 0 && " · " + skipped + " already in your list or repeated"}.
        Guests are matched by phone number. Adding keeps your current guests
        exactly as they are.
      </p>
      <p>Replacing removes your current list and uses only this file.</p>
      {full && (
        <p className="failure" role="alert">
          A list can hold up to 2,000 guests.
        </p>
      )}
      <button
        className="primary wide"
        disabled={!added || full}
        onClick={append}
      >
        {added ? "Add " + count(added, "new ") : "No new guests"}
      </button>
      <button className="wide" onClick={replace}>
        Replace all {count(current)}
      </button>
      <button className="wide" onClick={() => modal.current?.close()}>
        Cancel
      </button>
    </dialog>
  );
}
function GuestForm({
  guest,
  keys,
  name,
  phone,
  room,
  check,
  save,
  close,
}: {
  guest?: Row;
  keys: string[];
  name: string;
  phone: string;
  room: number;
  check: (guests: Row[]) => Promise<{ at: number; problem: string } | null>;
  save: (guests: Row[]) => void;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null),
    form = useRef<HTMLFormElement>(null);
  const [error, fail] = useState(""),
    [busy, block] = useState(false),
    [lines, extend] = useState(guest ? 1 : Math.min(3, room));
  useEffect(() => modal.current!.showModal(), []);
  function read(): Row[] {
    const values = new FormData(form.current!);
    return Array.from({ length: lines }, (_, n) =>
      Object.fromEntries(
        keys.map((k, i) => [k, String(values.get(n + "-" + i)).trim()]),
      ),
    );
  }
  const filled = (r: Row) => Object.values(r).some(Boolean);
  // Escape or Cancel must not silently drop a list someone typed in.
  const leave = () =>
    !!guest || !read().some(filled) || confirm("Discard these guests?");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const all = read(),
      used = all.map((_, n) => n).filter((n) => filled(all[n])),
      where = (n: number, text: string) =>
        guest
          ? text[0].toUpperCase() + text.slice(1)
          : "Row " + (n + 1) + ": " + text;
    if (!used.length && !guest) return fail("Fill in at least one guest.");
    const unnamed = guest
      ? all[0][name]
        ? -1
        : 0
      : (used.find((n) => !all[n][name]) ?? -1);
    if (unnamed >= 0) return fail(where(unnamed, "enter a name."));
    const next = used.map((n) => all[n]);
    block(true);
    fail("");
    try {
      const found = await check(next);
      if (!modal.current?.open) return;
      if (found) fail(where(used[found.at], found.problem));
      else save(next);
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e));
    } finally {
      block(false);
    }
  }
  const input = (n: number, i: number) => (
    <input
      name={n + "-" + i}
      aria-label={guest ? undefined : keys[i] + ", row " + (n + 1)}
      defaultValue={guest?.[keys[i]]}
      readOnly={busy}
      maxLength={500}
      autoComplete="off"
    />
  );
  return (
    <dialog
      ref={modal}
      className={guest ? "" : "sheet"}
      onCancel={(e) => {
        if (!leave()) e.preventDefault();
      }}
      onClose={close}
    >
      <form ref={form} onSubmit={submit}>
        <h2>{guest ? "Edit guest" : "Add guests"}</h2>
        {guest ? (
          keys.map((k, i) => (
            <label key={k}>
              {k}
              {input(0, i)}
            </label>
          ))
        ) : (
          <>
            <div className="grid">
              <table>
                <thead>
                  <tr>
                    <th />
                    {keys.map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Array.from({ length: lines }, (_, n) => (
                    <tr
                      key={n}
                      onInput={() => {
                        if (n === lines - 1 && lines < room) extend(lines + 1);
                      }}
                    >
                      <th>{n + 1}</th>
                      {keys.map((k, i) => (
                        <td key={k}>{input(n, i)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button
              type="button"
              disabled={busy || lines >= room}
              onClick={() => extend(lines + 1)}
            >
              <Plus />
              Add row
            </button>
          </>
        )}
        <p>
          {!guest && "Blank rows are skipped. "}India +91 by default. Include +
          and country code for other numbers.
        </p>
        {error && (
          <p className="failure" role="alert">
            {error}
          </p>
        )}
        <div className="row">
          <button
            type="button"
            onClick={() => leave() && modal.current?.close()}
          >
            Cancel
          </button>
          <button className="primary" disabled={busy}>
            {busy ? (
              <Loading>Checking numbers…</Loading>
            ) : guest ? (
              "Save guest"
            ) : (
              "Save guests"
            )}
          </button>
        </div>
      </form>
    </dialog>
  );
}
type Part = { text: string; options: string[]; sure: boolean };
type Spelling = { name: string; parts: Part[]; first: string; text: string };
function GujaratiForm({
  names,
  known,
  convert,
  save,
  close,
}: {
  names: string[];
  known: Row;
  convert: (names: string[]) => Promise<Part[][]>;
  save: (found: Map<string, string>, learned: Row) => void;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const [list, set] = useState<Spelling[]>(),
    [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    modal.current!.showModal();
    (async () => {
      const done: Spelling[] = [];
      for (let i = 0; i < names.length; i += 100) {
        const some = names.slice(i, i + 100);
        const result = await convert(some);
        if (!active) return;
        result.forEach((parts, n) => {
          for (const part of parts) {
            const word = part.text.toLowerCase();
            if (Object.hasOwn(known, word)) {
              part.options = [...new Set([known[word], ...part.options])];
              part.sure = true;
            }
          }
          const text = parts.map((p) => p.options[0] ?? p.text).join("");
          done.push({ name: some[n], parts, first: text, text });
        });
      }
      set(done);
    })().catch((e) => active && fail(e.message));
    return () => {
      active = false;
    };
  }, []);
  const change = (n: number, v: Partial<Spelling>) =>
    set((prev) => prev!.map((s, i) => (i === n ? { ...s, ...v } : s)));
  function choose(n: number, at: number, next: string) {
    const { parts, text } = list![n],
      [old, ...others] = parts[at].options;
    const swapped = parts.map((p, i) =>
      i === at
        ? { ...p, options: [next, old, ...others.filter((o) => o !== next)] }
        : p,
    );
    change(n, {
      parts: swapped,
      // Keep other edits in the box if this word is still there.
      text: text.includes(old)
        ? text.replace(old, () => next)
        : swapped.map((p) => p.options[0] ?? p.text).join(""),
    });
  }
  const leave = () =>
    !list?.some((s) => s.text !== s.first) ||
    confirm("Discard these spellings?");
  function submit(e: React.FormEvent) {
    e.preventDefault();
    const learned: Row = {};
    for (const { name, first, text } of list!) {
      const [words, before, after] = [name, first, text].map((v) =>
        v.trim().split(/\s+/),
      );
      if (words.length !== after.length || words.length !== before.length)
        continue;
      words.forEach((word, i) => {
        if (/^[a-z]+$/i.test(word) && after[i] !== before[i])
          learned[word.toLowerCase()] = after[i];
      });
    }
    save(new Map(list!.map((s) => [s.name, s.text.trim()])), learned);
  }
  return (
    <dialog
      ref={modal}
      className="sheet"
      onCancel={(e) => {
        if (!leave()) e.preventDefault();
      }}
      onClose={close}
    >
      <form onSubmit={submit}>
        <h2>Gujarati names</h2>
        <p>
          Read every name before saving. The same English spelling can be
          written in more than one way. Pick another spelling or type your own.
        </p>
        {error ? (
          <p className="failure" role="alert">
            {error}
          </p>
        ) : !list ? (
          <Loading>Writing names…</Loading>
        ) : (
          <div className="grid">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Gujarati</th>
                  <th>Other spellings</th>
                </tr>
              </thead>
              <tbody>
                {list.map((s, n) => (
                  <tr key={s.name}>
                    <th>{s.name}</th>
                    <td>
                      <input
                        aria-label={"Gujarati for " + s.name}
                        value={s.text}
                        maxLength={500}
                        onChange={(e) => change(n, { text: e.target.value })}
                      />
                    </td>
                    <td className="spellings">
                      {s.parts.map(
                        (p, i) =>
                          p.options.length > 1 && (
                            <select
                              key={i}
                              aria-label={"Spelling of " + p.text}
                              className={p.sure ? "" : "active"}
                              value={p.options[0]}
                              onChange={(e) => choose(n, i, e.target.value)}
                            >
                              {[...p.options].sort().map((o) => (
                                <option key={o}>{o}</option>
                              ))}
                            </select>
                          ),
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list && (
          <p>Green words were guessed, so check those most carefully.</p>
        )}
        <div className="row">
          <button
            type="button"
            onClick={() => leave() && modal.current?.close()}
          >
            Cancel
          </button>
          <button className="primary" disabled={!list}>
            Save names
          </button>
        </div>
      </form>
    </dialog>
  );
}
function App({
  user,
  current,
  switchTo,
  logout,
  initial,
}: {
  user: User;
  current: Sender;
  switchTo: (sender?: Sender) => void;
  logout: () => void;
  initial: Draft;
}) {
  const api = (path: string, data?: unknown) => request(path, data, current.id);
  const [draft, set] = useState<Draft>(initial);
  const [saved, record] = useState("Saved");
  const saving = useRef(Promise.resolve());
  const latest = useRef(initial);
  const { doc, rows, boxes, sizes, phone, name, message, example } = draft;
  const [idx, choose] = useState(0),
    [page, go] = useState(0),
    [step, tab] = useState(0),
    [selected, select] = useState(boxes[0]?.id || ""),
    [zoom, scale] = useState(100);
  const [notice, warn] = useState(""),
    [image, show] = useState(""),
    [issue, report] = useState(""),
    [phones, numbers] = useState<(string | null)[]>([]),
    [status, update] = useState<Status>(),
    [pending, wait] = useState(""),
    [batch, pick] = useState<number[]>([]),
    [editing, edit] = useState<number | "new">(),
    [spelling, spell] = useState(false),
    [incoming, receive] = useState<Incoming>();
  const busy = !!pending;
  const pdf = useRef<HTMLInputElement>(null),
    list = useRef<HTMLInputElement>(null),
    canvas = useRef<HTMLDivElement>(null),
    text = useRef<HTMLTextAreaElement>(null),
    fileField = useRef<HTMLInputElement>(null),
    target = useRef<"message" | "filename">("message"),
    modal = useRef<HTMLDialogElement>(null);
  const row = rows[idx],
    keys = Object.keys(row),
    [W, H] = sizes[page],
    field = boxes.find((b) => b.id === selected && b.page === page);
  const patch = (v: Partial<Draft>) => set((prev) => ({ ...prev, ...v }));
  const change = (id: string, v: Partial<Box>) =>
    set((prev) => ({
      ...prev,
      boxes: prev.boxes.map((b) => (b.id === id ? { ...b, ...v } : b)),
    }));
  const label = (i: number) => rows[i][name] || "Guest " + (i + 1);
  const filename = draft.filename ?? "Invitation_{{" + name + "}}";
  const fill = (template: string, i: number) =>
    template.replace(/( ?){{([^{}]+)}}/g, (_, space, token) => {
      const { key, encoded } = parseField(token, rows[i]);
      if (!Object.hasOwn(rows[i], key)) return space + "⚠ " + key;
      const value = rows[i][key];
      // A blank detail is left out together with the space before it.
      if (!value.trim()) return key === native ? space + "⚠ " + key : "";
      return space + (encoded ? encode(value) : value);
    });
  const caption = (i: number) => fill(message, i);
  // Mirrors file_name in dispatch.py, which names the file that is sent.
  const pdfName = (i: number) =>
    (Array.from(
      fill(filename.replace(/\.pdf\s*$/i, ""), i)
        .replace(
          /[\x00-\x1f\x7f/\\:*?"<>|\u200e\u200f\u202a-\u202e\u2066-\u2069]/g,
          " ",
        )
        .trim()
        .replace(/\s+/g, " "),
    )
      .slice(0, 80)
      .join("")
      .replace(/^[ .]+|[ .]+$/g, "") || "Invitation") + ".pdf";
  const design = { doc, boxes, rows: [row] };
  useEffect(() => {
    if (draft === initial) return;
    record("Saving…");
    latest.current = draft;
    const id = setTimeout(() => {
      saving.current = saving.current
        .then(() => api("draft", draft))
        .then(() => {
          if (latest.current === draft) record("Saved");
        })
        .catch(() => record("Save failed"));
    }, 350);
    return () => clearTimeout(id);
  }, [draft]);
  useEffect(() => {
    let active = true;
    let id: number;
    async function refresh() {
      try {
        const state = await api("status");
        if (active) update(state);
      } catch {
        if (active) update(undefined);
      }
      if (active)
        id = window.setTimeout(refresh, document.hidden ? 15000 : 2500);
    }
    refresh();
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);
  useEffect(() => {
    let active = true;
    numbers([]);
    pick([]);
    api(
      "phones",
      rows.map((r) => r[phone]),
    )
      .then((p) => active && numbers(p))
      .catch((e) => warn(e.message));
    return () => {
      active = false;
    };
  }, [rows, phone]);
  const preview = JSON.stringify({
    ...design,
    boxes: step ? boxes : [],
    rows: step ? [row] : [{}],
  });
  useEffect(() => {
    let active = true,
      url = "";
    show("");
    report("");
    api("render?page=" + page, JSON.parse(preview))
      .then((blob) => {
        if (active) {
          url = URL.createObjectURL(blob);
          show(url);
        }
      })
      .catch((e) => active && report(e.message));
    return () => {
      active = false;
      URL.revokeObjectURL(url);
    };
  }, [preview, page]);
  async function run(label: string, fn: () => Promise<void>) {
    wait(label);
    warn("");
    try {
      await fn();
    } catch (e) {
      warn(String(e instanceof Error ? e.message : e));
    } finally {
      wait("");
    }
  }
  function upload(file: File | undefined, isPDF: boolean) {
    if (!file) return;
    run(isPDF ? "Uploading PDF…" : "Importing guests…", async () => {
      if (isPDF) {
        if (file.size > 25000000) throw Error("Choose a PDF up to 25 MB.");
        let result;
        const transfer = crypto.randomUUID().replaceAll("-", ""),
          chunk = 3000000,
          count = Math.max(1, Math.ceil(file.size / chunk));
        for (let part = 0; part < count; part++) {
          if (count > 1) wait("Uploading PDF · " + (part + 1) + " of " + count);
          result = await api(
            "upload?transfer=" + transfer + "&part=" + part + "&count=" + count,
            new File([file.slice(part * chunk, (part + 1) * chunk)], file.name),
          );
        }
        patch({ ...result, title: file.name, boxes: [] });
        select("");
        go(0);
        scale(100);
      } else {
        const data: Row[] = await api(
          "import?excel=" + /\.xlsx$/i.test(file.name),
          file,
        );
        if (example) return replaceGuests(data);
        receive(await mergeGuests(data));
        return;
      }
      tab(0);
    });
  }
  const detect = (cols: string[]) => ({
    p:
      cols.find((x) => /phone|mobile|whatsapp|ફોન/i.test(x)) ||
      cols[1] ||
      cols[0],
    n: cols.find((x) => /name|નામ/i.test(x)) || cols[0],
  });
  function replaceGuests(data: Row[]) {
    const cols = Object.keys(data[0]),
      { p, n } = detect(cols);
    choose(0);
    pick([]);
    patch({
      rows: data,
      example: false,
      phone: p,
      name: n,
      boxes: boxes
        .map((b) => (b.key === name ? { ...b, key: n } : b))
        .filter((b) => cols.includes(b.key)),
      message: renameField(message, name, n),
      filename: renameField(filename, name, n),
    });
    tab(0);
  }
  // Adds only guests whose number is not in the list, under its columns.
  async function mergeGuests(data: Row[]): Promise<Incoming> {
    const cols = Object.keys(data[0]),
      found = detect(cols),
      n = cols.includes(name) ? name : found.n,
      p = cols.includes(phone) ? phone : found.p;
    const names = new Map([
      [n, name],
      [p, phone],
    ]);
    for (const c of cols) {
      if (names.has(c)) continue;
      const taken = new Set(names.values()),
        same = (k: string) => k.toLowerCase() === c.toLowerCase();
      let to = keys.find((k) => same(k) && !taken.has(k)) ?? c;
      while (taken.has(to)) to += " 2";
      names.set(c, to);
    }
    const all = [...new Set([...keys, ...names.values()])],
      blank = Object.fromEntries(all.map((k) => [k, ""]));
    const list = [
      ...rows,
      ...data.map((r) =>
        Object.fromEntries(cols.map((c) => [names.get(c)!, r[c]])),
      ),
    ].map((r): Row => ({ ...blank, ...r }));
    const valid: (string | null)[] = await api(
      "phones",
      list.map((r) => r[phone]),
    );
    // Without a valid number, only an identical name and number is a repeat.
    const seen = new Set<string>();
    const merged = list.filter((r, i) => {
      const id = valid[i] ?? JSON.stringify([r[name], r[phone]]),
        repeat = seen.has(id);
      seen.add(id);
      return i < rows.length || !repeat;
    });
    return { data, merged, added: merged.length - rows.length };
  }
  const locked = busy || !!status?.running;
  async function checkGuests(next: Row[]) {
    const old = typeof editing === "number" ? rows[editing] : undefined;
    // An imported number that needs fixing must not block other edits.
    if (old && old[phone] === next[0][phone]) return null;
    const others = example ? [] : rows.filter((r) => r !== old),
      all = [...others, ...next];
    const found: (string | null)[] = await api(
      "phones",
      all.map((r) => r[phone]),
    );
    for (let at = 0; at < next.length; at++) {
      const i = others.length + at,
        first = found.indexOf(found[i]);
      if (!found[i]) return { at, problem: "enter a valid phone number." };
      if (first < i)
        return {
          at,
          problem:
            (all[first][name] || "Another guest") +
            " already has this phone number.",
        };
    }
    return null;
  }
  function saveGuests(next: Row[]) {
    // The first real guests replace the samples.
    const kept = example ? [] : rows;
    if (typeof editing === "number") {
      // A new name must not go out with the old name's Gujarati spelling.
      const old = rows[editing],
        [guest] = next;
      if (
        old[native] &&
        old[native] === guest[native] &&
        old[name] !== guest[name]
      )
        next = [{ ...guest, [native]: "" }];
    } else choose(kept.length);
    pick([]);
    patch({
      rows:
        editing === "new"
          ? [...kept, ...next]
          : rows.map((r, i) => (i === editing ? next[0] : r)),
      example: false,
    });
    edit(undefined);
  }
  const native = name + " (Gujarati)";
  // Guests with a name but no Gujarati spelling yet.
  const unwritten =
    example || name.endsWith(" (Gujarati)")
      ? []
      : [...new Set(rows.filter((r) => !r[native]).map((r) => r[name]))].filter(
          Boolean,
        );
  function saveNames(found: Map<string, string>, learned: Row) {
    pick([]);
    patch({
      rows: rows.map((r) => ({
        ...r,
        [native]: r[native] || found.get(r[name]) || "",
      })),
      spellings: { ...draft.spellings, ...learned },
    });
    spell(false);
  }
  function removeGuest(i: number) {
    if (!confirm("Remove " + label(i) + " from this guest list?")) return;
    // Clear the selection now, since it refers to guests by position.
    pick([]);
    choose(clamp(i < idx ? idx - 1 : idx, rows.length - 2));
    patch({ rows: rows.filter((_, j) => j !== i) });
  }
  const guestActions = (i: number, title: string) =>
    !example && (
      <>
        <button
          title={"Edit " + title}
          aria-label={"Edit " + title}
          disabled={locked}
          onClick={() => edit(i)}
        >
          <PenLine />
        </button>
        <button
          title={
            rows.length > 1
              ? "Remove " + title
              : "Remove " + title + " (keep at least one guest)"
          }
          aria-label={"Remove " + title}
          disabled={locked || rows.length < 2}
          onClick={() => removeGuest(i)}
        >
          <Trash2 />
        </button>
      </>
    );
  function add(key: string, x = W / 2, y = H / 2) {
    if (boxes.length >= 100) return warn("Use up to 100 fields.");
    const w = W * 0.54,
      h = Math.min(H, Math.max(30, W * 0.1));
    const b = {
      ...basic,
      id: crypto.randomUUID(),
      x: clamp(x - w / 2, W - w),
      y: clamp(y - h / 2, H - h),
      w,
      h,
      key,
      page,
      size: clamp(Math.round(W * 0.045), 80, 8),
    };
    patch({ boxes: [...boxes, b] });
    select(b.id);
  }
  function drag(e: React.PointerEvent, b: Box, resize = false) {
    e.stopPropagation();
    select(b.id);
    const el = e.currentTarget as HTMLElement;
    el.setPointerCapture(e.pointerId);
    const ratio = W / canvas.current!.getBoundingClientRect().width;
    el.onpointermove = (v) => {
      const dx = (v.clientX - e.clientX) * ratio,
        dy = (v.clientY - e.clientY) * ratio;
      change(
        b.id,
        resize
          ? { w: clamp(b.w + dx, W - b.x, 10), h: clamp(b.h + dy, H - b.y, 10) }
          : { x: clamp(b.x + dx, W - b.w), y: clamp(b.y + dy, H - b.h) },
      );
    };
    el.onlostpointercapture = () => (el.onpointermove = null);
  }
  function download(all = false) {
    run(all ? "Preparing downloads…" : "Generating PDF…", async () => {
      const blob = await api("render", {
        ...design,
        filename,
        rows: all ? rows : [row],
      });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = all && rows.length > 1 ? "Invitations.zip" : pdfName(idx);
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    });
  }
  function action(path: string, data: unknown = {}) {
    run(
      (
        {
          link: "Connecting to WhatsApp…",
          stop: "Stopping queue…",
          "close-window": "Closing browser…",
          resolve: "Updating status…",
          start: "Preparing invitations…",
        } as Record<string, string>
      )[path] || "Working…",
      async () => {
        update(await api(path, data));
        if (path === "start") {
          pick([]);
          modal.current?.close();
        }
      },
    );
  }
  function instant(i: number) {
    const number = phones[i];
    if (!number || !status) return;
    const queued = status.running;
    const body = queued ? status.waiting[number] : caption(i);
    if (
      !confirm(
        "From " +
          current.label +
          " (" +
          current.phone +
          ")\nSend now to " +
          label(i) +
          " (" +
          number +
          ")?\n\n" +
          (queued ? "" : pdfName(i) + "\n\n") +
          body +
          "\n\n" +
          (queued
            ? "Uses the approved PDF and caption. Other guests keep their scheduled wait."
            : "Only this guest will receive the PDF. WhatsApp may restrict automated messaging."),
      )
    )
      return;
    run("Preparing invitation…", async () => {
      const result = queued
        ? await api("expedite", { phone: number, wait_id: status.wait_id })
        : await api("start", {
            ...design,
            rows: [rows[i]],
            message,
            filename,
            phone,
            approved: true,
            immediate: true,
          });
      update(result);
      pick((prev) => prev.filter((j) => j !== i));
      choose(i);
    });
  }
  const limit = 25 - (status?.today || 0);
  function reason(i: number) {
    const p = phones[i];
    if (example) return "Sample";
    if (!p) return "Invalid phone";
    if (phones.indexOf(p) !== i) return "Duplicate";
    const state = status?.history[p];
    if (state && state !== "cleared") return state;
    if (!rows[i][name]?.trim()) return "Missing name";
    const used = [
      ...boxes.map((b) => b.key),
      ...Array.from(
        (message + filename).matchAll(/{{([^{}]+)}}/g),
        (m) => parseField(m[1], rows[i]).key,
      ),
    ];
    if (used.some((key) => !Object.hasOwn(rows[i], key)))
      return "Unknown field";
    // The Gujarati spelling is the guest's name too. Other details may be blank.
    if (used.includes(native) && !rows[i][native].trim())
      return "Missing Gujarati name";
    return "";
  }
  const todo = [
    !status?.linked && "link WhatsApp",
    doc === "sample" && "upload your PDF",
    example && "add your guests",
  ].filter(Boolean);
  const options = keys.map((k) => <option key={k}>{k}</option>);
  const guest = (
    <div className="row guest">
      <button
        title="Previous guest"
        disabled={!idx}
        onClick={() => choose(idx - 1)}
      >
        <ChevronLeft />
      </button>
      <select
        aria-label="Preview guest"
        value={idx}
        onChange={(e) => choose(+e.target.value)}
      >
        {rows.map((_, i) => (
          <option key={i} value={i}>
            {label(i)}
          </option>
        ))}
      </select>
      <button
        title="Next guest"
        disabled={idx === rows.length - 1}
        onClick={() => choose(idx + 1)}
      >
        <ChevronRight />
      </button>
      {guestActions(idx, "guest")}
    </div>
  );
  const tools = (
    <div className="row tools">
      <button
        title="Zoom out"
        disabled={zoom <= 50}
        onClick={() => scale(zoom - 25)}
      >
        <Minus />
      </button>
      <button onClick={() => scale(100)}>{zoom}%</button>
      <button
        title="Zoom in"
        disabled={zoom >= 250}
        onClick={() => scale(zoom + 25)}
      >
        <Plus />
      </button>
      <i />
      <button
        disabled={!page}
        title="Previous page"
        onClick={() => go(page - 1)}
      >
        <ChevronLeft />
      </button>
      {page + 1} / {sizes.length}
      <button
        title="Next page"
        disabled={page === sizes.length - 1}
        onClick={() => go(page + 1)}
      >
        <ChevronRight />
      </button>
    </div>
  );
  return (
    <>
      <header>
        <strong>
          <Flower2 />
          Inviter
        </strong>
        <nav>
          {["Design", "Message", "Review & send"].map((t, i) => (
            <button
              key={i}
              className={step === i ? "active" : ""}
              onClick={() => tab(i)}
            >
              <span>{i + 1}</span>
              {t}
            </button>
          ))}
        </nav>
        {step < 2 ? (
          <button className="primary" onClick={() => tab(step + 1)}>
            {step ? "Review & send" : "Write message"}
            <ArrowRight />
          </button>
        ) : (
          <button onClick={() => tab(0)}>
            <PenLine />
            Edit design
          </button>
        )}
      </header>
      {pending && (
        <div className="operation">
          <Loading>{pending}</Loading>
        </div>
      )}
      {notice && (
        <div className="alert" role="alert">
          {notice}
          <button onClick={() => warn("")}>
            <X />
          </button>
        </div>
      )}
      <div className="senderbar">
        <select
          aria-label="Active sender"
          value={current.id}
          disabled={busy || saved !== "Saved"}
          onChange={(e) =>
            switchTo(user.senders.find((s) => s.id === e.target.value))
          }
        >
          {user.senders.map((s) => (
            <option value={s.id} key={s.id}>
              {s.label} · {s.phone}
            </option>
          ))}
        </select>
        <button disabled={busy || saved !== "Saved"} onClick={() => switchTo()}>
          <Plus />
          Add sender
        </button>
        <button
          disabled={!status || status.running || busy}
          onClick={() => action("link")}
          className={status?.linked ? "active" : ""}
        >
          <ScanLine />
          {status?.linked ? "Linked" : status?.qr ? "Scan QR" : "Link WhatsApp"}
        </button>
        <span className="activity" title={status?.note}>
          {!status ? (
            <Loading>Checking connection…</Loading>
          ) : status.running && !status.next && !status.qr ? (
            <Loading>{status.note}</Loading>
          ) : status.running || status.note?.startsWith("Stopped") ? (
            status.note
          ) : saved === "Saving…" ? (
            <Loading>Saving…</Loading>
          ) : (
            saved
          )}
        </span>
        <button disabled={saved === "Saving…"} onClick={logout}>
          Sign out · {user.username}
        </button>
      </div>
      {status?.qr && (
        <div className="qr">
          <div>
            <h2>Link {current.label}</h2>
            <strong>{current.phone}</strong>
            <p>
              On this phone open WhatsApp → Linked devices → Link a device. Scan
              below. This grants Inviter access to your WhatsApp account. Never
              share this code.
            </p>
            <img src={status.qr} alt="WhatsApp linking QR code" />
            <button
              disabled={busy}
              className="wide"
              onClick={() => action("stop")}
            >
              {busy ? <Loading>Stopping…</Loading> : "Cancel linking"}
            </button>
          </div>
        </div>
      )}
      <main className={step === 2 ? "review" : ""}>
        <aside>
          <section>
            <h2>
              <FileText />
              Invitation PDF
            </h2>
            <p className="truncate">{draft.title}</p>
            <input
              hidden
              type="file"
              accept=".pdf"
              ref={pdf}
              onChange={(e) => {
                upload(e.target.files?.[0], true);
                e.target.value = "";
              }}
            />
            <button
              className="wide"
              disabled={busy || status?.running}
              onClick={() => pdf.current?.click()}
            >
              <Upload />
              {doc === "sample" ? "Upload PDF" : "Replace PDF"}
            </button>
          </section>
          <section>
            <h2>
              <Users />
              Guest list <small>{rows.length}</small>
            </h2>
            <p>
              {example
                ? "Sample guests · CSV or Excel supported"
                : rows.length +
                  (rows.length === 1 ? " guest · " : " guests · ") +
                  phones.filter(Boolean).length +
                  " valid numbers"}
            </p>
            <input
              hidden
              type="file"
              accept=".csv,.xlsx"
              ref={list}
              onChange={(e) => {
                upload(e.target.files?.[0], false);
                e.target.value = "";
              }}
            />
            <button
              className="wide"
              disabled={busy || status?.running}
              onClick={() => list.current?.click()}
            >
              <Upload />
              Import guests
            </button>
            <button
              className="wide"
              disabled={locked || (!example && rows.length >= 2000)}
              onClick={() => edit("new")}
            >
              <Plus />
              Add guests
            </button>
            <button
              className="wide"
              disabled={locked || !unwritten.length}
              title="Write names in Gujarati script in a new column"
              onClick={() => spell(true)}
            >
              <Languages />
              Gujarati names{unwritten.length > 0 && ` (${unwritten.length})`}
            </button>
            {!example && (
              <>
                <label>
                  Name column
                  <select
                    value={name}
                    onChange={(e) => patch({ name: e.target.value })}
                  >
                    {options}
                  </select>
                </label>
                <label>
                  Phone column
                  <select
                    value={phone}
                    onChange={(e) => patch({ phone: e.target.value })}
                  >
                    {options}
                  </select>
                </label>
                <p>
                  India +91 by default. Include + and country code for other
                  numbers.
                </p>
              </>
            )}
          </section>
          {step < 2 ? (
            <section>
              <h2>
                <Type />
                Personalization
              </h2>
              <p>
                {step
                  ? "Insert a column into your message or PDF name."
                  : "Drag a field onto the PDF or click to add it."}
              </p>
              {keys.map((k) => (
                <button
                  key={k}
                  draggable={!step}
                  onDragStart={(e) => e.dataTransfer.setData("text/plain", k)}
                  className="token wide"
                  onClick={() => {
                    if (!step) return add(k);
                    const key = target.current,
                      t = (key === "message" ? text : fileField).current!,
                      value = key === "message" ? message : filename,
                      start = t.selectionStart ?? value.length,
                      insert = "{{" + k + "}}";
                    patch({
                      [key]:
                        value.slice(0, start) +
                        insert +
                        value.slice(t.selectionEnd ?? start),
                    });
                    requestAnimationFrame(() => {
                      t.focus();
                      t.setSelectionRange(
                        start + insert.length,
                        start + insert.length,
                      );
                    });
                  }}
                >
                  <GripVertical />
                  {k}
                  <Plus />
                </button>
              ))}
            </section>
          ) : (
            <section>
              <h2>
                <ScanLine />
                WhatsApp Web
              </h2>
              <p>
                {status?.linked
                  ? "Linked to " + current.phone
                  : "Link " + current.phone + " by scanning the QR code here."}
              </p>
              <button
                disabled={!status || status.running || busy}
                onClick={() => action("link")}
              >
                {status?.window_open
                  ? "Check linked number"
                  : "Link or check account"}
              </button>
              {status?.window_open && (
                <button
                  className="wide"
                  disabled={busy || status.running}
                  onClick={() => action("close-window")}
                >
                  Close browser
                </button>
              )}
            </section>
          )}
          <footer>
            <ShieldCheck />
            {saved} · {current.label}
          </footer>
        </aside>
        {step < 2 ? (
          <article>
            <div className="bar">
              <span>
                <Eye />
                Preview as
              </span>
              {guest}
            </div>
            <div className="desk">
              <div
                ref={canvas}
                className="page"
                style={{
                  width:
                    "calc(min(100cqw - 48px, (100cqh - 48px) * " +
                    W / H +
                    ") * " +
                    zoom / 100 +
                    ")",
                  aspectRatio: W + "/" + H,
                }}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const key = e.dataTransfer.getData("text/plain"),
                    r = e.currentTarget.getBoundingClientRect();
                  if (!step && keys.includes(key))
                    add(
                      key,
                      ((e.clientX - r.x) * W) / r.width,
                      ((e.clientY - r.y) * H) / r.height,
                    );
                }}
                onPointerDown={() => select("")}
              >
                {image ? (
                  <img
                    src={image}
                    draggable={false}
                    alt="Wedding invitation preview"
                  />
                ) : (
                  <div className="preview-state">
                    {issue ? (
                      <p role="alert">{issue}</p>
                    ) : (
                      <Loading>Rendering preview…</Loading>
                    )}
                  </div>
                )}
                {!step &&
                  boxes
                    .filter((b) => b.page === page)
                    .map((b) => (
                      <div
                        key={b.id}
                        role="button"
                        tabIndex={0}
                        aria-label={b.key + " field"}
                        className={"box " + (selected === b.id ? "chosen" : "")}
                        style={{
                          left: (b.x / W) * 100 + "%",
                          top: (b.y / H) * 100 + "%",
                          width: (b.w / W) * 100 + "%",
                          height: (b.h / H) * 100 + "%",
                          fontSize:
                            (Math.min(b.size, b.h / 1.5) / W) * 100 + "cqw",
                          fontWeight: b.weight ?? 400,
                          fontFamily:
                            b.font === "serif" ? "guestSerif" : "guestSans",
                          color: b.color,
                          textAlign: b.align,
                        }}
                        onPointerDown={(e) => drag(e, b)}
                        onKeyDown={(e) => {
                          select(b.id);
                          if (e.key === "Delete" || e.key === "Backspace")
                            patch({
                              boxes: boxes.filter((f) => f.id !== b.id),
                            });
                          if (e.key.startsWith("Arrow")) {
                            e.preventDefault();
                            change(b.id, {
                              x: clamp(
                                b.x +
                                  Number(e.key === "ArrowRight") -
                                  Number(e.key === "ArrowLeft"),
                                W - b.w,
                              ),
                              y: clamp(
                                b.y +
                                  Number(e.key === "ArrowDown") -
                                  Number(e.key === "ArrowUp"),
                                H - b.h,
                              ),
                            });
                          }
                        }}
                      >
                        <span>{row[b.key] || b.key}</span>
                        {selected === b.id && (
                          <b onPointerDown={(e) => drag(e, b, true)} />
                        )}
                      </div>
                    ))}
              </div>
            </div>
            {tools}
          </article>
        ) : (
          <article className="queue">
            <div className="bar">
              <h2>Recipients</h2>
              <button
                disabled={status?.running || busy}
                onClick={() =>
                  pick(
                    rows
                      .map((_, i) => i)
                      .filter((i) => !reason(i))
                      .slice(0, limit),
                  )
                }
              >
                Select next {limit}
              </button>
              <button onClick={() => pick([])}>Clear</button>
            </div>
            {rows.map((r, i) => (
              <div
                className={"recipient " + (idx === i ? "current" : "")}
                key={i}
              >
                <input
                  aria-label={"Select " + label(i)}
                  type="checkbox"
                  checked={batch.includes(i)}
                  disabled={
                    !!reason(i) ||
                    busy ||
                    status?.running ||
                    (!batch.includes(i) && batch.length >= limit)
                  }
                  onChange={(e) =>
                    pick(
                      e.target.checked
                        ? [...batch, i]
                        : batch.filter((x) => x !== i),
                    )
                  }
                />
                <button onClick={() => choose(i)}>
                  {label(i)}
                  <span>{phones[i] || r[phone]}</span>
                </button>
                <small>{reason(i) || "Ready"}</small>
                {!reason(i) && (
                  <button
                    className="instant"
                    aria-label={
                      "From " +
                      current.label +
                      " (" +
                      current.phone +
                      ")\nSend now to " +
                      label(i)
                    }
                    disabled={
                      busy ||
                      !status ||
                      limit <= 0 ||
                      (status.running
                        ? !Object.hasOwn(status.waiting ?? {}, phones[i]!)
                        : !status?.linked || doc === "sample")
                    }
                    onClick={() => instant(i)}
                  >
                    <Send />
                    Send now
                  </button>
                )}
                {reason(i) === "uncertain" && (
                  <button
                    onClick={() => {
                      const sent = confirm(
                        "Did you verify that the PDF was sent? OK marks sent. Cancel opens retry review.",
                      );
                      if (
                        sent ||
                        confirm(
                          "Only clear this if you checked WhatsApp and confirmed it was NOT sent. Allow another attempt?",
                        )
                      )
                        action("resolve", { phone: phones[i], sent });
                    }}
                  >
                    Resolve
                  </button>
                )}
                {guestActions(i, label(i))}
              </div>
            ))}
          </article>
        )}
        <aside className="right">
          {!step ? (
            <>
              <section>
                <h2>
                  <PenLine />
                  Field settings
                </h2>
                {field ? (
                  <>
                    <label>
                      Data column
                      <select
                        value={field.key}
                        onChange={(e) =>
                          change(field.id, { key: e.target.value })
                        }
                      >
                        {options}
                      </select>
                    </label>
                    <label>
                      Typeface
                      <select
                        value={field.font}
                        onChange={(e) =>
                          change(field.id, { font: e.target.value })
                        }
                      >
                        <option value="serif">Noto Serif Gujarati</option>
                        <option value="sans">Noto Sans Gujarati</option>
                      </select>
                    </label>
                    <label>
                      Font weight
                      <select
                        value={field.weight ?? 400}
                        onChange={(e) =>
                          change(field.id, { weight: Number(e.target.value) })
                        }
                      >
                        {weights.map((text, i) => (
                          <option key={text} value={(i + 1) * 100}>
                            {text} · {(i + 1) * 100}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="row">
                      <label>
                        Size (pt)
                        <input
                          type="number"
                          min={6}
                          max={200}
                          key={field.id}
                          defaultValue={field.size}
                          onBlur={(e) => {
                            const size = clamp(
                              Math.round(+e.target.value),
                              200,
                              6,
                            );
                            change(field.id, { size });
                            e.target.value = String(size);
                          }}
                        />
                      </label>
                      <label>
                        Color
                        <input
                          type="color"
                          value={field.color}
                          onChange={(e) =>
                            change(field.id, { color: e.target.value })
                          }
                        />
                      </label>
                    </div>
                    <label>Alignment</label>
                    <div className="row align">
                      {[AlignLeft, AlignCenter, AlignRight].map((Icon, i) => {
                        const align = (["left", "center", "right"] as const)[i];
                        return (
                          <button
                            key={i}
                            title={align}
                            className={field.align === align ? "active" : ""}
                            onClick={() => change(field.id, { align })}
                          >
                            <Icon />
                          </button>
                        );
                      })}
                    </div>
                    <p>
                      Long names shrink to fit. Check the final layout in
                      Message.
                    </p>
                    <button
                      className="delete"
                      onClick={() =>
                        patch({ boxes: boxes.filter((b) => b.id !== field.id) })
                      }
                    >
                      <Trash2 />
                      Remove field
                    </button>
                  </>
                ) : (
                  <p>Choose a field on the page or add a guest column.</p>
                )}
              </section>
              <section>
                <h2>
                  <Download />
                  Export
                </h2>
                <button
                  className="wide"
                  disabled={busy}
                  onClick={() => download()}
                >
                  Download this PDF
                </button>
                <button
                  className="wide"
                  disabled={busy}
                  onClick={() => download(true)}
                >
                  Download all ({rows.length})
                </button>
              </section>
            </>
          ) : (
            <>
              {step === 1 ? (
                <section>
                  <h2>
                    <MessageCircle />
                    WhatsApp caption
                  </h2>
                  <p>
                    Use Gujarati or English. Click a field to insert a guest
                    detail.
                  </p>
                  <textarea
                    ref={text}
                    value={message}
                    rows={9}
                    maxLength={1000}
                    onFocus={() => (target.current = "message")}
                    onChange={(e) => patch({ message: e.target.value })}
                  />
                  <p>{caption(idx).length} / 1,000 characters</p>
                  <label>
                    PDF name
                    <input
                      ref={fileField}
                      value={filename}
                      maxLength={100}
                      onFocus={() => (target.current = "filename")}
                      onChange={(e) => patch({ filename: e.target.value })}
                    />
                  </label>
                  <p>Guests see: {pdfName(idx)}</p>
                </section>
              ) : (
                <section>
                  <h2>
                    <Send />
                    Send queue
                  </h2>
                  <p>
                    {status?.note || "Server unavailable"}
                    {status?.next
                      ? " · " +
                        new Date(status.next * 1000).toLocaleTimeString()
                      : ""}
                  </p>
                  <p>
                    {status?.today || 0} of 25 attempts today · 8–10 min apart
                    in batches
                  </p>
                  {status?.running ? (
                    <button disabled={busy} onClick={() => action("stop")}>
                      Stop queue
                    </button>
                  ) : (
                    <button
                      className="primary wide"
                      disabled={
                        !status ||
                        !status.linked ||
                        !batch.length ||
                        busy ||
                        example ||
                        doc === "sample" ||
                        batch.some((i) => reason(i))
                      }
                      onClick={() => modal.current?.showModal()}
                    >
                      Review {batch.length} selected
                    </button>
                  )}
                  {todo.length > 0 && <p>To send: {todo.join(", ")}.</p>}
                  {doc !== "sample" && !boxes.length && (
                    <p>
                      This PDF has no fields, so every guest gets the same
                      pages. Add names in Design if you want them.
                    </p>
                  )}
                </section>
              )}
              <section>
                <h2>{label(idx)}</h2>
                <p>{phones[idx]}</p>
                <div className="bubble">
                  <button disabled={busy} onClick={() => download()}>
                    <FileText />
                    {pdfName(idx)}
                    <Download />
                  </button>
                  {caption(idx)}
                </div>
              </section>
            </>
          )}
        </aside>
      </main>
      {editing !== undefined && (
        <GuestForm
          guest={editing === "new" ? undefined : rows[editing]}
          room={2000 - (example ? 0 : rows.length)}
          check={checkGuests}
          save={saveGuests}
          close={() => edit(undefined)}
          {...{ keys, name, phone }}
        />
      )}
      {incoming && (
        <ImportChoice
          incoming={incoming}
          current={rows.length}
          append={() => {
            choose(rows.length);
            pick([]);
            patch({ rows: incoming.merged });
            receive(undefined);
          }}
          replace={() => {
            replaceGuests(incoming.data);
            receive(undefined);
          }}
          close={() => receive(undefined)}
        />
      )}
      {spelling && (
        <GujaratiForm
          names={unwritten}
          known={draft.spellings ?? {}}
          convert={(names) => api("gujarati", names)}
          save={saveNames}
          close={() => spell(false)}
        />
      )}
      <dialog ref={modal}>
        <h2>Send {batch.length} invitations?</h2>
        <p>
          Sending from {current.label} ({current.phone}). WhatsApp may ban
          accounts for automation. Stopping cannot recall a send already in
          progress.
        </p>
        {batch.map((i) => (
          <div key={i} className="proof">
            <strong>
              {label(i)} · {phones[i]}
            </strong>
            <p>{pdfName(i)}</p>
            <p>{caption(i)}</p>
          </div>
        ))}
        {notice && <p role="alert">{notice}</p>}
        <div className="row">
          <button disabled={busy} onClick={() => modal.current?.close()}>
            Cancel
          </button>
          <button
            className="primary"
            disabled={busy || status?.running}
            onClick={() =>
              action("start", {
                ...design,
                rows: batch.map((i) => rows[i]),
                message,
                filename,
                phone,
                approved: true,
              })
            }
          >
            {pending ? <Loading>{pending}</Loading> : "Approve & send"}
          </button>
        </div>
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<Account />);
