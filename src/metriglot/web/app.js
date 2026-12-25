// Metriglot model builder. Plain JavaScript, no build step.
// `doc` is the draft being edited. Every change is validated by the server before it is kept.

const STEPS = ["tables", "relationships", "measures", "check", "publish"];
const USES = ["ask", "connect", "log"];
const TIME = ["date", "timestamp", "timestamptz"];
const NUMERIC = ["integer", "number"];
const AGGS = ["sum", "count", "count_distinct", "avg", "min", "max"];
const BINARY = /^\s*\[(\w+)\]\s*([-+*/])\s*\[(\w+)\]\s*$/;

let messages = {};
let lang = "en";
let server = null; // last /api/state
let doc = null; // { model, checks }
let ui = { table: 0, measure: null, by: "", textLang: null, ack: false, adding: false, asText: false };
let saveState = "";
let chat = []; // { role, parts: [{ text } | { query }], error, note, busy }
let asking = null; // AbortController while an answer is being written
let keys = null; // access keys, for administrators
let newKey = null; // shown once after it is created
let log = null;
let checkResult = null; // { results, access }
const money = new Map(); // measure id -> its currency settings from before it became a count
const cache = new Map(); // server answers that depend only on the model

// --- helpers ------------------------------------------------------------------------------

const $ = (selector) => document.querySelector(selector);
const clone = (value) => structuredClone(value);

function memory(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(`metriglot-${key}`);
    if (value === null) localStorage.removeItem(`metriglot-${key}`);
    else localStorage.setItem(`metriglot-${key}`, value);
  } catch {
    // Storage may be unavailable. The page works without it.
  }
  return null;
}

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (["value", "checked", "disabled", "selected"].includes(key)) el[key] = value;
    else if (key === "style") Object.assign(el.style, value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(5).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

function match(requested, available) {
  const want = (requested || "en").toLowerCase();
  const by = (test) => available.find((x) => test(x.toLowerCase()));
  const base = want.split("-")[0];
  return by((x) => x === want) || by((x) => x === base) || by((x) => x.split("-")[0] === base) || "en";
}

function t(key, params = {}) {
  const text = messages[lang]?.[key] ?? messages.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (all, name) => params[name] ?? all);
}

// Fill a sentence with elements. Word order comes from the translation.
function sentence(key, parts) {
  return t(key)
    .split(/(\{\w+\})/)
    .filter((x) => x.trim())
    .map((x) => (x[0] === "{" ? parts[x.slice(1, -1)] : h("span", {}, x.trim())));
}

const languageName = (code) => {
  try {
    return new Intl.DisplayNames([lang], { type: "language" }).of(code);
  } catch {
    return code;
  }
};

const label = (item) => {
  const texts = item.label || {};
  const found = Object.keys(texts).length ? texts[match(lang, Object.keys(texts))] : null;
  return found || texts[doc.model.default_locale || "en"] || Object.values(texts)[0] || item.id;
};

function toast(text, good = false) {
  const el = $("#toast");
  el.textContent = text;
  el.className = good ? "good" : "";
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (el.hidden = true), 7000);
}

async function api(path, body) {
  const options = { headers: { "Accept-Language": lang } };
  if (body) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(`api/${path}`, options);
  const data = await response.json().catch(() => ({ error: { message: response.statusText } }));
  if (!response.ok) throw Object.assign(new Error(data.error.message), { code: data.error.code });
  return data;
}

function cached(path, body) {
  const key = JSON.stringify([lang, path, body]);
  if (!cache.has(key)) {
    if (cache.size > 100) cache.clear();
    const promise = api(path, body);
    promise.catch(() => cache.delete(key));
    cache.set(key, promise);
  }
  return cache.get(key);
}

// --- model lookups --------------------------------------------------------------------------

const tables = () => doc.model.tables;
const relationships = () => doc.model.relationships || [];
const measures = () => doc.model.measures;
const getTable = (id, model = doc.model) => model.tables.find((x) => x.id === id);
const getMeasure = (id, model = doc.model) => model.measures.find((x) => x.id === id);
const inCatalog = (x) =>
  server.catalog.find((c) => c.table === x.table && c.schema === (x.schema || "public"));
const fieldType = (d) => d.type || "string";

function getField(ref) {
  const [table, id] = ref.split(".");
  return getTable(table)?.dimensions?.find((d) => d.id === id);
}

function columnLabel(table, column) {
  const d = (table.dimensions || []).find((x) => x.column === column);
  return d ? label(d) : column;
}

function reachable(tableId) {
  const seen = new Set([tableId]);
  for (const id of seen) for (const r of relationships()) if (r.table === id) seen.add(r.to);
  return seen;
}

function baseMeasures(id) {
  const m = getMeasure(id);
  if (!m.formula) return [m];
  const refs = [...m.formula.matchAll(/\[(\w+)\]/g)].map((x) => x[1]);
  return [...new Set(refs.flatMap(baseMeasures))];
}

function fieldsFor(tableIds, test = () => true) {
  const sets = tableIds.map(reachable);
  return tables()
    .filter((x) => sets.every((s) => s.has(x.id)))
    .flatMap((x) =>
      (x.dimensions || [])
        .filter(test)
        .map((d) => ({ ref: `${x.id}.${d.id}`, name: `${label(x)} › ${label(d)}`, d })),
    );
}

const groupable = (d) => !["timestamp", "timestamptz"].includes(fieldType(d));

function textLanguages() {
  const found = new Set([lang, doc.model.default_locale || "en"]);
  for (const x of [...tables(), ...measures(), ...tables().flatMap((y) => y.dimensions || [])])
    for (const code of Object.keys(x.label || {})) found.add(code);
  return [...found];
}

function unique(base, taken) {
  let id = base;
  for (let n = 2; taken.includes(id); n++) id = `${base}_${n}`;
  return id;
}

const listNames = (items) => new Intl.ListFormat(lang).format(items.map(label));

// --- formatting ------------------------------------------------------------------------------

function format(value, info, row = {}) {
  if (value === null || value === undefined) return "–";
  if (typeof value !== "number") return String(value);
  const code = info.currency || row[info.currency_field];
  if (info.format === "percent")
    return new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 1 }).format(value);
  if (info.format === "currency" && /^[A-Z]{3}$/.test(code || ""))
    return new Intl.NumberFormat(lang, {
      style: "currency",
      currency: code,
      trailingZeroDisplay: "stripIfInteger",
    }).format(value);
  return new Intl.NumberFormat(lang, { maximumFractionDigits: 2 }).format(value);
}

function formatKey(value, column) {
  if (value === null) return t("empty_value");
  if (value === true || value === false) return t(value ? "yes" : "no");
  if (column.grain) {
    const [y, m, d] = value.split("-").map(Number);
    if (column.grain === "quarter") return `${y} Q${Math.ceil(m / 3)}`;
    const options = { year: "numeric", timeZone: "UTC" };
    if (column.grain !== "year") options.month = "long";
    if (["day", "week"].includes(column.grain)) options.day = "numeric";
    return new Intl.DateTimeFormat(lang, options).format(Date.UTC(y, m - 1, d));
  }
  return String(value);
}

// --- changing the draft -------------------------------------------------------------------------

let queue = Promise.resolve();

// Apply a change to a copy, let the server validate it, and keep it only if it is valid.
function commit(change) {
  queue = queue.then(async () => {
    const next = clone(doc);
    try {
      change(next.model, next);
      next.model = (await api("validate", next)).model;
      doc = next;
      save();
      refreshChecks();
      return true;
    } catch (e) {
      toast(e.message);
      return false;
    } finally {
      render();
    }
  });
  return queue;
}

function save() {
  if (server.admin && server.can_store) {
    saveState = "saving";
    clearTimeout(save.timer);
    save.timer = setTimeout(async () => {
      try {
        await api("draft", doc);
        saveState = "draft_saved";
      } catch (e) {
        saveState = "save_failed";
        toast(e.message);
      }
      render();
    }, 600);
  } else {
    memory("draft", JSON.stringify({ version: server.versions[0].version, doc }));
  }
}

