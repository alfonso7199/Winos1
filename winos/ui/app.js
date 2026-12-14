"use strict";
const $ = (s) => document.querySelector(s);
const H = { "X-Winos-Pc": "1", "Content-Type": "application/json" };
let T = {}, state = null, lastRev = -1, seenRows = new Set(), firstRender = true, lang = "en";

const t = (k, vars) => (T[k] || k).replace(/\{(\w+)\}/g, (_, v) => (vars && v in vars ? vars[v] : ""));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n).padStart(3, "0");
function size(n) {
  const nf = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
  if (n < 1024) return n + " B";
  const u = ["KB", "MB", "GB"]; let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < 2);
  return nf.format(n) + " " + u[i];
}
function clock(ts) {
  const d = new Date(ts * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString(lang, { day: "numeric", month: "short" });
}
function ago(ts) {
  const s = Math.max(0, state.now - ts);
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
  if (s < 45) return t("now");
  if (s < 3600) return rtf.format(-Math.round(s / 60), "minute");
  if (s < 86400) return rtf.format(-Math.round(s / 3600), "hour");
  return rtf.format(-Math.round(s / 86400), "day");
}
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: H, body: JSON.stringify(body || {}) });
  return r.json().catch(() => ({}));
}

// ---------------------------------------------------------------- textos
async function loadStrings() {
  const d = await (await fetch("/app/strings")).json();
  T = d.strings; lang = d.lang;
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
  document.querySelectorAll("[data-t-title]").forEach((el) => { el.title = t(el.dataset.tTitle); });
}

// ---------------------------------------------------------------- render
function render() {
  const s = state;
  const dev = s.devices[0];
  const online = dev && dev.online;
  $("#barStatus").innerHTML = online ? `<span class="led on"></span>${esc(t("status_online"))}` : "";
  if (!dev) {
    $("#devStatus").textContent = t("no_iphone_status");
    $("#devName").classList.add("empty");
    $("#devName").textContent = t("no_iphone");
    $("#devName").classList.add("empty");
    $("#devMeta").textContent = "";
  } else {
    $("#devStatus").innerHTML = online ? `<span class="led on" style="display:inline-block;margin-right:7px"></span>${esc(t("connected_now"))}`
      : esc(t("last_seen", { when: ago(dev.last_seen) }));
    $("#devName").textContent = dev.name;
    $("#devName").classList.remove("empty");
    $("#devMeta").textContent = s.devices.length > 1 ? t("more_devices", { n: s.devices.length - 1 }) : (s.network.ips[0] || "");
  }
  $("#clipSwitch").classList.toggle("on", s.settings.clipboard_sync);
  $("#clipSwitch").setAttribute("aria-checked", s.settings.clipboard_sync);
  $("#autoSwitch").classList.toggle("on", s.settings.autostart);
  $("#saveDir").textContent = s.settings.save_dir;
  $("#version").textContent = "Winos " + s.version;
  if (document.activeElement !== $("#pcName")) $("#pcName").value = s.pc.name;
  renderPair();
  if (s.rev === lastRev) return;
  lastRev = s.rev;
  renderLog();
  renderDevices();
}

function renderLog() {
  const rows = state.history;
  if (!rows.length) {
    $("#log").innerHTML = `<div class="log-empty">${esc(state.devices.length ? t("log_empty") : t("log_empty_unpaired"))}</div>`;
    return;
  }
  $("#log").innerHTML = rows.map((h) => {
    const isNew = !firstRender && !seenRows.has(h.n);
    seenRows.add(h.n);
    const out = h.direction === "out";
    let sub;
    if (h.kind === "file") {
      sub = out ? (h.status === "delivered" ? t("delivered_to", { device: h.device || "iPhone" }) : t("waiting_iphone"))
                : `${size(h.size)} · ${t("from_device", { device: h.device || "iPhone" })}`;
    } else sub = h.kind === "link" ? t("link_copied") : t("text_copied");
    const arrow = out ? `<span class="arrow-out">↑</span>` : `<span class="arrow-in">↓</span>`;
    const clickable = h.path || h.kind !== "file";
    return `<div class="row ${clickable ? "clickable" : ""} ${isNew ? "new" : ""}" data-n="${h.n}">
      <span class="row-n">${pad(h.n)}</span>
      <div style="min-width:0"><div class="row-name">${esc(h.name)}</div><div class="row-sub mono">${arrow} ${esc(sub)}</div></div>
      <span class="row-time">${clock(h.time)}</span></div>`;
  }).join("");
  firstRender = false;
}

