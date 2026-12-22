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
  running: boolean;
  note: string;
  next: number;
  history: Row;
  today: number;
};
const clamp = (x: number, max: number, min = 0) =>
  Math.max(min, Math.min(x, max));
async function api(path: string, data?: unknown) {
  const file = data instanceof File;
  const r = await fetch(
    "/api/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "x-inviter": "1",
            "content-type": file
              ? "application/octet-stream"
              : "application/json",
          },
          body: file ? data : JSON.stringify(data),
        },
  );
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : "Check file size, field positions and input values.",
    );
  }
  return path.startsWith("render") ? r.blob() : r.json();
}
function App() {
  const [draft, set] = useState<Draft>(
    () => JSON.parse(localStorage.getItem("draft") || "null") || sample,
  );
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
    [busy, wait] = useState(false),
    [batch, pick] = useState<number[]>([]);
  const pdf = useRef<HTMLInputElement>(null),
    list = useRef<HTMLInputElement>(null),
    canvas = useRef<HTMLDivElement>(null),
    text = useRef<HTMLTextAreaElement>(null),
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
  const caption = (i: number) =>
    message.replace(/{{([^{}]+)}}/g, (_, key) => rows[i][key] || "⚠ " + key);
  const design = { doc, boxes, rows: [row] };
  useEffect(() => {
    try {
      localStorage.setItem("draft", JSON.stringify(draft));
    } catch {
      warn("Browser storage full. Changes are not saved.");
    }
  }, [draft]);
  useEffect(() => {
    let active = true;
    const refresh = () =>
      api("status")
        .then((s) => active && update(s))
        .catch(() => active && update(undefined));
    refresh();
    const id = setInterval(refresh, 2500);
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
  async function run(fn: () => Promise<void>) {
    wait(true);
    warn("");
    try {
      await fn();
    } catch (e) {
      warn(String(e instanceof Error ? e.message : e));
    } finally {
      wait(false);
    }
  }
  function upload(file: File | undefined, isPDF: boolean) {
    if (!file) return;
    run(async () => {
      if (isPDF) {
        const result = await api("upload", file);
        patch({ ...result, title: file.name, boxes: [] });
        select("");
        go(0);
        scale(100);
      } else {
        const data: Row[] = await api(
          "import?excel=" + /\.xlsx$/i.test(file.name),
          file,
        );
        const cols = Object.keys(data[0]),
          p =
            cols.find((x) => /phone|mobile|whatsapp|ફોન/i.test(x)) ||
            cols[1] ||
            cols[0],
          n = cols.find((x) => /name|નામ/i.test(x)) || cols[0];
        choose(0);
        patch({
          rows: data,
          example: false,
          phone: p,
          name: n,
          boxes: boxes
            .map((b) => (b.key === name ? { ...b, key: n } : b))
            .filter((b) => cols.includes(b.key)),
          message: message.replaceAll(
            "{{" + name + "}}",
            () => "{{" + n + "}}",
          ),
        });
      }
      tab(0);
    });
  }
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
    run(async () => {
      const blob = await api("render", { ...design, rows: all ? rows : [row] });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download =
        all && rows.length > 1
          ? "Invitations.zip"
          : "Invitation-" + (idx + 1) + ".pdf";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    });
  }
  function action(path: string, data: unknown = {}) {
    run(async () => {
      update(await api(path, data));
      if (path === "start") {
        pick([]);
        modal.current?.close();
      }
    });
  }
  const limit = 15 - (status?.today || 0);
  function reason(i: number) {
    const p = phones[i];
    if (example) return "Sample";
    if (!p) return "Invalid phone";
    if (phones.indexOf(p) !== i) return "Duplicate";
    const state = status?.history[p];
    if (state && state !== "cleared") return state;
    if (
      !rows[i][name] ||
      boxes.some((b) => !rows[i][b.key]) ||
      Array.from(message.matchAll(/{{([^{}]+)}}/g)).some(
        (m) => !Object.hasOwn(rows[i], m[1]) || !rows[i][m[1]],
      )
    )
      return "Missing data";
    return "";
  }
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
      {notice && (
        <div className="alert" role="alert">
          {notice}
          <button onClick={() => warn("")}>
            <X />
          </button>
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
                  " imported · " +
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
                  ? "Insert a column into your message."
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
                    const t = text.current!,
                      start = t.selectionStart,
                      insert = "{{" + k + "}}";
                    patch({
                      message:
                        message.slice(0, start) +
                        insert +
                        message.slice(t.selectionEnd),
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
                Link your phone in the browser window. Leave it untouched while
                sending.
              </p>
              <button
                disabled={!status || status.running || busy}
                onClick={() => action("link")}
              >
                Link or check account
              </button>
            </section>
          )}
          <footer>
            <ShieldCheck />
            Saved on this device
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
                  <p>{issue || "Rendering…"}</p>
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
                    onChange={(e) => patch({ message: e.target.value })}
                  />
                  <p>{caption(idx).length} / 1,000 characters</p>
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
                    {status?.today || 0} of 15 attempts today · 5–8 min apart
                  </p>
                  {status?.running ? (
                    <button onClick={() => action("stop")}>Stop queue</button>
                  ) : (
                    <button
                      className="primary wide"
                      disabled={
                        !status ||
                        !boxes.length ||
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
                  {(example || doc === "sample" || !boxes.length) && (
                    <p>
                      Upload your PDF and guest list and add a field to enable
                      sending.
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
                    Invitation.pdf
                    <Download />
                  </button>
                  {caption(idx)}
                </div>
              </section>
            </>
          )}
        </aside>
      </main>
      <dialog ref={modal}>
        <h2>Send {batch.length} invitations?</h2>
        <p>
          WhatsApp may ban accounts for automation. Keep this Mac awake and
          leave the linked browser untouched. Stopping cannot recall a send
          already in progress.
        </p>
        {batch.map((i) => (
          <div key={i} className="proof">
            <strong>
              {label(i)} · {phones[i]}
            </strong>
            <p>{caption(i)}</p>
          </div>
        ))}
        {notice && <p role="alert">{notice}</p>}
        <div className="row">
          <button onClick={() => modal.current?.close()}>Cancel</button>
          <button
            className="primary"
            disabled={busy || status?.running}
            onClick={() =>
              action("start", {
                ...design,
                rows: batch.map((i) => rows[i]),
                message,
                phone,
                approved: true,
              })
            }
          >
            Approve & send
          </button>
        </div>
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