async function refreshChecks() {
  const mine = (refreshChecks.turn = (refreshChecks.turn || 0) + 1);
  try {
    const result = await cached("check", doc);
    if (mine !== refreshChecks.turn) return;
    checkResult = result;
  } catch (e) {
    if (mine !== refreshChecks.turn) return;
    checkResult = { results: [], access: [], error: e.message };
  }
  render();
}

const mismatches = () =>
  (checkResult?.results || []).filter((r) => r.error || r.status === "differs").length;

// --- small components -------------------------------------------------------------------------------

function select(id, value, options, onchange, aria) {
  return h(
    "select",
    { id, "aria-label": aria, onchange: (e) => onchange(e.target.value) },
    options.map(([v, text]) => h("option", { value: v, selected: v === value }, text)),
  );
}

function text(id, value, onchange, aria, type = "text", extra = {}) {
  const props = { id, type, value: value ?? "", "aria-label": aria, autocomplete: "off" };
  return h("input", { ...props, ...extra, onchange: (e) => onchange(e.target.value.trim()) });
}

const field = (name, control) => h("label", { class: "field" }, name, control);
const chip = (kind, content) => h("span", { class: `chip ${kind}` }, content);

function grid(headers, rows, minWidth) {
  return h(
    "div",
    { class: "scroll" },
    h(
      "table",
      { style: { minWidth: `${minWidth}px` } },
      h("thead", {}, h("tr", {}, headers.map((x) => h("th", { scope: "col" }, x)))),
      h("tbody", {}, rows),
    ),
  );
}

// Update an element once the server has answered, unless it has been replaced meanwhile.
function later(el, promise, show) {
  promise.then(
    (data) => el.isConnected && show(data),
    (e) => el.isConnected && show(null, e),
  );
  return el;
}

function setText(item, key, code, value) {
  item[key] = { ...item[key] };
  if (value.length) item[key][code] = value;
  else delete item[key][code];
}

// --- step 1: tables ----------------------------------------------------------------------------------

function addTable(source, withLinks) {
  return (model) => {
    const id = unique(source.id, model.tables.map((x) => x.id));
    const usable = source.columns.filter(
      (c) => c.type && !c.primary && !c.foreign && !NUMERIC.includes(c.type),
    );
    const table = { id, schema: source.schema, table: source.table, label: { en: source.title } };
    table.primary_key = source.primary_key;
    table.dimensions = usable.map((c) => newField(c));
    const time = usable.find((c) => TIME.includes(c.type));
    if (time) table.time_field = time.id;
    model.tables.push(table);
    if (!withLinks) return;
    model.relationships ||= [];
    for (const from of model.tables) {
      for (const link of inCatalog(from)?.links || []) {
        const to = model.tables.find((x) => x.table === link.table && x.schema === from.schema);
        if (!to || to === from || (from !== table && to !== table)) continue;
        if (to.primary_key.length !== 1 || to.primary_key[0] !== link.to_column) continue;
        const relation = { table: from.id, column: link.column, to: to.id, to_column: link.to_column };
        model.relationships.push(relation);
      }
    }
  };
}

function newField(c) {
  const name = c.column.replaceAll("_", " ");
  const title = name.charAt(0).toUpperCase() + name.slice(1);
  return { id: c.id, column: c.column, type: c.type, label: { en: title } };
}

async function toggleTable(source, table) {
  if (table) {
    const users = measures().filter(
      (m) => m.table === table.id || (m.where || []).some((f) => f.field.startsWith(`${table.id}.`)),
    );
    if (users.length) {
      toast(t("in_use", { names: listNames(users) }));
      return render();
    }
    return commit((model) => {
      model.tables = model.tables.filter((x) => x.id !== table.id);
      model.relationships = relationships().filter((r) => r.table !== table.id && r.to !== table.id);
    });
  }
  // Two links to the same table are ambiguous. Then add the table alone and let people connect it.
  try {
    const trial = clone(doc);
    addTable(source, true)(trial.model);
    await api("validate", trial);
    return commit(addTable(source, true));
  } catch {
    return commit(addTable(source, false));
  }
}

function toggleField(table, column) {
  const existing = (table.dimensions || []).find((d) => d.column === column.column);
  if (!existing) {
    return commit((model) => {
      const target = getTable(table.id, model);
      const f = newField(column);
      f.id = unique(f.id, (target.dimensions || []).map((d) => d.id));
      target.dimensions = [...(target.dimensions || []), f];
    });
  }
  const ref = `${table.id}.${existing.id}`;
  const users = measures().filter(
    (m) => m.currency_field === ref || (m.where || []).some((f) => f.field === ref),
  );
  if (users.length) {
    toast(t("in_use", { names: listNames(users) }));
    return render();
  }
  return commit((model) => {
    const target = getTable(table.id, model);
    target.dimensions = target.dimensions.filter((d) => d.id !== existing.id);
    if (target.time_field === existing.id) delete target.time_field;
  });
}

function tablesPage() {
  const source = server.catalog[ui.table];
  const find = (c) => tables().find((x) => x.table === c.table && (x.schema || "public") === c.schema);
  const list = server.catalog.map((c, i) => {
    const table = find(c);
    const name = table ? label(table) : c.title;
    const usable = c.primary_key.length > 0;
    const detail = usable ? t("columns_n", { table: c.table, n: c.columns.length }) : t("no_key");
    return h(
      "div",
      { class: `item ${i === ui.table ? "on" : ""}` },
      h("input", {
        type: "checkbox",
        id: `use-${i}`,
        checked: Boolean(table),
        disabled: !usable,
        "aria-label": t("use_table", { name }),
        onchange: () => toggleTable(c, table),
      }),
      h(
        "button",
        { type: "button", id: `table-${i}`, onclick: () => ((ui.table = i), render()) },
        h("b", {}, name),
        h("span", {}, detail),
      ),
    );
  });

  const table = source && find(source);
  let detail = h("p", { class: "muted" }, t("pick_table"));
  if (table) {
    const codes = textLanguages();
    const change = (action) => commit((model) => action(getTable(table.id, model)));
    const times = (table.dimensions || []).filter((d) => TIME.includes(d.type));
    const rows = source.columns.map((c, i) => {
      const d = (table.dimensions || []).find((x) => x.column === c.column);
      const at = (x) => x.dimensions.find((y) => y.id === d.id);
      const locked = c.primary ? "primary" : c.foreign ? "foreign" : c.type ? null : "unsupported";
      const names = codes.map((code) =>
        h(
          "td",
          {},
          d &&
            text(
              `name-${i}-${code}`,
              d.label?.[code],
              (v) => change((x) => setText(at(x), "label", code, v)),
              `${c.column}, ${t("name_in", { lang: languageName(code) })}`,
            ),
        ),
      );
      const use =
        locked && !d
          ? h("span", { class: "muted small" }, t(locked))
          : h("input", {
              type: "checkbox",
              id: `field-${i}`,
              checked: Boolean(d),
              "aria-label": `${c.column}, ${t("for_ai")}`,
              onchange: () => toggleField(table, c),
            });
      const type = c.type ? t(`type_${c.type}`) : "–";
      return h("tr", {}, h("th", { scope: "row", class: "keep" }, c.column), h("td", { class: "keep" }, type), names, h("td", {}, use));
    });
    const headers = [t("column"), t("type"), ...codes.map((c) => t("name_in", { lang: languageName(c) }))];
    detail = [
      h("h2", {}, t("fields_of", { name: label(table) })),
      h(
        "div",
        { class: "split even" },
        codes.map((code) =>
          field(
            t("table_name", { lang: languageName(code) }),
            text(`table-name-${code}`, table.label?.[code], (v) =>
              change((x) => setText(x, "label", code, v)),
            ),
          ),
        ),
        times.length > 0 &&
          field(
            t("time_field"),
            select(
              "time-field",
              table.time_field || "",
              [["", t("none")], ...times.map((d) => [d.id, label(d)])],
              (v) => change((x) => (v ? (x.time_field = v) : delete x.time_field)),
            ),
          ),
      ),
      grid([...headers, t("for_ai")], rows, 360 + codes.length * 170),
    ];
  }
  return [settings(), h(
    "div",
    { class: "split" },
    h(
      "section",
      { class: "panel side" },
      h("div", {}, h("h2", {}, t("db_tables")), h("p", { class: "muted small" }, t("read_only"))),
      h("div", {}, list),
    ),
    h("section", { class: "panel wide" }, detail),
  )];
}