function renderDevices() {
  const box = $("#devices");
  if (!state.devices.length) { box.innerHTML = `<div class="sub">${esc(t("no_devices"))}</div>`; return; }
  box.innerHTML = state.devices.map((d) => `<div class="dev"><div><b>${esc(d.name)}</b>
    <span class="sub">${esc(d.online ? t("connected_now_lower") : t("last_seen_lower", { when: ago(d.last_seen) }))}</span></div>
    <button class="btn ghost" data-unpair="${esc(d.id)}">${esc(t("forget"))}</button></div>`).join("");
}

let pairShown = null;
function renderPair() {
  const p = state.pairing;
  $("#btnPair").hidden = state.devices.length > 0;
  if (!p) { $("#pair").hidden = true; pairShown = null; return; }
  $("#pair").hidden = false;
  if (pairShown !== p.qr) { pairShown = p.qr; $("#pairQr").innerHTML = p.qr; }  // SVG generado por el propio PC
  const left = Math.max(0, p.expires - state.now);
  $("#pairMeter").style.width = (left / p.ttl * 100) + "%";
}
const startPairing = () => post("/api/pc/pair/new").then(poll);
$("#btnPair").onclick = startPairing;
$("#btnPair2").onclick = () => { $("#viewSettings").hidden = true; $("#viewMain").hidden = false; startPairing(); };
$("#pairCancel").onclick = () => post("/api/pc/pair/cancel").then(poll);

// ---------------------------------------------------------------- acciones
$("#btnMin").onclick = () => window.pywebview && pywebview.api.minimize();
$("#btnClose").onclick = () => window.pywebview && pywebview.api.hide();
$("#clipSwitch").onclick = () => post("/api/pc/settings", { clipboard_sync: !state.settings.clipboard_sync }).then(poll);
$("#autoSwitch").onclick = () => post("/api/pc/settings", { autostart: !state.settings.autostart }).then(poll);
$("#btnSettings").onclick = () => { $("#viewMain").hidden = true; $("#viewSettings").hidden = false; };
$("#btnBack").onclick = () => { $("#viewSettings").hidden = true; $("#viewMain").hidden = false; };
$("#btnFolder").onclick = () => post("/api/pc/settings", { choose_folder: true }).then(poll);
$("#btnOpenFolder").onclick = () => post("/api/pc/open", { folder: true });
$("#btnQuit").onclick = () => post("/api/pc/quit");
$("#pcName").addEventListener("change", (e) => post("/api/pc/settings", { pc_name: e.target.value }).then(poll));
$("#pcName").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });

document.addEventListener("click", async (e) => {
  const un = e.target.closest("[data-unpair]");
  if (un) { await post("/api/pc/unpair", { id: un.dataset.unpair }); return poll(); }
  const row = e.target.closest(".row.clickable");
  if (!row) return;
  const h = state.history.find((x) => x.n === +row.dataset.n);
  if (!h) return;
  if (h.kind === "file") post("/api/pc/open", { path: h.path, reveal: h.direction === "out" });
  else { await post("/api/pc/copy", { n: h.n }); row.querySelector(".row-sub").textContent = t("copied"); }
});

// arrastrar y soltar
const drop = $("#drop");
drop.addEventListener("click", async (e) => {
  e.preventDefault();
  if (window.pywebview) { drop.classList.add("busy"); await pywebview.api.pick_files(); drop.classList.remove("busy"); poll(); }
  else $("#pick").click();
});
$("#pick").onchange = (e) => { sendFiles(e.target.files); e.target.value = ""; };
let dragDepth = 0;
document.addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; drop.classList.add("over"); });
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; drop.classList.remove("over"); } });
document.addEventListener("drop", (e) => { e.preventDefault(); dragDepth = 0; drop.classList.remove("over"); sendFiles(e.dataTransfer.files); });
async function sendFiles(files) {
  if (!files || !files.length) return;
  drop.classList.add("busy");
  for (const f of files) {
    await fetch("/api/pc/upload", { method: "POST", body: f,
      headers: { "X-Winos-Pc": "1", "X-Filename": encodeURIComponent(f.name), "Content-Type": f.type || "application/octet-stream" } });
  }
  drop.classList.remove("busy");
  poll();
}

// ---------------------------------------------------------------- bucle
async function poll() {
  try {
    state = await (await fetch("/api/pc/state")).json();
    render();
  } catch (e) { /* el servidor se está cerrando */ }
}
// Con la ventana oculta no se pregunta nada al servidor: cero trabajo en segundo plano.
let timer = null;
window.winosResume = () => { if (!timer) { poll(); timer = setInterval(poll, 1000); } };
window.winosPause = () => { clearInterval(timer); timer = null; };
document.addEventListener("visibilitychange", () => (document.hidden ? winosPause() : winosResume()));
loadStrings().then(() => { if (location.hash !== "#bg") winosResume(); else poll(); });
