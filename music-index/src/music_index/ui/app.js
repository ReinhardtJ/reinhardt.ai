const $ = (selector) => document.querySelector(selector);
const paths = {
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  library: "M4 4v16 M9 4v16 M14 4l5 16",
  music: "M9 17V5l12-2v12 M9 17a3 3 0 1 1-3-3h3 M21 15a3 3 0 1 1-3-3h3",
  review:
    "M9 4H5a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V5a1 1 0 0 0-1-1h-4 M9 3h6v4H9z M8 14l3 3 5-6",
  search: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5",
  reload: "M20 10a8 8 0 0 0-14-4L3 9m0-5v5h5 M4 14a8 8 0 0 0 14 4l3-3m0 5v-5h-5",
  clock: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0 M12 7v5l3 2",
  drive: "M2 14l4-10h12l4 10v5H2z M2 13h20 M6 16h.1 M10 16h.1",
  arrow: "M3 12h17m-6-6 6 6-6 6",
  angle: "M9 5l7 7-7 7",
  folder: "M3 5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v11H3z M3 10h18",
  tag: "M3 3h9l10 10-9 9L3 12z M8.7 8a.7.7 0 1 1-1.4 0 .7.7 0 1 1 1.4 0",
  wave: "M2 10v4m4-8v12m4-15v18m4-12v6m4-9v12m4-8v4",
  shuffle: "M3 6h2c6 0 7 12 13 12h3m-3-3 3 3-3 3 M3 18h2q3 0 5-4m4-5q2-3 4-3h3m-3-3 3 3-3 3",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v3",
  close: "M6 6l12 12M6 18 18 6",
};

function svg(tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}
function icon(name) {
  const el = svg("svg", { viewBox: "0 0 24 24", class: "ico", "aria-hidden": true });
  el.append(svg("path", { d: paths[name] }));
  return el;
}
document.querySelectorAll("[data-icon]").forEach((el) => el.prepend(icon(el.dataset.icon)));

function make(tag, cls = "", ...children) {
  const el = document.createElement(tag);
  el.className = cls;
  el.append(...children);
  return el;
}
function button(cls, click, ...children) {
  const el = make("button", cls, ...children);
  el.onclick = click;
  return el;
}
const text = (tag, value, cls = "") => make(tag, cls, String(value ?? "—"));
const format = (n, decimals = 0) => n.toLocaleString("de-DE", { maximumFractionDigits: decimals });
const size = (n) => (n >= 1e9 ? format(n / 1e9, 2) + " GB" : format(n / 1e6, 1) + " MB");
const percent = (n, total) => (total ? Math.round((n * 100) / total) + " %" : "–");
const rate = (t) => Math.round(t.bitrate_bps / 1000);
const duration = (t) => {
  const n = Math.round(t.duration_seconds);
  return n ? Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0") : "–";
};
const fold = (s) => s.normalize("NFC").toLocaleLowerCase("de");
const originLabels = { yes: "Bestätigt", no: "Kein Original", unknown: "Ungeklärt" };
const tagNames = {
  title: "Titel",
  artist: "Interpret",
  album: "Album",
  album_artist: "Albuminterpret",
  track_number: "Titelnummer",
  disc_number: "Discnummer",
  date: "Datum",
  genre: "Genre",
};
const missing = {
  core: ["Basis-Tags", (t) => ["title", "artist", "album"].some((k) => t.missing_tags.includes(k))],
  ...Object.fromEntries(
    Object.entries(tagNames).map(([k, name]) => [k, [name, (t) => t.missing_tags.includes(k)]]),
  ),
  cover: ["Cover", (t) => !t.has_cover],
  mbid: ["MusicBrainz-ID", (t) => !t.recording_mbid],
};
const quality = {
  lossless: ["Verlustfrei", "teal"],
  high: ["> 192 kb/s", "blue"],
  middle: ["161–192 kb/s", "lime"],
  standard: ["129–160 kb/s", "purple"],
  low: ["≤ 128 kb/s", "orange"],
  unknown: ["Unbekannt", "gray"],
};
function qualityKey(t) {
  if (t.lossless) return "lossless";
  if (!rate(t)) return "unknown";
  return rate(t) > 192 ? "high" : rate(t) > 160 ? "middle" : rate(t) > 128 ? "standard" : "low";
}