function settings() {
  const model = doc.model;
  const zones = Intl.supportedValuesOf("timeZone");
  const list = [...new Set(["UTC", model.timezone || "UTC", ...zones])].map((z) => [z, z]);
  const security = [["enforced", t("rows_enforced")], ["open", t("rows_open")]];
  const rows = select("row-security", model.row_security, security, (v) => commit((m) => (m.row_security = v)));
  rows.disabled = !server.admin;
  return h(
    "section",
    { class: "panel" },
    h("h2", {}, t("settings")),
    h(
      "div",
      { class: "split even" },
      textLanguages().map((code) =>
        field(
          t("model_name", { lang: languageName(code) }),
          text(`model-name-${code}`, model.label?.[code], (v) => commit((m) => setText(m, "label", code, v))),
        ),
      ),
      field(t("timezone"), select("timezone", model.timezone || "UTC", list, (v) => commit((m) => (m.timezone = v)))),
      field(
        t("week_start"),
        select("week-start", model.week_start || "monday", [["monday", t("monday")], ["sunday", t("sunday")]], (v) =>
          commit((m) => (m.week_start = v))),
      ),
      field(t("row_access"), rows),
    ),
    h("p", { class: "muted small" }, t(`rows_${model.row_security}_help`)),
  );
}

// --- step 2: relationships -------------------------------------------------------------------------------

function diagram() {
  const [W, H, GX, GY] = [210, 72, 110, 24];
  const level = {};
  const depth = (id) =>
    (level[id] ??= Math.max(0, ...relationships().filter((r) => r.to === id).map((r) => depth(r.table) + 1)));
  const counts = [];
  const at = {};
  for (const x of tables()) {
    const d = depth(x.id);
    counts[d] = (counts[d] || 0) + 1;
    at[x.id] = { x: d * (W + GX), y: (counts[d] - 1) * (H + GY) };
  }
  const width = counts.length * (W + GX) - GX;
  const height = Math.max(...counts.map((n) => n || 0)) * (H + GY) - GY;
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, attrs, ...children) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    el.append(...children);
    return el;
  };
  const arrow = { id: "arrow", orient: "auto", markerWidth: 6, markerHeight: 6, refX: 5, refY: 3 };
  const lines = relationships().map((r, i) => {
    const [a, b] = [at[r.table], at[r.to]];
    const siblings = relationships().filter((x) => x.to === r.to);
    const [x1, y1, x2] = [a.x + W, a.y + H / 2, b.x - 2];
    const y2 = b.y + (H * (siblings.indexOf(r) + 1)) / (siblings.length + 1);
    const middle = b.x - GX / 2;
    return s("path", { d: `M${x1} ${y1} H${middle} V${y2} H${x2}`, "marker-end": "url(#arrow)" });
  });
  const targets = new Set(relationships().map((r) => r.to));
  return h(
    "div",
    { class: "scroll" },
    h(
      "div",
      { class: "diagram", style: { width: `${width}px`, height: `${height}px` } },
      s(
        "svg",
        { width, height, "aria-hidden": "true" },
        s("defs", {}, s("marker", arrow, s("path", { d: "M0 0 L6 3 L0 6 Z" }))),
        ...lines,
      ),
      tables().map((x) =>
        h(
          "div",
          {
            class: `card ${targets.has(x.id) ? "target" : ""}`,
            style: { left: `${at[x.id].x}px`, top: `${at[x.id].y}px` },
          },
          h("b", {}, label(x)),
          h("span", { class: "muted small" }, x.table),
        ),
      ),
    ),
  );
}

function relationshipsPage() {
  const chips = relationships().map(() => h("td", {}, chip("", t("rel_wait"))));
  if (chips.length) {
    later(chips[0], cached("relationships", { model: doc.model }), (data, error) =>
      chips.forEach((cell, i) => {
        const state = data?.results[i];
        const content = error ? error.message : t(`rel_${state}`);
        cell.replaceChildren(chip(state === "ok" ? "good" : "bad", content));
      }),
    );
  }
  const rows = relationships().map((r, i) => {
    const [from, to] = [getTable(r.table), getTable(r.to)];
    const name = `${label(from)} › ${columnLabel(from, r.column)}`;
    return h(
      "tr",
      {},
      h("th", { scope: "row" }, name),
      h("td", {}, `${label(to)} › ${columnLabel(to, r.to_column)}`),
      h("td", {}, t("many_to_one")),
      chips[i],
      h(
        "td",
        {},
        h(
          "button",
          {
            type: "button",
            class: "link",
            "aria-label": `${t("remove")}, ${name}`,
            onclick: () => commit((model) => model.relationships.splice(i, 1)),
          },
          t("remove"),
        ),
      ),
    );
  });

  const add = (ui.relation ||= {});
  const from = getTable(add.table) || tables()[0];
  const columns = (inCatalog(from)?.columns || []).filter((c) => c.type && !c.primary);
  const column = columns.find((c) => c.column === add.column) || columns.find((c) => c.foreign) || columns[0];
  const targets = tables().filter((x) => x.id !== from.id && x.primary_key.length === 1);
  const link = inCatalog(from)?.links.find((x) => x.column === column?.column);
  const to =
    targets.find((x) => x.id === add.to) || targets.find((x) => x.table === link?.table) || targets[0];
  const set = (key) => (v) => ((add[key] = v), render());
  const form =
    column &&
    to &&
    h(
      "div",
      { class: "row" },
      select("rel-from", from.id, tables().map((x) => [x.id, label(x)]), set("table"), t("from")),
      select("rel-column", column.column, columns.map((c) => [c.column, columnLabel(from, c.column)]), set("column"), t("column")),
      h("span", {}, t("to")),
      select("rel-to", to.id, targets.map((x) => [x.id, label(x)]), set("to"), t("to")),
      h(
        "button",
        {
          type: "button",
          class: "btn",
          onclick: () =>
            commit((model) => {
              const relation = { table: from.id, column: column.column };
              Object.assign(relation, { to: to.id, to_column: to.primary_key[0] });
              model.relationships = [...(model.relationships || []), relation];
            }),
        },
        t("add"),
      ),
    );
  return [
    h("section", { class: "panel" }, h("h2", {}, t("diagram")), diagram()),
    h(
      "section",
      { class: "panel" },
      h("h2", {}, t("relationship_list")),
      rows.length
        ? grid([t("from"), t("to"), t("kind"), t("check_result"), ""], rows, 680)
        : h("p", { class: "muted" }, t("no_relationships")),
      form && h("div", { class: "stack" }, h("span", { class: "muted small" }, t("add_relationship")), form),
    ),
  ];
}

// --- step 3: measures ---------------------------------------------------------------------------------------

function columnsFor(table, agg) {
  const columns = (inCatalog(table)?.columns || []).filter((c) => c.type);
  if (agg === "count_distinct") return columns;
  return columns.filter((c) => NUMERIC.includes(c.type) && !c.primary && !c.foreign);
}

function setCalculation(m, table, agg, column) {
  const options = columnsFor(table, agg);
  if (agg !== "count" && !options.length) throw new Error(t("no_data"));
  if (m.table !== table.id) {
    delete m.where;
    delete m.currency_field;
  }
  const { format, currency, currency_field } = m;
  const wasCount = m.agg?.startsWith("count");
  Object.assign(m, { table: table.id, agg });
  if (agg.startsWith("count")) {
    // A number of rows is never money. Keep the settings in case the user switches back.
    if (!wasCount) money.set(m.id, { table: table.id, format, currency, currency_field });
    delete m.currency;
    delete m.currency_field;
    m.format = "integer";
  } else if (wasCount && money.get(m.id)?.table === table.id) {
    const { table: _, ...settings } = money.get(m.id);
    for (const [key, value] of Object.entries(settings)) if (value !== undefined) m[key] = value;
  }
  if (agg === "count") delete m.column;
  else m.column = options.some((c) => c.column === column) ? column : options[0].column;
}

