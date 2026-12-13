// CS 623 ACID demo: front end. Plain JavaScript, no build step.

const $ = (sel) => document.querySelector(sel);
const NUMERIC = new Set(["price", "volume", "quantity"]);
const KEY_COLUMNS = { product: 1, depot: 1, stock: 2 };
const LANE_COLORS = { A: "var(--lane-a)", B: "var(--lane-b)", C: "var(--lane-c)" };

const state = {
  meta: null,
  run: null,        // { kind: "tx" | "demo", key, result }
  view: "after",
  animToken: 0,
  presenting: localStorage.getItem("presenting") === "1",
  groups: [],       // presenter mode: the run's events split at each step
  revealed: 0,      // presenter mode: how many groups are on screen
};

// ---------------------------------------------------------------- helpers

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`);
  return body;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function toast(message, isError = false) {
  const t = $("#toast");
  t.textContent = message;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), isError ? 6000 : 2200);
}

const collator = new Intl.Collator(undefined, { numeric: true });

function escapeHtml(s) {
  return s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
}

// Tiny Python/SQL highlighter: comments, strings, keywords.
function highlight(src) {
  const re = /(#[^\n]*|--[^\n]*)|("""[\s\S]*?"""|f?"(?:\\.|[^"\\\n])*"|f?'(?:\\.|[^'\\\n])*')|\b(def|return|if|elif|else|for|in|try|except|finally|raise|with|as|import|from|lambda|not|and|or|None|True|False|pass|CREATE|TABLE|PRIMARY|KEY|FOREIGN|REFERENCES|ON|DELETE|UPDATE|CASCADE|INSERT|INTO|VALUES|DROP|IF|EXISTS|NOT|NULL|CHECK|CONSTRAINT)\b/g;
  let out = "", last = 0, m;
  while ((m = re.exec(src))) {
    out += escapeHtml(src.slice(last, m.index));
    const cls = m[1] ? "c" : m[2] ? "s" : "k";
    out += `<span class="${cls}">${escapeHtml(m[0])}</span>`;
    last = re.lastIndex;
  }
  return out + escapeHtml(src.slice(last));
}

function codeBlock(src) {
  const pre = el("pre", { class: "code" });
  pre.innerHTML = highlight(src.trimEnd());
  return pre;
}

// ---------------------------------------------------------------- sidebar

function renderSidebar() {
  const txList = $("#tx-list");
  txList.replaceChildren(...state.meta.transactions.map((t) =>
    el("button", { class: "nav-item", "data-run": `tx:${t.key}`, onclick: () => runTransaction(t.key) },
      el("span", { class: "nav-badge" }, t.key),
      el("span", { class: "nav-text" }, el("strong", {}, t.title), el("small", {}, t.description)),
    )));

  const demoList = $("#demo-list");
  demoList.replaceChildren(...state.meta.demos.map((d) =>
    el("button", { class: "nav-item demo", "data-run": `demo:${d.key}`, onclick: () => runDemo(d.key) },
      el("span", { class: "nav-badge" }, d.letter),
      el("span", { class: "nav-text" }, el("strong", {}, d.title), el("small", {}, d.description)),
    )));
}

function setActive(runId) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
  const target = runId ? document.querySelector(`[data-run="${runId}"]`) : $("#overview-btn");
  target?.classList.add("active");
}

function setBusy(runId) {
  document.querySelectorAll(".nav-item, #reset-btn").forEach((b) => (b.disabled = !!runId));
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("running"));
  if (runId) document.querySelector(`[data-run="${runId}"]`)?.classList.add("running");
}

// ---------------------------------------------------------------- tables

function diffTable(before, after) {
  const key = (r) => JSON.stringify(r);
  const beforeKeys = new Set(before.rows.map(key));
  const afterKeys = new Set(after.rows.map(key));
  return {
    added: new Set(after.rows.filter((r) => !beforeKeys.has(key(r))).map(key)),
    removed: before.rows.filter((r) => !afterKeys.has(key(r))),
  };
}

function renderTables(before, after, view = "after") {
  const container = $("#tables");
  const cards = [];
  for (const name of ["product", "depot", "stock"]) {
    const shown = view === "before" && before ? before[name] : after[name];
    const diff = before ? diffTable(before[name], after[name]) : null;
    const k = KEY_COLUMNS[name];

    let rows = shown.rows.map((r) => ({ cells: r, kind: "" }));
    if (diff && view === "after") {
      rows.forEach((r) => { if (diff.added.has(JSON.stringify(r.cells))) r.kind = "added"; });
      rows = rows.concat(diff.removed.map((r) => ({ cells: r, kind: "removed" })));
      rows.sort((a, b) => {
        for (let i = 0; i < k; i++) {
          const c = collator.compare(a.cells[i], b.cells[i]);
          if (c) return c;
        }
        return a.kind === "removed" ? -1 : 1; // removed version above its replacement
      });
    } else {
      rows.sort((a, b) => collator.compare(a.cells.slice(0, k).join(" "), b.cells.slice(0, k).join(" ")));
    }

    const counts = el("span", { class: "diff-counts" });
    if (diff && view === "after" && (diff.added.size || diff.removed.length)) {
      if (diff.added.size) counts.append(el("span", { class: "plus" }, `+${diff.added.size}`));
      if (diff.removed.length) counts.append(el("span", { class: "minus" }, `−${diff.removed.length}`));
    }
    counts.append(el("span", { class: "rows" }, `${shown.rows.length} rows`));

    const head = el("tr", {}, shown.columns.map((c) => el("th", { class: NUMERIC.has(c) ? "num" : "" }, c)));
    const body = rows.length
      ? rows.map((r) => el("tr", { class: r.kind + (r.kind ? " flash" : "") },
          r.cells.map((v, i) => el("td", { class: NUMERIC.has(shown.columns[i]) ? "num" : "" }, v))))
      : [el("tr", { class: "empty-row" }, el("td", { colspan: shown.columns.length }, "no rows"))];

    cards.push(el("div", { class: "table-card" },
      el("div", { class: "table-title" }, el("h3", {}, name[0].toUpperCase() + name.slice(1)), counts),
      el("table", {}, el("thead", {}, head), el("tbody", {}, body)),
    ));
  }
  container.replaceChildren(...cards);
}

// ---------------------------------------------------------------- log

function renderEvent(e, sessions) {
  if (e.kind === "step") {
    return el("div", { class: "ev full ev-step" }, el("span", { class: "step-no" }, `${e.stepNo}`), e.text);
  }
  if (e.kind === "check") {
    return el("div", { class: `ev full ev-check ${e.ok ? "ok" : "fail"}` },
      el("span", { class: "mark" }, e.ok ? "✓" : "✗"), e.text);
  }

  const lane = Math.max(0, sessions.indexOf(e.session));
  const style = `grid-column:${lane + 1};--lane:${LANE_COLORS[e.session] || "var(--lane-a)"}`;
  const tag = sessions.length > 1 ? el("span", { class: "session-tag" }, e.session) : null;
  let content;

  switch (e.kind) {
    case "begin":
      content = [el("span", { class: "kw begin" }, "BEGIN"),
        el("span", { class: "ev-meta" }, `txid ${e.txid} · ${e.text.split("·")[2].trim()}${e.attempt > 1 ? ` · attempt ${e.attempt}` : ""}`)];
      break;
    case "sql":
      content = [el("code", {}, e.text),
        e.rowcount == null
          ? el("span", { class: "rowcount failed" }, "failed")
          : e.result != null
            ? el("span", { class: "rowcount result" }, `→ ${e.result}`)
            : el("span", { class: "rowcount" }, `${e.rowcount} row${e.rowcount === 1 ? "" : "s"}`)];
      break;
    case "note":
      content = [el("span", { class: "ev-note" }, `↳ ${e.text}`)];
      break;
    case "commit":
      content = [el("span", { class: "kw commit" }, "COMMIT"), el("span", { class: "ev-meta" }, "changes are permanent")];
      break;
    case "rollback":
      content = [el("span", { class: "kw rollback" }, "ROLLBACK"),
        el("span", { class: "ev-reason" }, e.text.replace(/^ROLLBACK · /, "")),
        e.will_retry ? el("span", { class: "kw retry" }, "RETRYING") : null];
      break;
    default:
      content = [e.text];
  }
  return el("div", { class: `ev ev-tx ev-${e.kind}`, style }, tag, content);
}

// Render `events`; the first `animateFrom` appear at once, the rest one by one.
function renderLog(events, animateFrom = 0) {
  const panel = $("#log-panel");
  const token = ++state.animToken;
  const sessions = [...new Set(events.map((e) => e.session).filter(Boolean))].sort();

  const grid = el("div", { class: "lanes", style: `grid-template-columns:repeat(${Math.max(1, sessions.length)}, minmax(0,1fr))` });
  if (sessions.length > 1) {
    sessions.forEach((s, i) => grid.append(el("div", {
      class: "lane-head", style: `grid-column:${i + 1};color:${LANE_COLORS[s]};border-color:${LANE_COLORS[s]}`,
    }, `Session ${s}`)));
  }
  panel.replaceChildren(grid);

  let stepNo = 0;
  const nodes = events.map((e) => renderEvent(e.kind === "step" ? { ...e, stepNo: ++stepNo } : e, sessions));
  nodes.forEach((node, i) => {
    if (i < animateFrom) { grid.append(node); return; }
    setTimeout(() => {
      if (token !== state.animToken) return;
      grid.append(node);
      if (state.presenting && i === nodes.length - 1) node.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }, (i - animateFrom) * 70);
  });
}

// ---------------------------------------------------------------- presenter mode

function groupsOf(events) {
  const groups = [];
  for (const e of events) {
    if (e.kind === "step" || !groups.length) groups.push([]);
    groups[groups.length - 1].push(e);
  }
  return groups;
}

function setView(view) {
  state.view = view;
  document.querySelectorAll("#view-seg button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const { before, after } = state.run.result;
  renderTables(before, after, view);
}

function setStatus(result, done) {
  const status = $("#result-status");
  if (!done) {
    status.textContent = "replay";
    status.className = "status replay";
    $("#result-summary").textContent =
      "Replaying the real run one step at a time. The tables show the data before the run until the last step.";
    return;
  }
  status.textContent = result.status === "demo" ? "demo complete" : result.status;
  status.className = "status " + result.status.replace(" ", "-");
  $("#result-summary").textContent = result.summary;
}

// Draw the current presenter step: log up to `revealed`, tables before/after.
function renderStage(animate = true) {
  const { result } = state.run;
  const groups = state.groups;
  const n = state.revealed;
  const done = n >= groups.length;

  if (n === 0) {
    state.animToken++;
    $("#log-panel").replaceChildren(el("div", { class: "log-empty" },
      "Press ", el("kbd", {}, "Space"), " to step through the run"));
  } else {
    const visible = groups.slice(0, n).flat();
    renderLog(visible, animate ? groups.slice(0, n - 1).flat().length : visible.length);
  }
  if (state.view !== (done ? "after" : "before")) setView(done ? "after" : "before");
  setStatus(result, done);

  $("#stage-count").textContent = done
    ? `Done · ${groups.length} step${groups.length === 1 ? "" : "s"}`
    : `Step ${n} of ${groups.length}`;
  $("#stage-prev").disabled = n === 0;
  $("#stage-next").disabled = done;
  $("#stage-all").disabled = done;
}

function stepTo(n, animate = true) {
  if (!state.run || !state.presenting) return;
  const clamped = Math.max(0, Math.min(n, state.groups.length));
  if (clamped === state.revealed) return;
  // Only a single step forward animates; jumps and going back redraw at once.
  const oneForward = clamped === state.revealed + 1;
  state.revealed = clamped;
  selectTab("log");
  renderStage(animate && oneForward);
}

function updateStageBar() {
  $("#stage-bar").hidden = !(state.presenting && state.run);
}

function setPresenting(on) {
  state.presenting = on;
  localStorage.setItem("presenting", on ? "1" : "0");
  document.body.classList.toggle("presenting", on);
  $("#present-btn").setAttribute("aria-pressed", String(on));
  if (state.run) {
    if (on) {
      state.revealed = 0;
      renderStage();
    } else {
      setView("after");
      setStatus(state.run.result, true);
      renderLog(state.run.result.events, state.run.result.events.length);
    }
  }
  updateStageBar();
}

function renderCode() {
  const panel = $("#code-panel");
  const { kind, key } = state.run;
  const parts = [];
  if (kind === "tx") {
    const t = state.meta.transactions.find((x) => x.key === key);
    parts.push(el("p", { class: "code-caption" }, "Transaction ", key, " runs ", el("code", {}, t.call),
      " inside ", el("code", {}, "run_transaction()"), "."));
    parts.push(codeBlock(t.source));
  } else {
    const d = state.meta.demos.find((x) => x.key === key);
    parts.push(el("p", { class: "code-caption" }, "demos.py: the ", d.title.toLowerCase(), " demo"));
    parts.push(codeBlock(d.source));
  }
  parts.push(el("details", {}, el("summary", {}, "run_transaction(): BEGIN, COMMIT, ROLLBACK and retry (db.py)"),
    codeBlock(state.meta.engine_source)));
  panel.replaceChildren(...parts);
}

// ---------------------------------------------------------------- views

function showOverview(tables) {
  state.run = null;
  updateStageBar();
  state.animToken++;
  setActive(null);
  $("#overview-view").hidden = false;
  $("#engine-view").hidden = false;
  $("#result-view").hidden = true;
  $("#log-card").hidden = true;
  renderTables(null, tables);
}

function showResult(kind, key, result) {
  state.run = { kind, key, result };
  state.view = "after";
  setActive(`${kind}:${key}`);
  $("#overview-view").hidden = true;
  $("#engine-view").hidden = true;
  $("#result-view").hidden = false;
  $("#log-card").hidden = false;

  $("#result-kicker").textContent = kind === "tx" ? "Assignment transaction" : "ACID demo";
  $("#result-title").textContent = result.title;
  renderCode();
  selectTab("log");
  document.activeElement?.blur(); // so Space can't re-click the button just pressed

  if (state.presenting) {
    state.groups = groupsOf(result.events);
    state.revealed = 0;
    state.view = null;
    renderStage();
  } else {
    setView("after");
    setStatus(result, true);
    renderLog(result.events);
  }
  updateStageBar();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function selectTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  $("#log-panel").hidden = name !== "log";
  $("#code-panel").hidden = name !== "code";
  $("#replay-btn").hidden = name !== "log";
}

// ---------------------------------------------------------------- actions

async function runTransaction(key) {
  const runId = `tx:${key}`;
  setBusy(runId);
  try {
    const result = await api(`/api/transactions/${key}`, {
      method: "POST",
      body: JSON.stringify({ reset_first: $("#reset-first").checked }),
    });
    showResult("tx", key, result);
  } catch (err) {
    toast(err.message, true);
  } finally {
    setBusy(null);
  }
}

async function runDemo(key) {
  setBusy(`demo:${key}`);
  try {
    showResult("demo", key, await api(`/api/demos/${key}`, { method: "POST" }));
  } catch (err) {
    toast(err.message, true);
  } finally {
    setBusy(null);
  }
}

async function resetData() {
  setBusy("reset");
  try {
    showOverview(await api("/api/reset", { method: "POST" }));
    toast("Tables reset to the initial data");
  } catch (err) {
    toast(err.message, true);
  } finally {
    setBusy(null);
  }
}

// ---------------------------------------------------------------- keyboard

const DEMO_KEYS = { a: "atomicity", c: "consistency", i: "isolation", d: "durability" };

function onKey(ev) {
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  if (document.querySelector("dialog[open]")) return; // Esc closes dialogs natively
  const key = ev.key.length === 1 ? ev.key.toLowerCase() : ev.key;
  const busy = $("#reset-btn").disabled;
  let handled = true;

  if (/^[1-6]$/.test(key)) { if (!busy) runTransaction(key); }
  else if (key in DEMO_KEYS) { if (!busy) runDemo(DEMO_KEYS[key]); }
  else if (key === "o") $("#overview-btn").click();
  else if (key === "r") { if (!busy) resetData(); }
  else if (key === "p") setPresenting(!state.presenting);
  else if (key === "k") { if (state.run) selectTab($("#log-panel").hidden ? "log" : "code"); }
  else if (key === "?") $("#shortcuts-dialog").showModal();
  else if ((key === " " || key === "ArrowRight") && state.presenting && state.run) stepTo(state.revealed + 1);
  else if (key === "ArrowLeft" && state.presenting && state.run) stepTo(state.revealed - 1);
  else if (key === "e" && state.presenting && state.run) stepTo(state.groups.length, false);
  else handled = false;

  if (handled) { ev.preventDefault(); document.activeElement?.blur(); }
}

// ---------------------------------------------------------------- start

async function init() {
  $("#overview-btn").addEventListener("click", async () => {
    try { showOverview(await api("/api/tables")); } catch (err) { toast(err.message, true); }
  });
  $("#reset-btn").addEventListener("click", resetData);
  $("#replay-btn").addEventListener("click", () => {
    if (!state.run) return;
    if (state.presenting) { state.revealed = 0; renderStage(); }
    else renderLog(state.run.result.events);
  });
  $("#present-btn").addEventListener("click", (ev) => { ev.currentTarget.blur(); setPresenting(!state.presenting); });
  $("#stage-next").addEventListener("click", () => stepTo(state.revealed + 1));
  $("#stage-prev").addEventListener("click", () => stepTo(state.revealed - 1));
  $("#stage-all").addEventListener("click", () => stepTo(state.groups.length, false));
  $("#shortcuts-btn").addEventListener("click", () => $("#shortcuts-dialog").showModal());
  $("#close-shortcuts").addEventListener("click", () => $("#shortcuts-dialog").close());
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", (ev) => { if (ev.key === " " && state.presenting && state.run) ev.preventDefault(); });
  setPresenting(state.presenting);
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => selectTab(t.dataset.tab)));
  document.querySelectorAll("#view-seg button").forEach((b) => b.addEventListener("click", () => {
    if (state.run) setView(b.dataset.view);
  }));
  $("#show-schema").addEventListener("click", () => $("#schema-dialog").showModal());
  $("#close-schema").addEventListener("click", () => $("#schema-dialog").close());

  const pill = $("#db-pill");
  try {
    const [meta, tables] = await Promise.all([api("/api/meta"), api("/api/tables")]);
    state.meta = meta;
    pill.classList.add("ok");
    $("#db-label").textContent = `PostgreSQL ${meta.server_version} · ${meta.database} · ${meta.isolation.toUpperCase()}`;
    $("#engine-code").innerHTML = highlight(meta.engine_source.trimEnd());
    $("#schema-code").innerHTML = highlight(meta.schema_sql.trimEnd());
    renderSidebar();
    showOverview(tables);
  } catch (err) {
    pill.classList.add("down");
    $("#db-label").textContent = "Database unreachable";
    toast(err.message, true);
  }
}

init();