let tracks = [],
  local = [],
  covers = [],
  buckets = {},
  page = "",
  filters = {},
  ready = false;
const search = $("#search"),
  dialog = $("dialog"),
  details = $("#details");
const names = { alben: "Alben", uebersicht: "Übersicht", bibliothek: "Bibliothek", pruefliste: "Prüfliste" };
const sum = (key) => local.reduce((n, t) => n + (t[key] || 0), 0);
const present = (t) => t.present;
const imageURL = (t) => "/api/covers/" + t.sha256;

function art(t) {
  const box = make("span", "art", icon("music"));
  if (t.present && t.has_cover) {
    const img = new Image();
    img.loading = "lazy";
    img.alt = "";
    img.src = imageURL(t);
    img.onerror = () => img.remove();
    box.append(img);
  }
  return box;
}
function shuffle(values, seed = Math.random() * 4294967296) {
  const result = [...values];
  for (let i = result.length - 1; i > 0; i--) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    const j = Math.floor((seed / 4294967296) * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}
function showArtwork() {
  const unique = new Map();
  for (const t of local) {
    const key = t.album || t.sha256;
    if (t.has_cover && !unique.has(key)) unique.set(key, t);
  }
  covers = shuffle([...unique.values()], 72);
  const wall = make("div", "wall-grid");
  if (covers.length)
    for (let i = 0; i < 32; i++) {
      const img = new Image();
      img.alt = "";
      img.src = imageURL(covers[i % covers.length]);
      img.onerror = () => (img.style.visibility = "hidden");
      wall.append(img);
    }
  $(".wall").replaceChildren(wall);
  $(".shelf").hidden = !local.length;
  shelf(covers.length >= 39 ? covers.slice(32) : local);
}
function shelf(pool) {
  $("#albums").replaceChildren(
    ...pool.slice(0, 7).map((t) => {
      const tile = button(
        "tile",
        () => openTrack(t),
        art(t),
        text("b", t.display_title),
        text("small", t.artist || "Interpret fehlt"),
      );
      tile.title = t.display_title;
      return tile;
    }),
  );
}
$("#shuffle").onclick = () => shelf(shuffle(covers.length >= 7 ? covers : local));

function meter(n, total) {
  const p = make("progress");
  p.max = total || 1;
  p.value = n;
  p.setAttribute("aria-hidden", "true");
  return p;
}
function bar(key, showCount = false) {
  const [name, test] = missing[key],
    gaps = local.filter(test).length,
    n = local.length - gaps;
  const entry = button(
    "bar",
    () => go("bibliothek", { tag: key }),
    name,
    meter(n, local.length),
    text("b", showCount ? gaps + (gaps === 1 ? " fehlt" : " fehlen") : percent(n, local.length)),
  );
  entry.title = name + " · " + n + " von " + local.length + " vorhanden. Fehlende anzeigen";
  entry.setAttribute("aria-label", entry.title);
  return entry;
}
function availability() {
  const n = local.length;
  const headline = button(
    "summary",
    () => go("bibliothek", { file: "local" }),
    text("b", format(n)),
    "von " + format(tracks.length) + " lokal",
    text("strong", percent(n, tracks.length)),
  );
  const content = [headline, meter(n, tracks.length)];
  for (const [key, name, color] of [
    ["yes", "Bestätigte Originale", "lime"],
    ["no", "Keine Originale", "purple"],
    ["unknown", "Herkunft ungeklärt", "gray"],
  ]) {
    const count = local.filter((t) => t.original === key).length;
    content.push(
      button(
        "pair",
        () => go("bibliothek", { original: key }),
        make("span", "dot " + color),
        name,
        text("b", count),
      ),
    );
  }
  $("#availability").replaceChildren(...content);
}
function qualityChart() {
  const ring = make("div", "ring");
  const chart = svg("svg", { viewBox: "0 0 120 120", "aria-hidden": true });
  const legend = make("div", "legend");
  let offset = 0;
  buckets = {};
  for (const [key, [defaultName, color]] of Object.entries(quality)) {
    const group = local.filter((t) => qualityKey(t) === key);
    if (!group.length) continue;
    const values = new Set(group.map(rate));
    const label =
      values.size === 1 && !["lossless", "unknown"].includes(key) ? rate(group[0]) + " kb/s" : defaultName;
    buckets[key] = label;
    const dot = make("span", "dot " + color);
    legend.append(
      button("quality-row", () => go("bibliothek", { quality: key }), dot, label, text("b", group.length)),
    );
    const part = (group.length * 100) / local.length;
    const gap = part === 100 ? 0 : Math.min(part * 0.25, 0.65);
    const segment = svg("circle", {
      cx: 60,
      cy: 60,
      r: 52,
      fill: "none",
      "stroke-width": 12,
      class: color,
      pathLength: 100,
      "stroke-dasharray": part - gap + " " + (100 - part + gap),
      "stroke-dashoffset": -offset,
    });
    chart.append(segment);
    offset += part;
  }
  ring.append(chart, make("span", "ring-label", text("b", format(local.length)), "Titel"));
  $("#quality").replaceChildren(ring, legend);
  if (!local.length) $("#quality").replaceChildren("Keine lokalen Dateien");
}
function overview() {
  const minutes = Math.round(sum("duration_seconds") / 60);
  for (const [id, value] of Object.entries({
    total: format(tracks.length) + " Titel",
    duration: Math.floor(minutes / 60) + " Std. " + (minutes % 60) + " Min.",
    storage: size(sum("size_bytes")),
  })) {
    const node = $("#" + id);
    node.replaceChildren(icon(node.dataset.icon), value);
  }
  availability();
  $("#coverage").replaceChildren(...["core", "album_artist", "cover", "mbid", "genre"].map((k) => bar(k)));
  qualityChart();
  showArtwork();
}
function go(target, params = {}) {
  if (dialog.open) dialog.close();
  const url = hashFor(target, params);
  if (location.hash === url) route();
  else location.hash = url;
}
function hashFor(target, params) {
  const suffix = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
  return "#" + target + (suffix ? "?" + suffix : "");
}
function route() {
  if (!ready) return;
  if (dialog.open) dialog.close();
  const [target, query] = location.hash.slice(1).split("?");
  page = Object.hasOwn(names, target) ? target : "uebersicht";
  filters = Object.fromEntries(new URLSearchParams(query));
  // Existing bookmarks for individual mix formats now open the combined filter.
  if (["radio_show", "dj_mix", "album_mix", "live_set"].includes(filters.kind)) filters.kind = "mix";
  search.value = filters.q || "";
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === "#" + page) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = names[page] + " · Musikindex";
  $("#home").hidden = page !== "uebersicht";
  $("#discography").hidden = page !== "alben";
  $("#browser").hidden = page === "uebersicht" || page === "alben";
  if (page === "alben") {
    $("#album-type").value = filters.type || "";
    $("#album-availability").value = filters.source || "";
    renderAlbums();
    window.scrollTo(0, 0);
    return;
  }
  if (page !== "uebersicht") {
    $("#page-title").textContent = names[page];
    $("#review-help").hidden = page !== "pruefliste";
    filterControls();
    renderList();
  }
  window.scrollTo(0, 0);
}
function filterControls() {
  const controls = $("#filters");
  controls.replaceChildren();
  const formats = Object.fromEntries([...new Set(local.map((t) => t.format))].sort().map((k) => [k, k]));
  const playlists = Object.fromEntries(tracks.flatMap(t =>
    (t.playlists || []).map(p => [p.id, p.platform + " · " + p.name])));
  const options = [
    ...(Object.keys(research).length ? [["research", "Recherche", {
      all: "Alle recherchierten Titel", matched: "Zugeordnet", review: "Zu prüfen", unknown: "Offen"
    }]] : []),
    ...(Object.keys(hints).length ? [["hints", "Albumangaben", { many: "Mehrere Albumangaben" }]] : []),
    ...(Object.keys(kinds).length ? [["kind", "Alle Inhalte", kindNames]] : []),
    ...(Object.keys(playlists).length ? [["playlist", "Alle Playlists", playlists]] : []),
    [
      "tag",
      "Alle Tags",
      Object.fromEntries(
        Object.entries(missing).map(([k, [name]]) => [k, name + (k === "core" ? " fehlen" : " fehlt")]),
      ),
    ],
    ["original", "Originalstatus", originLabels],
    ["file", "Alle Dateien", { local: "Lokal", missing: "Fehlt lokal", videos: "Videos", ...formats }],
    ["quality", "Audioqualität", buckets],
    [
      "sort",
      filters.playlist ? "Playlist-Reihenfolge" : "Interpret A–Z",
      {
        ...(filters.playlist ? { artist: "Interpret A–Z" } : {}),
        title: "Titel A–Z",
        duration: "Dauer absteigend",
        bitrate: "Bitrate absteigend",
        size: "Größe absteigend",
      },
    ],
  ];
  for (const [key, title, values] of options) {
    const select = make("select");
    select.setAttribute("aria-label", title);
    select.add(new Option(title, ""));
    for (const [k, v] of Object.entries(values)) select.add(new Option(v, k));
    if (Object.hasOwn(values, filters[key])) {
      select.value = filters[key];
      select.className = "active";
    } else delete filters[key];
    select.onchange = () => go(page, { ...filters, [key]: select.value });
    controls.append(select);
  }
  if (options.some(([k]) => filters[k])) controls.append(button("link", () => go(page), "Zurücksetzen"));
}
function libraryRow(t) {
  const subtitle = t.artist || "Interpret fehlt";
  const issue = t.error
    ? "Lesefehler"
    : t.placeholders.length
      ? "Platzhalter: " + t.placeholders.map((k) => tagNames[k]).join(", ")
      : "Fehlt: " +
        t.missing_tags
          .filter((k) => ["title", "artist", "album"].includes(k))
          .map((k) => tagNames[k])
          .join(", ");
  const audio = [t.format, rate(t) ? rate(t) + " kb/s" : ""].join(" · ");
  const row = button(
    "songs",
    () => openTrack(t),
    make(
      "span",
      "song",
      art(t),
      make(
        "span",
        "track-text",
        text("b", (t.playlistPosition ? t.playlistPosition + ". " : "") + t.display_title),
        text("small", t.review ? issue : subtitle, t.review ? "warn" : ""),
      ),
    ),
    text("span", t.album, "clip"),
    text("span", t.sha256 ? audio : "–"),
    text("span", duration(t)),
    text("span", t.present ? "Lokal" : "Fehlt", t.present ? "ok" : "warn"),
    text("span", originLabels[t.original] || "–"),
    icon("angle"),
  );
  row.title = subtitle + " · " + t.display_title;
  return row;
}
const compare = new Intl.Collator("de", { sensitivity: "base", numeric: true });
function renderList() {
  const q = fold(search.value.trim());
  const source = filters.playlist ? tracks.flatMap(t => (t.playlists || [])
    .filter(p => String(p.id) === filters.playlist)
    .map(p => ({ ...t, playlistPosition: p.position }))) : tracks;
  const rows = source.filter((t) => {
    if (filters.hints && !hints[t.id]) return false;
    if (filters.kind && kinds[t.id] !== filters.kind) return false;
    if (filters.research && (!research[t.id] ||
        (filters.research !== "all" && research[t.id].outcome !== filters.research))) return false;
    if (page === "pruefliste" && !t.review) return false;
    if (filters.tag && (!t.present || !missing[filters.tag][1](t))) return false;
    if (filters.original && (!t.present || t.original !== filters.original)) return false;
    if (filters.quality && (!t.present || qualityKey(t) !== filters.quality)) return false;
    const file = filters.file;
    if (file === "missing" && t.present) return false;
    if (
      file &&
      file !== "missing" &&
      (!t.present || !(file === "local" || file === t.format || (file === "videos" && t.is_video)))
    )
      return false;
    return (
      !q || fold([t.artist, t.title, t.album, t.album_artist, t.path, t.recording_mbid, research[t.id]?.canonical_title, research[t.id]?.artist_credit].join(" ")).includes(q)
    );
  });
  const col = { duration: "duration_seconds", bitrate: "bitrate_bps", size: "size_bytes" }[filters.sort];
  rows.sort((a, b) => {
    if (filters.playlist && !filters.sort) return a.playlistPosition - b.playlistPosition;
    if (col) return (b[col] || 0) - (a[col] || 0);
    const order =
      filters.sort === "title"
        ? 0
        : Number(!a.artist) - Number(!b.artist) || compare.compare(a.artist || "", b.artist || "");
    return order || compare.compare(a.display_title, b.display_title);
  });
  $("#rows").replaceChildren(...rows.map(libraryRow));
  $("#results").textContent = format(rows.length) + " Titel";
  $("#empty").hidden = !!rows.length;
}
search.oninput = () => {
  if (!ready) return;
  if (page === "uebersicht") {
    history.pushState(null, "", hashFor("bibliothek", { q: search.value }));
    route();
  } else {
    filters.q = search.value;
    history.replaceState(null, "", hashFor(page, filters));
    if (page === "alben") renderAlbums();
    else renderList();
    window.scrollTo(0, 0);
  }
};
$("#reset").onclick = () => go("bibliothek");
window.addEventListener("hashchange", route);
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !dialog.open && document.activeElement !== search) {
    event.preventDefault();
    search.focus();
  }
});