function calculation(m, change) {
  const name = h("b", {}, label(m));
  if (m.formula !== undefined) {
    const parts = m.formula.match(BINARY);
    const others = measures().filter((x) => x.id !== m.id);
    if (parts && !ui.asText) {
      const [, a, op, b] = parts;
      const write = (x, o, y) => change((n) => (n.formula = `[${x}] ${o} [${y}]`));
      const options = others.map((x) => [x.id, label(x)]);
      const ops = ["/", "*", "+", "-"].map((o) => [o, t(`op_${o}`)]);
      return [
        h(
          "div",
          { class: "sentence" },
          sentence("s_formula", {
            name,
            a: select("f-a", a, options, (v) => write(v, op, b), t("measure")),
            op: select("f-op", op, ops, (v) => write(a, v, b), t("formula")),
            b: select("f-b", b, options, (v) => write(a, op, v), t("measure")),
          }),
        ),
        h("div", {}, h("button", { type: "button", class: "link", onclick: () => ((ui.asText = true), render()) }, t("edit_text"))),
      ];
    }
    return [
      h("div", { class: "sentence" }, sentence("s_text", { name })),
      h("div", { class: "stack" },
        text("formula", m.formula, (v) => change((n) => (n.formula = v)), t("formula")),
        h("span", { class: "muted small" }, t("formula_help"))),
    ];
  }
  const table = getTable(m.table);
  const columns = columnsFor(table, m.agg);
  const aggs = AGGS.filter((a) => a === "count" || columnsFor(table, a).length);
  const parts = {
    name,
    table: select("m-table", table.id, tables().map((x) => [x.id, label(x)]), (v) =>
      change((n) => setCalculation(n, getTable(v), columnsFor(getTable(v), m.agg).length ? m.agg : "count", m.column)), t("step_tables")),
    agg: select("m-agg", m.agg, aggs.map((a) => [a, t(`agg_${a}`)]), (v) =>
      change((n) => setCalculation(n, table, v, m.column)), t("measure")),
  };
  if (m.agg !== "count")
    parts.column = select("m-column", m.column, columns.map((c) => [c.column, columnLabel(table, c.column)]), (v) =>
      change((n) => (n.column = v)), t("column"));
  return [
    h("div", { class: "sentence" }, sentence(m.agg === "count" ? "s_count" : "s_aggregate", parts)),
    conditions(m, change),
  ];
}

const opsFor = (type) =>
  NUMERIC.includes(type) || type === "date"
    ? ["in", "not_in", "gt", "gte", "lt", "lte", "is_null", "not_null"]
    : ["in", "not_in", "is_null", "not_null"];
const opLabel = (op) => t(op === "not_null" ? "is_not_null" : `is_${op}`);

function conditions(m, change) {
  const fields = fieldsFor([m.table], groupable);
  const rows = (m.where || []).map((f, i) => {
    const type = fieldType(getField(f.field) || {});
    const op = f.op || "in";
    const update = (action) => change((n) => action(n.where[i]));
    let value = null;
    if (["in", "not_in"].includes(op)) {
      const chosen = f.values || [];
      const box = h("span", { class: "row" });
      const draw = (all) =>
        box.replaceChildren(
          ...[...new Set([...all, ...chosen])].map((v, k) =>
            h(
              "button",
              {
                type: "button",
                class: "toggle",
                id: `value-${i}-${k}`,
                "aria-pressed": String(chosen.includes(v)),
                onclick: () => {
                  const next = chosen.includes(v) ? chosen.filter((x) => x !== v) : [...chosen, v];
                  if (next.length) update((x) => (x.values = next));
                },
              },
              typeof v === "boolean" ? t(v ? "yes" : "no") : String(v),
            ),
          ),
        );
      draw([]);
      value = later(box, cached("values", { model: doc.model, field: f.field }), (data) => data && draw(data.values));
    } else if (!["is_null", "not_null"].includes(op)) {
      const parse = (v) => (NUMERIC.includes(type) && v !== "" && !Number.isNaN(Number(v)) ? Number(v) : v);
      value = h("span", {}, text(`cond-value-${i}`, f.values?.[0], (v) => update((x) => (x.values = [parse(v)])), t("value"), type === "date" ? "date" : "text"));
    }
    return h(
      "div",
      { class: "sentence small-text" },
      h("b", {}, fields.find((x) => x.ref === f.field)?.name || f.field),
      select(`cond-op-${i}`, op, opsFor(type).map((o) => [o, opLabel(o)]), async (o) => {
        const values = await startValues(f.field, o);
        update((x) => {
          const list = ["in", "not_in"];
          const keep = list.includes(op) && list.includes(o);
          x.op = o;
          if (!keep) x.values = values;
        });
      }, t("conditions")),
      value,
      h("button", { type: "button", class: "link", onclick: () => change((n) => n.where.splice(i, 1)) }, t("remove")),
    );
  });
  const add = select("cond-add", "", [["", t("add_condition")], ...fields.map((x) => [x.ref, x.name])], async (ref) => {
    if (!ref) return;
    const values = await startValues(ref, "in");
    const condition = values.length ? { field: ref, values } : { field: ref, op: "not_null" };
    change((n) => (n.where = [...(n.where || []), condition]));
  }, t("add_condition"));
  return h(
    "div",
    { class: "stack" },
    h("span", { class: "muted" }, rows.length ? t("conditions") : t("no_conditions")),
    rows,
    fields.length > 0 && h("div", {}, add),
  );
}

async function startValues(ref, op) {
  if (["is_null", "not_null"].includes(op)) return [];
  try {
    return (await cached("values", { model: doc.model, field: ref })).values.slice(0, 1);
  } catch {
    return [];
  }
}

function namesPanel(m, change) {
  const codes = textLanguages();
  const code = codes.includes(ui.textLang) ? ui.textLang : match(lang, codes);
  const write = (key) => (v) => change((n) => setText(n, key, code, v));
  const split = (v) => v.split(/[,，、]/).map((x) => x.trim()).filter(Boolean);
  const synonyms = (m.synonyms?.[code] || []).join(", ");
  return h(
    "section",
    { class: "panel" },
    h("h2", {}, t("names")),
    codes.length > 1 &&
      h(
        "div",
        { class: "row", role: "group", "aria-label": t("text_language") },
        codes.map((c) =>
          h(
            "button",
            { type: "button", id: `lang-${c}`, class: "toggle", "aria-pressed": String(c === code), onclick: () => ((ui.textLang = c), render()) },
            languageName(c),
          ),
        ),
      ),
    field(t("label"), text("m-label", m.label?.[code], write("label"))),
    field(t("synonyms"), text("m-synonyms", synonyms, (v) => write("synonyms")(split(v)))),
    field(t("description"), text("m-description", m.description?.[code], write("description"))),
    formatFields(m, change),
    h("p", { class: "muted small" }, t("id_is", { id: m.id })),
  );
}

function formatFields(m, change) {
  const formats = ["number", "integer", "percent", "currency"];
  const control = select("m-format", m.format || "number", formats.map((f) => [f, t(`format_${f}`)]), (v) =>
    change((n) => {
      n.format = v;
      if (v !== "currency") {
        delete n.currency;
        delete n.currency_field;
      }
    }));
  if (m.format !== "currency" || m.formula !== undefined) return field(t("format"), control);
  const fields = fieldsFor([m.table], (d) => fieldType(d) === "string");
  const codes = [...new Set(["USD", "EUR", "CNY", "JPY", "GBP", m.currency].filter(Boolean))];
  const options = [
    ["", t("currency_none")],
    ...fields.map((x) => [x.ref, t("currency_from", { name: x.name })]),
    ...codes.map((c) => [c, t("currency_code", { code: c })]),
  ];
  const currency = select("m-currency", m.currency_field || m.currency || "", options, (v) =>
    change((n) => {
      delete n.currency;
      delete n.currency_field;
      if (v) n[v.includes(".") ? "currency_field" : "currency"] = v;
    }));
  return [field(t("format"), control), field(t("currency"), currency)];
}

// True when amounts may be added across currencies: the table has a currency field, the measure ignores it.
function ignoresCurrency(m) {
  if (m.agg.startsWith("count") || m.currency || m.currency_field) return false;
  return getTable(m.table).dimensions.some((d) => /(^|_)currency(_|$)/i.test(`${d.id} ${d.column}`.replace(" ", "_")));
}

function resultPanel(m) {
  const fields = fieldsFor(baseMeasures(m.id).map((b) => b.table), groupable);
  const timed = baseMeasures(m.id).every((b) => getTable(b.table).time_field);
  const options = [["", t("total")], ...(timed ? [["month", t("by_month")]] : []), ...fields.map((x) => [x.ref, x.name])];
  const by = options.some(([v]) => v === ui.by) ? ui.by : "";
  const rows = h("div", { class: "stack rows" }, h("span", { class: "muted" }, t("loading")));
  const body = { model: doc.model, measure: m.id };
  if (by === "month") body.grain = "month";
  else if (by) body.by = by;
  const panel = h(
    "section",
    { class: "panel result", "aria-live": "polite" },
    h("h2", {}, t("result")),
    field(t("break_down"), select("result-by", by, options, (v) => ((ui.by = v), render()))),
    rows,
    baseMeasures(m.id).some(ignoresCurrency) && h("p", { class: "error" }, t("currency_missing")),
  );
  return later(panel, cached("preview", body), (data, error) => {
    if (error) return rows.replaceChildren(h("p", { class: "error" }, error.message));
    const keys = data.columns.slice(0, -1);
    const info = data.columns.at(-1);
    if (data.rows.length > 4) rows.classList.add("many");
    rows.replaceChildren(
      ...data.rows.map((row) =>
        h(
          "div",
          {},
          h("div", { class: "muted" }, keys.map((k) => formatKey(row[k.name], k)).join(", ") || t("total")),
          h("div", { class: "value" }, format(row[info.name], info, row)),
        ),
      ),
    );
    if (!data.rows.length) rows.append(h("p", {}, t("no_data")));
    if (data.truncated) rows.append(h("p", { class: "muted small" }, t("truncated", { n: data.rows.length })));
    if (info.currency_field) rows.append(h("p", { class: "muted small" }, t("currency_note")));
  });
}

function newMeasureForm() {
  const create = async (kind) => {
    const name = $("#new-name").value.trim();
    if (!name) return $("#new-name").focus();
    const slug = /^[\x20-\x7e]+$/.test(name) ? name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+|_+$/g, "") : "";
    const id = unique(slug.slice(0, 40) || "measure", measures().map((m) => m.id));
    const m = { id, label: { [lang]: name } };
    if (kind === "table") Object.assign(m, { table: tables()[0].id, agg: "count", format: "integer" });
    else m.formula = `[${measures()[0].id}] / [${(measures()[1] || measures()[0]).id}]`;
    if (await commit((model) => model.measures.push(m))) {
      Object.assign(ui, { measure: id, adding: false, asText: false });
      render();
    }
  };
  return h(
    "div",
    { class: "stack" },
    field(t("new_name"), h("input", { type: "text", id: "new-name", autocomplete: "off" })),
    h("button", { type: "button", class: "btn", onclick: () => create("table") }, t("from_table")),
    h("button", { type: "button", class: "btn", onclick: () => create("measures") }, t("from_measures")),
    h("button", { type: "button", class: "link", onclick: () => ((ui.adding = false), render()) }, t("cancel")),
  );
}

function removeMeasure(m) {
  const users = measures().filter((x) => x.formula?.includes(`[${m.id}]`));
  if (users.length) return toast(t("in_use", { names: listNames(users) }));
  return commit((model, next) => {
    model.measures = model.measures.filter((x) => x.id !== m.id);
    next.checks = next.checks.filter((c) => c.measure !== m.id);
  });
}

function measuresPage() {
  const m = getMeasure(ui.measure) || measures()[0];
  const change = (action) => commit((model) => action(getMeasure(m.id, model)));
  const second = textLanguages().find((c) => c !== lang) || lang;
  const list = measures().map((x) =>
    h(
      "div",
      { class: `item ${x === m ? "on" : ""}` },
      h(
        "button",
        {
          type: "button",
          id: `measure-${x.id}`,
          "aria-pressed": String(x === m),
          onclick: () => (Object.assign(ui, { measure: x.id, asText: false }), render()),
        },
        h("b", {}, label(x)),
        h("span", {}, x.label?.[second] || x.id),
      ),
    ),
  );
  return h(
    "div",
    { class: "split" },
    h(
      "section",
      { class: "panel side" },
      h("div", {}, list),
      ui.adding
        ? newMeasureForm()
        : h("button", { type: "button", class: "btn", onclick: () => ((ui.adding = true), render(), $("#new-name").focus()) }, t("new_measure")),
    ),
    h(
      "div",
      { class: "wide stack", style: { gap: "20px" } },
      h("section", { class: "panel" }, calculation(m, change)),
      h("div", { class: "split even" }, namesPanel(m, change), resultPanel(m)),
      measures().length > 1 &&
        h("div", { class: "row end" }, h("button", { type: "button", class: "link", onclick: () => removeMeasure(m) }, t("delete_measure"))),
    ),
  );
}

// --- step 4: check ---------------------------------------------------------------------------------------------

const currencyFields = (id) => [...new Set(baseMeasures(id).map((b) => b.currency_field).filter(Boolean))];

function checkPage() {
  const info = (c) => {
    const m = getMeasure(c.measure);
    const code = c.currency || baseMeasures(m.id).find((b) => b.currency)?.currency;
    return { format: m.format, currency: code };
  };
  const hints = [];
  const rows = doc.checks.map((c, i) => {
    const update = (action) => commit((_, next) => action(next.checks[i]));
    const m = getMeasure(c.measure);
    const result = checkResult?.results[i];
    const scale = m.format === "percent" ? 100 : 1;
    let state = chip("", t("rel_wait"));
    if (result?.error) state = chip("bad", result.error.message);
    else if (result?.status === "match") state = chip("good", t("status_match"));
    else if (result?.status === "empty") state = chip("", t("status_empty"));
    else if (result) state = chip("bad", t("status_differs", { n: format(Math.abs(result.difference), info(c)) }));
    for (const x of result?.hints || []) {
      const params = { measure: label(m), zone: x.timezone, base: x.measure && label(getMeasure(x.measure)) };
      hints.push(h("p", {}, t(`hint_${x.cause}`, params)));
    }
    const fields = currencyFields(m.id);
    const currency = h("td", {});
    if (fields.length) {
      const draw = (codes) =>
        currency.replaceChildren(
          select(`check-currency-${i}`, c.currency || "", [["", t("currency_none")], ...[...new Set([...codes, c.currency].filter(Boolean))].map((v) => [v, v])], (v) => update((x) => (x.currency = v || null)), t("currency")),
        );
      draw([]);
      later(currency, cached("values", { model: doc.model, field: fields[0] }), (data) => data && draw(data.values));
    } else currency.append("–");
    const names = measures().map((x) => [x.id, label(x)]);
    const expected = c.expected === null || c.expected === undefined ? "" : String(+(c.expected * scale).toFixed(6));
    const parse = (v) => {
      if (v === "") return null;
      const n = Number(v.replace(/[,，%\s]/g, ""));
      if (Number.isNaN(n)) throw new Error(`${t("known")}: ${v}`);
      return n / scale;
    };
    return h(
      "tr",
      {},
      h("td", {}, select(`check-measure-${i}`, c.measure, names, (v) => update((x) => Object.assign(x, { measure: v, currency: null, expected: null })), t("measure"))),
      h("td", {}, text(`check-start-${i}`, c.start, (v) => update((x) => (x.start = v || null)), t("start"), "date")),
      h("td", {}, text(`check-end-${i}`, c.end, (v) => update((x) => (x.end = v || null)), t("end"), "date")),
      currency,
      h("td", { class: "num" }, result && !result.error ? format(result.actual, info(c)) : "–"),
      h("td", {}, text(`check-expected-${i}`, expected, (v) => update((x) => (x.expected = parse(v))), t("known"), "text", { inputmode: "decimal", style: { width: "120px" } })),
      h("td", {}, state),
      h("td", {}, h("button", { type: "button", class: "link", onclick: () => commit((_, next) => next.checks.splice(i, 1)) }, t("remove"))),
    );
  });
  const headers = [t("measure"), t("start"), t("end"), t("currency"), t("calculated"), t("known"), t("status"), ""];
  const access = checkResult?.access || [];
  return [
    h(
      "section",
      { class: "panel" },
      h("h2", {}, t("known_numbers")),
      checkResult?.error && h("p", { class: "note" }, checkResult.error),
      rows.length ? grid(headers, rows, 980) : h("p", { class: "muted" }, t("no_checks")),
      hints.length > 0 && h("div", { class: "note stack" }, h("strong", {}, t("hint_title")), hints),
      h("div", {}, h("button", { type: "button", class: "btn", onclick: () => commit((_, next) => next.checks.push({ measure: measures()[0].id })) }, t("add_check"))),
    ),
    access.length > 0 &&
      h(
        "section",
        { class: "panel" },
        h("div", {}, h("h2", {}, t("access")), h("p", { class: "muted" }, t("access_lead"))),
        grid(
          [t("login"), getMeasure(access[0].measure) ? label(getMeasure(access[0].measure)) : ""],
          access.map((x) =>
            h("tr", {}, h("th", { scope: "row" }, x.login), h("td", { class: "num" }, x.error ? x.error.message : format(x.value, getMeasure(x.measure) || {}))),
          ),
          320,
        ),
      ),
  ];
}