function drawer(title) {
  $("#dialog-title").textContent = title;
  details.replaceChildren();
  dialog.showModal();
  dialog.scrollTop = 0;
}
$("#close").onclick = () => dialog.close();
dialog.onclick = (e) => {
  if (e.target === dialog && e.clientX < dialog.getBoundingClientRect().left) dialog.close();
};
$("#show-tags").onclick = () => {
  drawer("Tag-Abdeckung");
  details.append(
    text(
      "p",
      "Basis-Tags sind Titel, Interpret und Album. Die Balken zeigen, wie viele lokale Titel die Angaben enthalten. Ein Klick zeigt die Lücken.",
    ),
    make("div", "gaps", ...Object.keys(missing).map((k) => bar(k, true))),
  );
};
function fields(data, raw = false) {
  const dl = make("dl");
  for (const [key, val] of Object.entries(data)) {
    const value = raw ? JSON.stringify(val, null, 2) : val;
    dl.append(
      make(
        "div",
        "field",
        text("dt", key, raw ? "raw" : ""),
        text("dd", value, raw ? "raw" : value ? "" : "warn"),
      ),
    );
  }
  return dl;
}
async function openTrack(t) {
  drawer("Titeldetails");
  details.append(
    make(
      "div",
      "track-intro",
      art(t),
      make(
        "div",
        "",
        text("h2", t.display_title),
        text("p", t.artist || "Interpret fehlt"),
        text("p", t.album || "Album fehlt"),
      ),
    ),
  );
  showResearch(t);
  if (t.error) details.append(text("p", t.error, "warn"));
  if (t.placeholders.length)
    details.append(text("p", "Platzhalter bei " + t.placeholders.map((k) => tagNames[k]).join(", "), "warn"));
  if (t.missing_tags.length)
    details.append(text("p", "Fehlende Tags · " + t.missing_tags.map((k) => tagNames[k]).join(", "), "warn"));
  details.append(
    text("h3", "Verfügbarkeit"),
    fields({
      Datei: t.present ? "Lokal vorhanden" : "Fehlt lokal",
      Original: originLabels[t.original] || "–",
      ...(t.source ? { Quelle: t.source } : {}),
      ...(t.purchased_on ? { Kaufdatum: t.purchased_on } : {}),
    }),
  );
  if (t.playlists?.length) {
    details.append(text("h3", "Playlists"));
    for (const p of t.playlists) {
      const label = p.platform + " · " + p.name + " · Nr. " + p.position;
      const link = text("a", label + (p.url ? " ↗" : " · Ohne Titellink"));
      if (p.url?.startsWith("https://")) {
        link.href = p.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }
      details.append(make("p", "", link));
    }
  }
  if (!t.sha256) return;
  details.append(
    text("h3", "Metadaten"),
    fields({
      ...Object.fromEntries(Object.entries(tagNames).map(([k, name]) => [name, t[k]])),
      Cover: t.has_cover ? "Eingebettet" : "Fehlt",
      "MusicBrainz-ID": t.recording_mbid,
    }),
    text("h3", "Dateidetails"),
    fields({
      Format: [t.format, t.is_video ? "Video" : null, t.codec !== t.format ? t.codec : null]
        .filter(Boolean)
        .join(" · "),
      Dauer: duration(t),
      Bitrate: rate(t) ? rate(t) + " kb/s" : null,
      Abtastrate: t.sample_rate_hz ? format(t.sample_rate_hz) + " Hz" : null,
      ...(t.bit_depth ? { Bittiefe: t.bit_depth + " Bit" } : {}),
      Größe: size(t.size_bytes),
      Pfad: t.path,
      "SHA-256": t.sha256,
      "Index-ID": t.id,
    }),
  );
  const extra = make("div", "", "Tags werden geladen …");
  details.append(extra);
  try {
    const info = await load("/api/tracks/" + t.id);
    if (info.sha256 !== t.sha256) throw Error();
    extra.replaceChildren();
    if (info.paths.length > 1)
      extra.append(text("h3", "Alle Pfade"), ...info.paths.map((path) => text("p", path)));
    extra.append(
      make(
        "details",
        "",
        text("summary", "Alle eingebetteten Tags (" + Object.keys(info.tags).length + ")"),
        fields(info.tags, true),
      ),
    );
  } catch {
    extra.textContent = "Tags nicht verfügbar. Bitte den Index neu laden.";
  }
}