// --- step 5: publish -----------------------------------------------------------------------------------------------

function sideValue(side, m) {
  if (!side) return "–";
  if (side.error) return side.error.message;
  const base = m && Object.keys(side[0] || {}).slice(0, -1);
  return h(
    "div",
    {},
    side.map((row) => {
      const info = { format: m.format, currency: m.currency, currency_field: base[0] };
      const plain = m.format !== "currency" && base.length ? `${base.map((k) => row[k]).join(", ")}: ` : "";
      return h("div", { class: "num" }, plain + format(row[m.id], info, row));
    }),
  );
}

function publishPage() {
  const bad = mismatches();
  const changes = h("div", {}, h("p", { class: "muted" }, t("loading")));
  const allowed = server.admin && server.can_store;
  const button = h("button", { type: "button", id: "publish", class: "btn primary", disabled: true, onclick: publish }, t("publish"));
  later(changes, cached("diff", { model: doc.model }), (data, error) => {
    if (error) return changes.replaceChildren(h("p", { class: "note" }, error.message));
    button.disabled = !allowed || data.same || (bad > 0 && !ui.ack);
    if (!data.changes.length)
      return changes.replaceChildren(h("p", { class: "muted" }, t(data.same ? "no_changes" : "other_changes")));
    const rows = data.changes.map((c) => {
      const old = getMeasure(c.measure, server.published);
      const now = getMeasure(c.measure);
      return h(
        "tr",
        {},
        h("th", { scope: "row" }, label(now || old)),
        h("td", {}, t(`change_${c.change}`)),
        h("td", {}, sideValue(c.before, old)),
        h("td", {}, sideValue(c.after, now)),
      );
    });
    changes.replaceChildren(grid([t("measure"), t("change"), t("before"), t("after")], rows, 560));
  });

  const note = (v) => (v.note.startsWith("= ") ? t("same_as", { n: v.note.slice(2) }) : v.note || (v.version === 1 ? t("first_version") : "–"));
  const versions = server.versions.map((v, i) =>
    h(
      "tr",
      {},
      h("th", { scope: "row" }, t("version_n", { n: v.version })),
      h("td", {}, i === 0 ? chip("good", t("in_effect")) : t("old")),
      h("td", {}, note(v)),
      h("td", {}, moment(v.created_at)),
      h("td", {}, i > 0 && allowed && h("button", { type: "button", class: "link", onclick: () => restore(v.version) }, t("restore"))),
    ),
  );
  return [
    h("section", { class: "panel" }, h("h2", {}, t("compared")), changes),
    bad > 0 &&
      allowed &&
      h(
        "section",
        { class: "panel warn" },
        h("h2", {}, t("mismatch", { n: bad })),
        h("p", {}, t("mismatch_lead"), " ", h("a", { href: "#check" }, t("step_check"))),
        h("label", { class: "tick" }, h("input", { type: "checkbox", id: "ack", checked: ui.ack, onchange: (e) => ((ui.ack = e.target.checked), render()) }), t("acknowledge")),
      ),
    h(
      "section",
      { class: "panel" },
      allowed
        ? field(t("note"), text("publish-note", ui.note, (v) => (ui.note = v), undefined, "text", { maxlength: 200 }))
        : h("p", {}, t("demo_publish")),
      h("div", { class: "row end" }, button),
    ),
    h("section", { class: "panel" }, h("h2", {}, t("versions")), grid([t("version"), t("state"), t("note"), t("date"), ""], versions, 640)),
  ];
}

async function publish() {
  await queue;
  clearTimeout(save.timer);
  try {
    const data = await api("publish", { ...doc, note: ui.note || "" });
    Object.assign(server, data);
    cache.clear();
    Object.assign(ui, { note: "", ack: false });
    saveState = "draft_saved";
    toast(t("published", { n: data.versions[0].version }), true);
  } catch (e) {
    toast(e.message);
  }
  render();
}

async function restore(version) {
  try {
    const data = await api("rollback", { version });
    Object.assign(server, data);
    cache.clear();
    toast(t("restored", { n: data.versions[0].version }), true);
  } catch (e) {
    toast(e.message);
  }
  render();
}

// --- asking the AI ------------------------------------------------------------------------------------------------

const changed = () => JSON.stringify(doc.model) !== JSON.stringify(server.published);

// Paragraphs, "- " lists and **bold**. Everything is inserted as text, never as HTML.
function prose(content) {
  const inline = (line) =>
    line.split(/(\*\*[^*]+\*\*)/).map((x) => (/^\*\*[^*]+\*\*$/.test(x) ? h("b", {}, x.slice(2, -2)) : x));
  const out = [];
  let list = null;
  for (const line of content.split("\n")) {
    const item = line.match(/^\s*[-•]\s+(.*)/);
    if (item) {
      if (!list) out.push((list = h("ul", {})));
      list.append(h("li", {}, inline(item[1])));
    } else {
      list = null;
      if (line.trim()) out.push(h("p", {}, inline(line)));
    }
  }
  return out;
}

// What was asked of the data, in the names people use.
function describeQuery(request, model = server.published) {
  const measure = (id) => {
    const m = getMeasure(id, model);
    return m ? label(m) : id;
  };
  const fieldName = (ref) => {
    const [table, id] = ref.split(".");
    const d = getTable(table, model)?.dimensions?.find((x) => x.id === id);
    return d ? label(d) : ref;
  };
  const by = (request.dimensions || []).map(fieldName);
  const time = request.time || {};
  if (time.grain) by.unshift(t(`grain_${time.grain}`));
  const parts = [request.measures.map(measure).join(", ")];
  if (by.length) parts.push(t("query_by", { names: by.join(", ") }));
  if (time.start || time.end) parts.push(`${time.start || "…"} – ${time.end || "…"}`);
  for (const f of request.filters || [])
    parts.push(`${fieldName(f.field)} ${t(`is_${f.op || "in"}`)} ${(f.values || []).join(", ")}`);
  return parts.join(" · ");
}

function sqlDetails(sql) {
  return h("details", {}, h("summary", {}, t("show_sql")), h("pre", {}, sql));
}

function queryPart(q) {
  if (q.error) return h("p", { class: "muted small" }, t("query_failed", { error: q.error.message }));
  const heads = q.columns.map((c) => c.label || t(`grain_${c.grain}`));
  const cell = (row, c) =>
    c.format
      ? h("td", { class: "num" }, format(row[c.name], c, row))
      : h("td", {}, formatKey(row[c.name], c));
  const rows = q.rows.map((row) => h("tr", {}, q.columns.map((c) => cell(row, c))));
  return h(
    "div",
    { class: "query" },
    h("p", { class: "small" }, describeQuery(q.request)),
    rows.length ? h("div", { class: "rows-box" }, grid(heads, rows, 0)) : h("p", { class: "muted" }, t("no_data")),
    q.truncated && h("p", { class: "muted small" }, t("truncated", { n: q.rows.length })),
    sqlDetails(q.sql),
  );
}

function turn(m) {
  if (m.role === "user") return h("div", { class: "turn mine" }, m.parts[0].text);
  return h(
    "div",
    { class: "turn", "aria-busy": m.busy ? "true" : null },
    m.parts.map((p) => (p.query ? queryPart(p.query) : prose(p.text))),
    m.busy && h("p", { class: "muted" }, t(m.parts.at(-1)?.query ? "reading_result" : "thinking")),
    m.error && h("p", { class: "note" }, m.error),
    m.note && h("p", { class: "muted small" }, m.note),
  );
}

async function ask(question) {
  question = question.trim();
  if (!question || asking) return;
  const answer = { role: "assistant", parts: [], busy: true };
  chat.push({ role: "user", parts: [{ text: question }] }, answer);
  ui.question = "";
  asking = new AbortController();
  render();
  scrollTo(0, document.body.scrollHeight);
  const show = () => {
    // Follow the answer, unless the reader has scrolled up.
    const following = innerHeight + scrollY > document.body.scrollHeight - 80;
    $("#chat")?.lastElementChild?.replaceWith(turn(answer));
    if (following) scrollTo(0, document.body.scrollHeight);
  };
  const say = (m) => m.parts.map((p) => p.text || "").join("").trim() || m.error || "–";
  // The answer being written is not sent. The conversation must start with a question.
  const messages = chat.slice(0, -1).slice(-19).map((m) => ({ role: m.role, content: say(m).slice(0, 8000) }));
  while (messages[0].role !== "user") messages.shift();
  try {
    const response = await fetch("api/ask", {
      method: "POST",
      headers: { "Accept-Language": lang, "Content-Type": "application/json" },
      body: JSON.stringify({ messages, login: ui.login || server.logins[0] }),
      signal: asking.signal,
    });
    if (!response.ok) throw new Error((await response.json()).error.message);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    let finished = false;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (rest + value).split("\n");
      rest = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        const last = answer.parts.at(-1);
        if (event.type === "text" && last && !last.query) last.text += event.text;
        else if (event.type === "text") answer.parts.push({ text: event.text });
        else if (event.type === "query") answer.parts.push({ query: event });
        else finished = true;
        if (event.type === "error") answer.error = event.error.message;
        if (event.cut_off) answer.note = t("answer_cut_off");
      }
      show();
    }
    if (!finished) answer.error = t("answer_interrupted");
  } catch (e) {
    if (e.name === "AbortError") answer.note = t("answer_stopped");
    else answer.error = e.message;
  }
  answer.busy = false;
  asking = null;
  render();
}

function examples() {
  const model = server.published;
  const first = model.measures[0];
  const last = model.measures.at(-1);
  const lookups = new Set((model.relationships || []).map((r) => r.to));
  const f = model.tables
    .filter((x) => lookups.has(x.id))
    .flatMap((x) => x.dimensions || [])
    .find((d) => fieldType(d) === "string");
  return [
    t("example_month", { measure: label(first) }),
    f && t("example_top", { field: label(f), measure: label(last) }),
    t("example_why", { measure: label(last) }),
  ].filter(Boolean);
}

function askPage() {
  if (!server.ai_model)
    return h(
      "section",
      { class: "panel" },
      h("h2", {}, t("ask_off")),
      server.admin && [h("p", {}, t("ask_setup")), h("pre", {}, "export DEEPSEEK_API_KEY=...")],
      h("p", {}, t("ask_other"), " ", h("a", { href: "#connect" }, t("step_connect"))),
    );
  const box = h("textarea", {
    id: "question",
    rows: 2,
    maxlength: 2000,
    "aria-label": t("your_question"),
    placeholder: t("your_question"),
    oninput: (e) => (ui.question = e.target.value),
    onkeydown: (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      ask(e.target.value);
    },
  });
  box.value = ui.question || "";
  const logins = server.logins.map((x) => [x, x]);
  return [
    changed() &&
      h("p", { class: "note" }, t("ask_old", { n: server.versions[0].version }), " ", h("a", { href: "#publish" }, t("step_publish"))),
    chat.length > 0
      ? h("div", { id: "chat", class: "chat", "aria-live": "polite" }, chat.map(turn))
      : h(
          "section",
          { class: "panel" },
          h("h2", {}, t("try_asking")),
          h("div", { class: "stack" }, examples().map((x) => h("button", { type: "button", class: "link", onclick: () => ask(x) }, x))),
        ),
    h(
      "form",
      { class: "panel ask", onsubmit: (e) => (e.preventDefault(), ask(box.value)) },
      box,
      h(
        "div",
        { class: "row between" },
        logins.length > 1
          ? field(t("ask_as"), select("ask-login", ui.login || logins[0][0], logins, (v) => ((ui.login = v), (chat = []), render())))
          : h("span", {}),
        h(
          "div",
          { class: "row" },
          chat.length > 0 && !asking && h("button", { type: "button", class: "link", onclick: () => ((chat = []), render()) }, t("new_chat")),
          asking
            ? h("button", { type: "button", id: "stop", class: "btn", onclick: () => asking?.abort() }, t("stop"))
            : h("button", { id: "ask", class: "btn primary" }, t("ask")),
        ),
      ),
      h("p", { class: "muted small" }, t("answered_by", { model: server.ai_model }), " ", server.can_store && t("ask_logged")),
    ),
  ];
}

// --- connecting other AI agents --------------------------------------------------------------------------------------

const moment = (v) => (v ? new Intl.DateTimeFormat(lang, { dateStyle: "medium", timeStyle: "short" }).format(new Date(v)) : "–");

function copyable(content) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      toast(t("copied"), true);
    } catch {
      toast(t("copy_failed"));
    }
  };
  return h("div", { class: "copy" }, h("pre", {}, content), h("button", { type: "button", class: "btn", onclick: copy }, t("copy")));
}

async function changeKeys(path, body) {
  try {
    const data = await api(path, body);
    keys = data.keys;
    newKey = data.key || null;
  } catch (e) {
    toast(e.message);
  }
  render();
}

function connectPage() {
  const url = new URL("mcp", location.origin + location.pathname).href;
  const manage = server.admin && server.can_store;
  if (manage && !keys) api("keys").then((data) => ((keys = data.keys), render()), (e) => toast(e.message));
  const secret = newKey || (server.open_to_agents ? null : t("your_key"));
  const command = `claude mcp add --transport http metriglot ${url}` + (secret ? ` --header "Authorization: Bearer ${secret}"` : "");
  const config = { type: "http", url };
  if (secret) config.headers = { Authorization: `Bearer ${secret}` };
  const rows = (keys || []).map((k) =>
    h(
      "tr",
      {},
      h("th", { scope: "row" }, k.name),
      h("td", {}, k.login),
      h("td", {}, moment(k.created_at)),
      h("td", {}, k.used_at ? moment(k.used_at) : t("never")),
      h("td", {}, h("button", { type: "button", class: "link", onclick: () => confirmRevoke(k) }, t("revoke"))),
    ),
  );
  const logins = server.logins.map((x) => [x, x]);
  return [
    manage &&
      h(
        "section",
        { class: "panel" },
        h("h2", {}, t("access_keys")),
        h("p", { class: "muted" }, t(server.open_to_agents ? "keys_optional" : "keys_required")),
        newKey && h("div", { class: "note stack" }, h("strong", {}, t("key_once")), copyable(newKey)),
        rows.length > 0 && grid([t("key_name"), t("login"), t("created"), t("last_used"), ""], rows, 640),
        h(
          "form",
          {
            class: "row",
            onsubmit: (e) => {
              e.preventDefault();
              changeKeys("key/create", { name: $("#key-name").value.trim(), login: $("#key-login").value });
            },
          },
          field(t("key_name"), h("input", { type: "text", id: "key-name", required: true, maxlength: 60, autocomplete: "off" })),
          field(t("can_see_as"), select("key-login", logins[0][0], logins, () => {})),
          h("button", { class: "btn primary" }, t("create_key")),
        ),
      ),
    h(
      "section",
      { class: "panel" },
      h("h2", {}, t("mcp_address")),
      h("p", { class: "muted" }, t(server.open_to_agents ? "mcp_open" : "mcp_closed")),
      copyable(url),
      h("h2", {}, "Claude Code"),
      copyable(command),
      h("h2", {}, t("other_agents")),
      h("p", { class: "muted" }, t("other_agents_lead")),
      copyable(JSON.stringify({ mcpServers: { metriglot: config } }, null, 2)),
    ),
    h(
      "section",
      { class: "panel" },
      h("h2", {}, t("agent_can")),
      h("ul", {}, ["agent_can_1", "agent_can_2", "agent_can_3"].map((x) => h("li", {}, t(x)))),
    ),
  ];
}