async function load(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error();
  return response.json();
}
let resetRefresh;
async function refresh() {
  const refreshButton = $("#refresh");
  refreshButton.disabled = true;
  clearTimeout(resetRefresh);
  try {
    const data = await load("/api/library");
    tracks = data.tracks;
    indexAlbums(data);
    local = tracks.filter(present);
    $("#review-count").textContent = tracks.filter((t) => t.review).length;
    $("#timestamp").textContent =
      "Indexstand · " +
      new Date(data.modified * 1000).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
    overview();
    $("#status").hidden = true;
    ready = true;
    route();
  } catch (err) {
    console.error(err);
    $("#status").hidden = false;
    $("#status").textContent = "Index konnte nicht geladen werden. Bitte erneut laden.";
  } finally {
    resetRefresh = setTimeout(() => (refreshButton.disabled = false), 450);
  }
}
$("#refresh").onclick = refresh;

const kindNames = { song: "Einzeltitel", mix: "Mix" };
let groups = [], research = {}, kinds = {}, hints = {}, byTrack = new Map(), byId = new Map();
const typeField = $("#album-type"), sourceField = $("#album-availability");
function indexAlbums(data) {
  groups = data.albums || [];
  research = data.research || {};
  kinds = data.kinds || {};
  hints = data.hints || {};
  byId = new Map(tracks.map(t => [t.id, t]));
  byTrack = new Map();
  const types = new Set();
  for (const a of groups) {
    const ids = new Set(a.editions.flatMap(e => e.tracks.map(r => r.track_id)));
    a.members = [...ids].map(id => byId.get(id));
    a.year = a.first_release_date?.slice(0, 4) ||
      a.editions.map(e => e.release_date?.slice(0, 4)).filter(Boolean).sort()[0];
    a.types = (a.kind || "Sonstige").split(" / ");
    for (const type of a.types) types.add(type);
    a.links = a.editions.flatMap(e => e.links);
    for (const id of ids) {
      if (!byTrack.has(id)) byTrack.set(id, []);
      byTrack.get(id).push(a);
    }
  }
  typeField.replaceChildren(new Option("Alle Veröffentlichungen", ""),
    ...[...types].sort().map(type => new Option(type, type)));
  const items = Object.values(research);
  $("#research-summary").textContent = items.filter(r => r.outcome === "matched").length +
    " von " + items.length + " recherchierten Titeln zugeordnet →";
}
$("#research-summary").onclick = () => go("bibliothek", { research: "all" });
typeField.onchange = sourceField.onchange = () => go("alben", {
  q: search.value, type: typeField.value, source: sourceField.value,
});
function albumArt(a) {
  const box = make("span", "art album-art", icon("music"));
  if (a.group_mbid) {
    const img = new Image();
    img.alt = "";
    img.loading = "lazy";
    img.src = "/api/album-covers/" + encodeURIComponent(a.group_mbid);
    img.onerror = () => img.remove();
    box.append(img);
  }
  return box;
}
function renderAlbums() {
  const query = fold(search.value.trim());
  const visible = groups.filter(a => {
    if (typeField.value && !a.types.includes(typeField.value)) return false;
    if (sourceField.value === "stream" && !a.links.some(l => l.provider === "TIDAL" && l.url)) return false;
    if (sourceField.value === "offers" && !a.links.some(l => l.kind !== "stream" && l.url)) return false;
    return fold([a.title, a.artist, ...a.editions.map(e => e.title),
      ...a.members.flatMap(t => [t.artist, t.display_title])].join(" ")).includes(query);
  });
  const n = visible.reduce((count, a) => count + a.editions.length, 0);
  $("#album-total").textContent = visible.length + (visible.length === 1 ? " Album" : " Alben") +
    " · " + n + (n === 1 ? " Ausgabe" : " Ausgaben");
  const grid = $("#album-grid");
  grid.replaceChildren();
  if (!visible.length) grid.append(text("p", "Keine passenden Alben."));
  for (const a of visible) {
    const kind = a.types.includes("Compilation") ? "Compilation" : a.types[0];
    const tile = button("tile album-tile", () => openAlbum(a), albumArt(a),
      text("b", a.title), text("small", a.artist),
      text("small", [kind, a.year, a.members.length + " im Index"].filter(Boolean).join(" · ")));
    tile.title = a.title + " · " + a.artist;
    grid.append(tile);
  }
}
function external(label, url) {
  const el = text("a", label + " ↗", "reference");
  if (url?.startsWith("https://")) {
    el.href = url;
    el.target = "_blank";
    el.rel = "noopener noreferrer";
  }
  return el;
}
function showLinks(links, prefix = "") {
  for (const l of links) {
    if (!l.url) continue;
    const label = { stream: "Streaming", purchase: "Kaufen", free: "Gratis-Download",
      name_your_price: "Preis selbst wählen" }[l.kind];
    const note = l.status === "uncertain" ? " · Region ungeprüft" : "";
    const el = external(prefix + l.provider + " · " + label + note, l.url);
    el.title = "Quelle " + l.source + " · " + l.checked_at;
    details.append(el);
  }
}
function openAlbum(a) {
  drawer("Albumdetails");
  details.append(make("div", "track-intro", albumArt(a), make("div", "",
    text("h2", a.title), text("p", a.artist), text("p", [a.kind, a.year].filter(Boolean).join(" · ")))),
    fields({ "Im Index": String(a.members.length), Lokal: String(a.members.filter(present).length),
      "Original bestätigt": String(a.members.filter(t => t.original === "yes").length) }));
  if (a.group_mbid) details.append(external("MusicBrainz", "https://musicbrainz.org/release-group/" + a.group_mbid));
  for (const e of a.editions) {
    const caption = [e.country, e.release_date, e.format, e.total_tracks && e.total_tracks + " Titel"]
      .filter(Boolean).join(" · ");
    details.append(text("h3", e.title), text("p", caption));
    for (const r of e.tracks) {
      const t = byId.get(r.track_id);
      details.append(button("edition-entry", () => openTrack(t), text("span", r.disc + "." + (r.number || r.position)),
        text("b", t.display_title), icon("angle")));
    }
    showLinks(e.links);
    if (e.release_mbid) details.append(external("Ausgabe auf MusicBrainz", "https://musicbrainz.org/release/" + e.release_mbid));
  }
}
function showResearch(t) {
  if (hints[t.id]) {
    const notes = make("details", "", text("summary", "Albumangaben aus den Quellen"));
    for (const name of hints[t.id]) notes.append(text("p", name));
    details.append(notes);
  }
  const r = research[t.id];
  if (!r) return;
  const state = { matched: "Zugeordnet", review: "Zu prüfen", unknown: "Offen", error: "Fehler", rejected: "Verworfen" };
  details.append(text("h3", "Recherche · " + state[r.outcome]),
    text("p", r.cohort + " · " + r.reason));
  if (r.recording_mbid) {
    details.append(external(r.artist_credit + " – " + r.canonical_title, "https://musicbrainz.org/recording/" + r.recording_mbid));
  } else {
    for (const c of r.candidates) details.append(external(c.artist + " – " + c.title +
      " · " + duration({ duration_seconds: c.seconds }), "https://musicbrainz.org/recording/" + c.mbid));
  }
  showLinks(r.links);
  const related = byTrack.get(t.id) || [];
  if (related.length) details.append(text("h3", "Veröffentlichungen"));
  for (const a of related) {
    details.append(button("edition-entry", () => openAlbum(a), albumArt(a),
      text("b", a.title), icon("angle")));
    for (const e of a.editions) {
      if (e.tracks.some(row => row.track_id === t.id)) showLinks(e.links, "Album · ");
    }
  }
}
refresh();