function confirmRevoke(k) {
  const close = () => dialog.close();
  const revoke = () => (close(), changeKeys("key/delete", { id: k.id }));
  const dialog = h(
    "dialog",
    { "aria-label": t("revoke") },
    h(
      "div",
      { class: "stack" },
      h("h2", {}, t("revoke_title", { name: k.name })),
      h("p", {}, t("revoke_lead")),
      h(
        "div",
        { class: "row end" },
        h("button", { type: "button", class: "btn", onclick: close }, t("cancel")),
        h("button", { type: "button", class: "btn primary", onclick: revoke }, t("revoke")),
      ),
    ),
  );
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

// --- query log --------------------------------------------------------------------------------------------------------

function loadLog() {
  api("log").then((data) => ((log = data.queries), render()), (e) => toast(e.message));
}

function logPage() {
  if (!log) return loadLog(), h("p", { class: "muted" }, t("loading"));
  const who = (q) => [t(`source_${q.source}`), q.who === "admin" ? t("administrator") : q.who].filter(Boolean).join(", ");
  const rows = log.map((q) =>
    h(
      "tr",
      {},
      h("td", { class: "keep" }, moment(q.at)),
      h("td", {}, who(q), h("div", { class: "muted small" }, q.login)),
      h(
        "td",
        {},
        q.question && h("div", {}, q.question),
        h("div", { class: q.question ? "muted small" : "" }, q.request ? describeQuery(q.request) : t("no_query")),
        q.sql && sqlDetails(q.sql),
      ),
      h("td", { class: "keep" }, q.error ? chip("bad", q.error) : q.request ? t("rows_n", { n: q.rows }) : "–"),
      h("td", { class: "keep" }, q.ms === null ? "–" : t("ms_n", { n: q.ms })),
    ),
  );
  return h(
    "section",
    { class: "panel" },
    h("div", { class: "row between" }, h("h2", {}, t("latest")), h("button", { type: "button", class: "btn", onclick: loadLog }, t("refresh"))),
    rows.length ? grid([t("when"), t("who"), t("asked"), t("status"), t("duration")], rows, 760) : h("p", { class: "muted" }, t("log_empty")),
  );
}

// --- page frame -----------------------------------------------------------------------------------------------------

const PAGES = { tables: tablesPage, relationships: relationshipsPage, measures: measuresPage, check: checkPage, publish: publishPage, ask: askPage, connect: connectPage, log: logPage };

// The log holds what other people asked, so only administrators see it.
const uses = () => USES.filter((x) => x !== "log" || (server.admin && server.can_store));

function step() {
  const name = location.hash.slice(1);
  return STEPS.includes(name) || uses().includes(name) ? name : "tables";
}

function counter(name) {
  const bad = mismatches();
  const n = { tables: tables().length, relationships: relationships().length, measures: measures().length, check: bad || doc.checks.length, publish: server.versions[0].version }[name];
  const alert = name === "check" && bad > 0;
  return h("span", { class: alert ? "alert" : "" }, t(alert ? "count_bad" : `count_${name}`, { n }));
}

function status() {
  if (server.admin) return t(server.can_store ? saveState || "draft_saved" : "no_store");
  return t("demo_note");
}

function render() {
  const current = step();
  const index = STEPS.indexOf(current);
  const active = document.activeElement?.id;
  const [x, y] = [scrollX, scrollY];
  const locales = Object.keys(messages);
  const language = select("language", lang, locales.map((c) => [c, messages[c].language_name]), (v) => {
    lang = v;
    memory("lang", v);
    document.documentElement.lang = v;
    refreshChecks();
    render();
  }, t("language"));
  const item = (name, about) => h("a", { href: `#${name}`, id: `nav-${name}`, "aria-current": name === current ? "page" : null }, h("b", {}, t(`step_${name}`)), about);
  const link = (name, content, primary) => h("a", { class: `btn ${primary ? "primary" : ""}`, href: `#${name}` }, content);
  document.title = `${t(`step_${current}`)} – Metriglot`;
  $("#app").replaceChildren(
    h(
      "header",
      {},
      h("span", { class: "brand" }, "Metriglot"),
      h("span", {}, label(doc.model)),
      h("span", { class: "muted small" }, status()),
      h(
        "div",
        { class: "tools" },
        changed() && h("button", { type: "button", class: "link", onclick: discard }, t("reset")),
        language,
        server.can_sign_in &&
          (server.admin
            ? h("button", { type: "button", class: "btn", onclick: signOut }, t("sign_out"))
            : h("button", { type: "button", class: "btn", onclick: () => signIn(true) }, t("sign_in"))),
      ),
    ),
    h(
      "div",
      { class: "layout" },
      h(
        "nav",
        { "aria-label": t("steps") },
        h("span", { class: "group" }, t("group_model")),
        STEPS.map((name) => item(name, counter(name))),
        h("span", { class: "group" }, t("group_use")),
        uses().map((name) => item(name, h("span", {}, t(`about_${name}`)))),
      ),
      h(
        "main",
        {},
        h("div", { class: "stack" }, h("h1", {}, t(`${current}_title`)), h("p", { class: "muted" }, t(`${current}_lead`))),
        PAGES[current](),
        index >= 0 &&
          h(
            "div",
            { class: "row end" },
            index > 0 && link(STEPS[index - 1], t("back")),
            index < STEPS.length - 1
              ? link(STEPS[index + 1], t("next", { step: t(`step_${STEPS[index + 1]}`) }), true)
              : link("ask", t("next", { step: t("step_ask") })),
          ),
      ),
    ),
  );
  if (active) document.getElementById(active)?.focus({ preventScroll: true });
  scrollTo(x, y);
}

async function discard() {
  await queue;
  doc = { model: clone(server.published), checks: clone(server.draft.checks) };
  if (server.admin && server.can_store) save();
  else memory("draft", null);
  refreshChecks();
  render();
}

async function signOut() {
  await api("logout", {}).catch(() => {});
  location.reload();
}

function signIn(canCancel) {
  const error = h("p", { class: "note", hidden: true });
  const dialog = h(
    "dialog",
    { "aria-label": t("admin_only") },
    h(
      "form",
      {
        onsubmit: async (e) => {
          e.preventDefault();
          try {
            await api("login", { password: $("#password").value });
            location.reload();
          } catch (x) {
            error.textContent = x.message;
            error.hidden = false;
          }
        },
      },
      h("h2", {}, t("admin_only")),
      field(t("password"), h("input", { type: "password", id: "password", autocomplete: "current-password", required: true })),
      error,
      h(
        "div",
        { class: "row end" },
        canCancel && h("button", { type: "button", class: "btn", onclick: () => dialog.close() }, t("cancel")),
        h("button", { class: "btn primary" }, t("sign_in")),
      ),
    ),
  );
  dialog.addEventListener("cancel", (e) => !canCancel && e.preventDefault());
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

async function start() {
  messages = await (await fetch("i18n.json")).json();
  lang = match(memory("lang") || navigator.language, Object.keys(messages));
  document.documentElement.lang = lang;
  try {
    server = await api("state");
  } catch (e) {
    if (e.code === "SIGN_IN_REQUIRED") return signIn(false);
    $("#app").textContent = t("load_failed", { error: e.message });
    return;
  }
  doc = clone(server.draft);
  if (!server.admin) {
    // A visitor's own changes, as long as they were based on the version still in use.
    try {
      const mine = JSON.parse(memory("draft"));
      if (mine?.version === server.versions[0].version) {
        mine.doc.model = (await api("validate", mine.doc)).model;
        doc = mine.doc;
      }
    } catch {
      memory("draft", null);
    }
  }
  addEventListener("hashchange", () => {
    if (step() === "log") log = null;
    if (step() !== "connect") newKey = null;
    render();
    scrollTo(0, 0);
  });
  render();
  refreshChecks();
}

start();
