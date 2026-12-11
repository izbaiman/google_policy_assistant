"use strict";

// ---------------------------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------------------------
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fileUrl = (p) => `/api/file?path=${encodeURIComponent(p)}`;

async function api(path, opts = {}) {
  const init = { ...opts, headers: { "X-Playaudit": "1", ...(opts.headers || {}) } };
  if (opts.json !== undefined) {
    init.method = init.method || "POST";
    init.body = JSON.stringify(opts.json);
    init.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
  return data;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("error", isError);
  t.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), isError ? 7000 : 3500);
}

function timeAgo(ts) {
  if (!ts) return "";
  const s = Math.round(Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleString();
}

const state = {
  status: {}, devices: [], avds: [], images: [], starting: [],
  serial: localStorage.getItem("serial") || "",
  live: true, currentJob: null, jobPoll: null, report: null, detail: null,
  sevFilter: "ALL", search: "", lightbox: { shots: [], i: 0 },
  checklist: null, checklistSave: Promise.resolve(),
};

// ---------------------------------------------------------------------------------------------
// Tool status
// ---------------------------------------------------------------------------------------------
async function loadStatus() {
  try {
    state.status = await api("/api/status");
  } catch { return; }
  const s = state.status;
  const chips = [
    ["adb", s.adb], ["Emulator", s.emulator], ["uiautomator2", s.uiautomator2], ["mitmproxy", s.mitmdump],
    ["bundletool", s.bundletool && s.java], ["Ollama", s.ollama], ["Claude API", s.anthropic && s.claude_key],
  ];
  $("#toolChips").innerHTML = chips.map(([n, ok]) =>
    `<span class="chip ${ok ? "ok" : "bad"}" title="${ok ? "available" : "not found"}"><span class="d"></span>${n}</span>`).join("");
  const models = (s.ollama_models || []).join(", ");
  const chipEls = $("#toolChips").children;
  if (models) chipEls[chipEls.length - 2].title = `models: ${models}`;
  chipEls[chipEls.length - 1].title = !s.anthropic ? "optional: pip install anthropic"
    : s.claude_key ? "API key found" : "optional: no ANTHROPIC_API_KEY set";
  updateAiHint();
}

function updateAiHint() {
  const mode = $("#aiMode").value, s = state.status;
  const local = (s.ollama_models || []).filter((m) => !m.endsWith(":cloud"));
  $("#aiHint").textContent = mode === "ollama"
    ? (s.ollama ? `Reviews screenshots and listing text with your local models (${local.join(", ") || "none pulled"}). Nothing leaves this PC.`
      : "Ollama is not running, so the AI review will be skipped. Start Ollama to use it.")
    : mode === "claude"
      ? (!s.anthropic ? "Not installed. Run: pip install anthropic"
        : `Screenshots and listing text are sent to Anthropic and billed to your account.${s.claude_key ? "" : " No ANTHROPIC_API_KEY is set: set it (or run `ant auth login`) before starting this app."}`)
      : "No AI. Only rule checks, your checklist answers and the store listing checks.";
}
$("#aiMode").value = localStorage.getItem("aiMode") || "ollama";
$("#aiMode").addEventListener("change", (e) => { localStorage.setItem("aiMode", e.target.value); updateAiHint(); });

// ---------------------------------------------------------------------------------------------
// Devices / AVDs
// ---------------------------------------------------------------------------------------------
async function loadDevices() {
  let data;
  try { data = await api("/api/devices"); } catch (e) { return; }
  Object.assign(state, { devices: data.devices, avds: data.avds, images: data.images, starting: data.starting });
  const online = state.devices.filter((d) => d.state === "device");
  if (!online.find((d) => d.serial === state.serial)) state.serial = online[0]?.serial || "";
  const label = (d) => `${d.avd || d.model || d.serial} (${d.serial})${d.booted ? "" : " – booting"}`;
  const opts = online.length ? online.map((d) => `<option value="${esc(d.serial)}">${esc(label(d))}</option>`).join("")
    : `<option value="">No running device</option>`;
  for (const sel of [$("#deviceSelect"), $("#jobDevice")]) {
    const keep = sel.value;
    sel.innerHTML = opts;
    sel.value = online.find((d) => d.serial === keep) ? keep : state.serial;
  }
  renderAvds();
}

function renderAvds() {
  const running = new Set(state.devices.map((d) => d.avd).filter(Boolean));
  const list = $("#avdList");
  if (!state.status.emulator) {
    list.innerHTML = `<li class="warn">Android Emulator is not installed. Install it in Android Studio › SDK Manager › SDK Tools.</li>`;
  } else if (!state.avds.length) {
    list.innerHTML = `<li class="muted">No virtual devices yet. Create one below.</li>`;
  } else {
    list.innerHTML = state.avds.map((a) => {
      const isRunning = running.has(a.name);
      const isStarting = state.starting.includes(a.name) && !isRunning;
      const meta = `${esc(a.target)} · ${esc(a.abi)} · ${esc(a.screen)}${a.play_store ? " · Play Store" : ""}`;
      const warn = a.image_installed ? "" : `<div class="warn">System image not installed: ${esc(a.image)}</div>`;
      const btn = isRunning ? `<span class="chip ok"><span class="d"></span>Running</span>`
        : isStarting ? `<span class="chip"><span class="spinner"></span>&nbsp;Booting</span>`
        : `<button class="btn small" data-start="${esc(a.name)}" ${a.image_installed ? "" : "disabled"}>Start</button>`;
      return `<li><div class="grow"><div class="name">${esc(a.name)}</div><div class="meta">${meta}</div>${warn}</div>${btn}</li>`;
    }).join("");
  }
  const imgSel = $("#avdImage");
  imgSel.innerHTML = state.images.length
    ? state.images.map((i) => `<option value="${esc(i.id)}">${esc(i.api)} · ${esc(i.tag)} · ${esc(i.abi)}</option>`).join("")
    : `<option value="">No system images installed</option>`;
  $("#createAvd").disabled = !state.images.length;
  $("#imageHint").textContent = state.images.length
    ? "Tip: pick a 'google_apis' image (not 'playstore'). It allows adb root, which you need to install the mitmproxy certificate."
    : "Install a system image first: Android Studio › SDK Manager › SDK Platforms › Show Package Details › e.g. 'Google APIs Intel x86_64 Atom System Image'.";
}

$("#avdList").addEventListener("click", async (e) => {
  const name = e.target.dataset.start;
  if (!name) return;
  e.target.disabled = true;
  try {
    const r = await api("/api/emulator/start", { json: { name, writable_system: $("#writableSystem").checked } });
    toast(r.message);
    state.starting.push(name);
    renderAvds();
  } catch (err) { toast(err.message, true); e.target.disabled = false; }
});

$("#createAvd").addEventListener("click", async () => {
  try {
    const r = await api("/api/emulator/create", { json: { name: $("#avdName").value.trim(), image: $("#avdImage").value, device: $("#avdDevice").value } });
    toast(r.message);
    loadDevices();
  } catch (err) { toast(err.message, true); }
});

$("#refreshDevices").addEventListener("click", () => { loadDevices(); toast("Refreshing devices…"); });
$("#deviceSelect").addEventListener("change", (e) => { state.serial = e.target.value; localStorage.setItem("serial", state.serial); });
$("#stopEmu").addEventListener("click", async () => {
  if (!state.serial) return toast("No device selected", true);
  try { toast((await api("/api/emulator/stop", { json: { serial: state.serial } })).message); setTimeout(loadDevices, 2500); }
  catch (err) { toast(err.message, true); }
});

// ---------------------------------------------------------------------------------------------
// Live screen: polling screenshots, click = tap, drag = swipe
// ---------------------------------------------------------------------------------------------
const screenImg = $("#screen");
let lastObjectUrl = null;
async function screenLoop() {
  let delay = 400;
  const online = state.devices.some((d) => d.serial === state.serial && d.state === "device");
  if (state.live && state.serial && online && !document.hidden) {
    try {
      const res = await fetch(`/api/screen?serial=${encodeURIComponent(state.serial)}&t=${Date.now()}`);
      if (res.ok) {
        const url = URL.createObjectURL(await res.blob());
        screenImg.src = url;
        if (lastObjectUrl) URL.revokeObjectURL(lastObjectUrl);
        lastObjectUrl = url;
        $("#screenEmpty").classList.add("hidden");
        $("#liveDot").classList.add("on");
      } else { delay = 1500; markScreenOffline("Device is still booting…"); }
    } catch { delay = 2000; }
  } else {
    delay = 1000;
    if (!online) markScreenOffline();
    $("#liveDot").classList.remove("on");
  }
  setTimeout(screenLoop, delay);
}
function markScreenOffline(msg) {
  $("#liveDot").classList.remove("on");
  if (msg) {
    $("#screenEmpty").innerHTML = `<strong>${esc(msg)}</strong>`;
  } else {
    $("#screenEmpty").innerHTML = `<strong>No device running</strong><span>Start a virtual device below. Its screen shows here. Click to tap, drag to swipe.</span>`;
    screenImg.removeAttribute("src");
  }
  $("#screenEmpty").classList.remove("hidden");
}

function toDevice(evt) {
  const r = screenImg.getBoundingClientRect();
  const nw = screenImg.naturalWidth, nh = screenImg.naturalHeight;
  if (!nw || !nh) return null;
  // object-fit: contain -> compute the drawn image area inside the element box
  const scale = Math.min(r.width / nw, r.height / nh);
  const dw = nw * scale, dh = nh * scale;
  const ox = r.left + (r.width - dw) / 2, oy = r.top + (r.height - dh) / 2;
  const x = (evt.clientX - ox) / scale, y = (evt.clientY - oy) / scale;
  if (x < 0 || y < 0 || x > nw || y > nh) return null;
  return { x: Math.round(x), y: Math.round(y), cx: evt.clientX - r.left, cy: evt.clientY - r.top };
}
let downAt = null;
screenImg.addEventListener("mousedown", (e) => { downAt = { p: toDevice(e), t: Date.now() }; e.preventDefault(); });
screenImg.addEventListener("mouseup", async (e) => {
  const up = toDevice(e);
  if (!downAt?.p || !up) return;
  const d = downAt.p; downAt = null;
  const moved = Math.hypot(up.x - d.x, up.y - d.y);
  const payload = moved > 25
    ? { serial: state.serial, type: "swipe", x1: d.x, y1: d.y, x2: up.x, y2: up.y, ms: 300 }
    : { serial: state.serial, type: "tap", x: d.x, y: d.y };
  const m = $("#tapMarker");
  m.style.left = `${up.cx + 9}px`; m.style.top = `${up.cy + 9}px`;
  m.classList.remove("show"); void m.offsetWidth; m.classList.add("show");
  try { await api("/api/input", { json: payload }); } catch (err) { toast(err.message, true); }
});
$$("[data-key]").forEach((b) => b.addEventListener("click", async () => {
  if (!state.serial) return toast("No device selected", true);
  try { await api("/api/input", { json: { serial: state.serial, type: "key", key: b.dataset.key } }); }
  catch (err) { toast(err.message, true); }
}));
async function sendText() {
  const text = $("#textInput").value;
  if (!text || !state.serial) return;
  try { await api("/api/input", { json: { serial: state.serial, type: "text", text } }); $("#textInput").value = ""; }
  catch (err) { toast(err.message, true); }
}
$("#sendText").addEventListener("click", sendText);
$("#textInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendText(); });
$("#liveToggle").addEventListener("change", (e) => { state.live = e.target.checked; });
$("#installBtn").addEventListener("click", async () => {
  const target = currentTarget();
  if (!target) return toast("Choose a build first", true);
  if (!state.serial) return toast("Start a device first", true);
  const btn = $("#installBtn");
  btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Installing…`;
  try { toast((await api("/api/install", { json: { serial: state.serial, target } })).message); }
  catch (err) { toast(err.message, true); }
  finally { btn.disabled = false; btn.textContent = "Install & launch build"; }
});

// ---------------------------------------------------------------------------------------------
// Build target: uploads + path
// ---------------------------------------------------------------------------------------------
async function loadUploads(select) {
  const { uploads } = await api("/api/uploads");
  const sel = $("#targetSelect");
  sel.innerHTML = `<option value="">— choose an uploaded build —</option>` +
    uploads.map((u) => `<option value="${esc(u.name)}">${esc(u.name)} (${(u.size / 1048576).toFixed(1)} MB)</option>`).join("");
  if (select) sel.value = select;
}
function currentTarget() { return $("#targetPath").value.trim() || $("#targetSelect").value; }

$("#fileInput").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const bar = $("#uploadProgress");
  bar.classList.remove("hidden");
  const xhr = new XMLHttpRequest();
  xhr.open("POST", `/api/upload?name=${encodeURIComponent(file.name)}`);
  xhr.setRequestHeader("X-Playaudit", "1");
  xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) bar.firstElementChild.style.width = `${(ev.loaded / ev.total) * 100}%`; };
  xhr.onload = async () => {
    bar.classList.add("hidden"); bar.firstElementChild.style.width = "0";
    let data = {};
    try { data = JSON.parse(xhr.responseText); } catch { /* ignore */ }
    if (xhr.status !== 200) return toast(data.error || "Upload failed", true);
    $("#targetPath").value = "";
    await loadUploads(data.name);
    toast(`Uploaded ${data.name}`);
  };
  xhr.onerror = () => { bar.classList.add("hidden"); toast("Upload failed", true); };
  xhr.send(file);
  e.target.value = "";
});

// ---------------------------------------------------------------------------------------------
// Configs
// ---------------------------------------------------------------------------------------------
async function loadConfigs(select) {
  const { configs } = await api("/api/configs");
  const sel = $("#configSelect");
  sel.innerHTML = configs.map((c) => `<option value="${esc(c.path)}">${esc(c.name)}</option>`).join("");
  const saved = select || localStorage.getItem("config");
  if (saved && configs.find((c) => c.path === saved)) sel.value = saved;
}
$("#configSelect").addEventListener("change", (e) => { localStorage.setItem("config", e.target.value); loadChecklist(); });
$("#editConfigBtn").addEventListener("click", async () => {
  try {
    const pair = await api(`/api/config?path=${encodeURIComponent($("#configSelect").value)}`);
    $("#cfgText").value = pair.config;
    $("#dsText").value = pair.data_safety;
    const base = pair.path.split(/[\\/]/).pop().replace(/\.json$/, "");
    $("#cfgName").value = base.startsWith("sample_") ? "my_app" : base;
    $("#cfgError").textContent = "";
    openModal("#configModal");
  } catch (err) { toast(err.message, true); }
});
$("#saveConfig").addEventListener("click", async () => {
  for (const [id, label] of [["#cfgText", "app_config.json"], ["#dsText", "data_safety.json"]]) {
    const v = $(id).value.trim();
    if (!v && id === "#dsText") continue;
    try { JSON.parse(v); } catch (e) { $("#cfgError").textContent = `${label}: ${e.message}`; return; }
  }
  try {
    const r = await api("/api/config", { json: { name: $("#cfgName").value.trim(), config: $("#cfgText").value, data_safety: $("#dsText").value } });
    await loadConfigs(r.path);
    localStorage.setItem("config", r.path);
    closeModals();
    toast("Config saved");
    loadChecklist();
  } catch (err) { $("#cfgError").textContent = err.message; }
});

// ---------------------------------------------------------------------------------------------
// Run audit
// ---------------------------------------------------------------------------------------------
const MODE_HINTS = {
  static: "Scans the build file only. No emulator needed.",
  dynamic: "Installs the app on the selected device, crawls it, and captures its traffic.",
  full: "Static scan + emulator crawl + traffic capture.",
  policy: "No build needed. Uses your checklist answers, store listing and screenshots.",
};
$$("input[name=mode]").forEach((r) => r.addEventListener("change", () => {
  const mode = $("input[name=mode]:checked").value;
  $("#modeHint").textContent = MODE_HINTS[mode];
  $("#dynamicOptions").classList.toggle("hidden", mode === "static" || mode === "policy");
}));

$("#runBtn").addEventListener("click", async () => {
  const mode = $("input[name=mode]:checked").value;
  const target = currentTarget();
  const needsDevice = mode === "dynamic" || mode === "full";
  const needsBuild = mode === "static" || mode === "full" || (mode === "dynamic" && !$("#skipInstall").checked);
  if (!target && needsBuild) return toast("Choose or upload a build first", true);
  if (needsDevice && !$("#jobDevice").value) return toast("Start a device first (Emulator panel)", true);
  const ai = $("#aiMode").value;
  const params = {
    target: mode === "policy" ? "" : target, mode, config: $("#configSelect").value,
    serial: needsDevice ? $("#jobDevice").value : "",
    proxy: $("#proxyMode").value, game_mode: $("#gameMode").value, ai, no_llm: ai === "off",
    skip_install: $("#skipInstall").checked,
  };
  const btn = $("#runBtn");
  btn.disabled = true;
  try {
    const { id } = await api("/api/jobs", { json: params });
    toast("Audit started");
    await loadJobs();
    openJob(id);
    switchTab("log");
  } catch (err) { toast(err.message, true); }
  finally { btn.disabled = false; }
});

$("#cancelJob").addEventListener("click", async () => {
  if (!state.currentJob) return;
  try { await api(`/api/jobs/${state.currentJob}/cancel`, { method: "POST" }); toast("Audit cancelled"); }
  catch (err) { toast(err.message, true); }
});

// ---------------------------------------------------------------------------------------------
// Jobs / history
// ---------------------------------------------------------------------------------------------
async function loadJobs() {
  const { jobs } = await api("/api/jobs");
  const list = $("#jobList");
  if (!jobs.length) { list.innerHTML = `<li class="muted">No audits yet.</li>`; return; }
  list.innerHTML = jobs.map((j) => {
    const badge = j.status === "running" ? `<span class="badge running"><span class="spinner"></span></span>`
      : j.verdict ? `<span class="badge ${j.verdict}">${j.verdict}</span>`
      : `<span class="badge ${esc(j.status)}">${esc(j.status === "cancelled" ? "STOP" : "ERR")}</span>`;
    const name = j.package || (j.params?.target || "").split(/[\\/]/).pop() || (j.params?.mode === "policy" ? "Checklist audit" : "audit");
    const counts = j.counts ? ` · ${j.counts.BLOCK} block · ${j.counts.WARN} warn` : "";
    return `<li class="job ${j.id === state.currentJob ? "active" : ""}" data-job="${esc(j.id)}">${badge}
      <span class="jtitle">${esc(name)}</span><span class="jmeta">${esc(j.params?.mode || "")} · ${timeAgo(j.started)}${counts}</span></li>`;
  }).join("");
}
$("#jobList").addEventListener("click", (e) => {
  const li = e.target.closest("[data-job]");
  if (li) { openJob(li.dataset.job); switchTab("violations"); }
});

async function openJob(id) {
  state.currentJob = id;
  clearTimeout(state.jobPoll);
  $$("#jobList .job").forEach((li) => li.classList.toggle("active", li.dataset.job === id));
  await refreshJob();
}

async function refreshJob() {
  const id = state.currentJob;
  if (!id) return;
  let detail;
  try { detail = await api(`/api/jobs/${id}`); } catch (err) { toast(err.message, true); return; }
  if (id !== state.currentJob) return;
  state.detail = detail;
  const log = $("#logView");
  const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
  log.textContent = (detail.log || []).join("\n");
  if (atBottom) log.scrollTop = log.scrollHeight;
  const running = detail.status === "running";
  $("#cancelJob").classList.toggle("hidden", !running);
  $("#downloadMd").classList.toggle("hidden", !detail.report);
  $("#downloadMd").href = `/api/report.md?job=${encodeURIComponent(id)}`;
  renderReport(detail);
  renderEvidence(detail);
  if (running) {
    state.jobPoll = setTimeout(refreshJob, 1500);
  } else {
    loadJobs();
    if (detail.report && $(".tab.active").dataset.tab === "log") switchTab("violations");
  }
}

// ---------------------------------------------------------------------------------------------
// Report rendering
// ---------------------------------------------------------------------------------------------
const SOURCE_NOTE = {
  static: "Found inside the build file. No screen involved.",
  config: "Found in your app configuration.",
  network: "Found in network traffic. Run a dynamic or full audit to see the screen that sent it.",
  runtime: "No screenshot was captured for this step.",
  listing: "Found in your store listing.",
  checklist: "From your own checklist answer.",
  ai: "Flagged by the AI review. It can be wrong: check it yourself before acting.",
};
const SEV_LABEL = { ALL: "All", BLOCK: "Block", WARN: "Warn", REVIEW: "AI review", "WITH SCREENSHOT": "With screenshot" };

function renderReport(detail) {
  const r = detail.report;
  $("#emptyState").classList.toggle("hidden", !!r || detail.status === "running");
  $("#reportView").classList.toggle("hidden", !r && detail.status !== "running");
  const banner = $("#verdictBanner");
  if (!r) {
    if (detail.status === "running") {
      banner.className = "verdict running";
      banner.innerHTML = `<div class="big"><span class="spinner"></span></div><div class="text"><b>Audit running…</b><span class="sub">Follow progress in the Log tab. The emulator view shows the crawl live.</span></div>`;
      $("#findings").innerHTML = ""; $("#sevFilters").innerHTML = ""; $("#summaries").innerHTML = "";
      renderCoverage(null);
    } else {
      $("#reportView").classList.remove("hidden");
      banner.className = "verdict";
      banner.innerHTML = `<div class="big">—</div><div class="text"><b>No report (${esc(detail.status)})</b><span class="sub">Check the Log tab for the error.</span></div>`;
      $("#findings").innerHTML = "";
      renderCoverage(null);
    }
    return;
  }
  state.report = r;
  const c = r.counts;
  const app = r.app || {};
  const VERDICT_TEXT = { BLOCK: "Likely rejection: fix the blocking issues before submitting.",
    WARN: "Needs review: no blockers, but check the warnings and Console declarations.",
    PASS: "No policy issues found by the enabled checks." };
  const cov = r.coverage;
  const cc = cov?.counts;
  const covLine = cc ? `Policy coverage: ${cc.ok} OK · ${cc.violation + cc.warning + cc.review} with findings · ${cc.needs_answer} need your answer · ${cc.not_run} not checked · ${cc.not_applicable} not applicable` : "";
  const provisional = cov && !cov.complete
    ? `<span class="provisional">${r.verdict === "PASS" ? "" : "Provisional verdict: not every policy could be checked. "}<a href="#" data-goto="coverage">See what is missing</a></span>` : "";
  const aiName = r.ai_review?.provider || r.llm?.mode;
  const open = cov && !cov.complete ? cc.needs_answer + cc.not_run : 0;
  const unproven = r.verdict === "PASS" && open > 0;
  const verdictText = unproven
    ? `Nothing found so far, but ${open} of ${cov.policies} policies are not fully checked yet. This is not a pass.`
    : VERDICT_TEXT[r.verdict];
  banner.className = `verdict ${unproven ? "PROVISIONAL" : r.verdict}`;
  banner.innerHTML = `<div class="big">${unproven ? "INCOMPLETE" : r.verdict}</div>
    <div class="text"><div><b>${esc(app.package_name || "app")}</b> · ${esc(app.target_audience)} · ${esc(app.content_rating)} · ${esc(r.mode)} audit</div>
      <div class="sub">${esc(verdictText)} · AI: ${esc(aiName)}</div>
      ${covLine ? `<div class="sub">${esc(covLine)}</div>` : ""}${provisional}</div>
    <div class="counts"><span><b>${c.BLOCK}</b>block</span><span><b>${c.WARN}</b>warn</span><span><b>${c.REVIEW || 0}</b>AI review</span></div>`;

  const sevs = ["ALL", "BLOCK", "WARN", "REVIEW", "WITH SCREENSHOT"];
  $("#sevFilters").innerHTML = sevs.map((s) =>
    `<button class="chip ${state.sevFilter === s ? "active" : ""}" data-sev="${s}">${s === "ALL" ? `All (${r.findings.length})` : SEV_LABEL[s]}</button>`).join("");
  renderFindings();
  renderSummaries(r);
  renderCoverage(r);
}

function shotsOf(f) {
  const d = f.details || {};
  if (d.screenshots?.length) return d.screenshots;
  return d.screenshot ? [{ path: d.screenshot, caption: "Screenshot" }] : [];
}

function renderFindings() {
  const r = state.report;
  if (!r) return;
  const q = state.search.toLowerCase();
  const items = r.findings.filter((f) => {
    if (["BLOCK", "WARN", "REVIEW"].includes(state.sevFilter)) { if (f.severity !== state.sevFilter) return false; }
    if (state.sevFilter === "WITH SCREENSHOT" && !shotsOf(f).length) return false;
    return !q || `${f.rule_id} ${f.title} ${f.evidence} ${f.category}`.toLowerCase().includes(q);
  });
  if (!r.findings.length) {
    $("#findings").innerHTML = `<div class="empty"><h3>No violations found</h3><p>The enabled checks found no issues.</p></div>`;
    return;
  }
  $("#findings").innerHTML = items.map((f, idx) => {
    const shots = shotsOf(f);
    const shotsHtml = shots.length
      ? `<div class="shots">${shots.map((s, i) => `<figure class="shot-fig">${shotHtml(s, `data-f="${r.findings.indexOf(f)}" data-i="${i}"`)}<figcaption>${esc(s.caption)}</figcaption></figure>`).join("")}</div>`
      : `<div class="noshot">${esc(SOURCE_NOTE[f.source] || "")}</div>`;
    const aiNote = f.source === "ai" && shots.length ? `<div class="noshot">${esc(SOURCE_NOTE.ai)}</div>` : "";
    const ai = f.ai_remediation || f.ai_assessment
      ? `<p class="ai">${f.ai_remediation ? `<b>AI suggestion:</b> ${esc(f.ai_remediation)}` : ""}${f.ai_assessment ? `<br><b>AI assessment:</b> ${esc(f.ai_assessment)}` : ""}</p>` : "";
    return `<article class="finding ${f.severity}">
      <header><span class="sev ${f.severity}">${f.severity === "REVIEW" ? "AI REVIEW" : f.severity}</span><span class="rule">${esc(f.rule_id)}</span>
        <h3>${esc(f.title)}</h3><span class="src">${esc(f.category)} · ${esc(f.source)}</span></header>
      <p class="evidence">${esc(f.evidence)}</p>
      ${shotsHtml}${aiNote}
      <details class="fix" ${idx < 3 ? "open" : ""}><summary>How to fix</summary>
        <p>${esc(f.remediation)}</p>${ai}<p class="policy">Policy: ${esc(f.policy_ref)}</p></details>
    </article>`;
  }).join("") || `<p class="muted">No findings match this filter.</p>`;
  hydrateShots($("#findings"));
}

function shotHtml(s, attrs = "") {
  const box = s.box ? ` data-box="${s.box.join(",")}"` : "";
  return `<div class="shot" ${attrs}${box}><img loading="lazy" src="${fileUrl(s.path)}" alt="${esc(s.caption)}"></div>`;
}

// Position highlight boxes once the image's natural (device) size is known.
function hydrateShots(root) {
  root.querySelectorAll(".shot[data-box]").forEach((el) => {
    const img = el.querySelector("img");
    const place = () => {
      if (!img.naturalWidth) return;
      const [l, t, rr, b] = el.dataset.box.split(",").map(Number);
      let hl = el.querySelector(".hl");
      if (!hl) { hl = document.createElement("div"); hl.className = "hl"; el.appendChild(hl); }
      const W = img.naturalWidth, H = img.naturalHeight;
      Object.assign(hl.style, {
        left: `${(Math.max(0, l) / W) * 100}%`, top: `${(Math.max(0, t) / H) * 100}%`,
        width: `${((Math.min(W, rr) - Math.max(0, l)) / W) * 100}%`, height: `${((Math.min(H, b) - Math.max(0, t)) / H) * 100}%`,
      });
    };
    if (img.complete) place(); else img.addEventListener("load", place, { once: true });
  });
}

$("#sevFilters").addEventListener("click", (e) => {
  const s = e.target.closest("[data-sev]");
  if (!s) return;
  state.sevFilter = s.dataset.sev;
  $$("#sevFilters .chip").forEach((c) => c.classList.toggle("active", c === s));
  renderFindings();
});
$("#searchBox").addEventListener("input", (e) => { state.search = e.target.value; renderFindings(); });

$("#findings").addEventListener("click", (e) => {
  const shot = e.target.closest(".shot[data-f]");
  if (!shot) return;
  const f = state.report.findings[Number(shot.dataset.f)];
  openLightbox(shotsOf(f), Number(shot.dataset.i), `${f.rule_id} · ${f.title}`);
});

function renderSummaries(r) {
  const rows = [];
  const s = r.static_summary;
  if (s) {
    rows.push(["Package", `${s.package} ${s.version_name ? `v${s.version_name}` : ""}`],
      ["SDK levels", `min ${s.min_sdk} · target ${s.target_sdk}`],
      ["Engines", (s.engines || []).join(", ") || "none detected"],
      ["SDKs", (s.sdks || []).map((x) => x.name).join(", ") || "none detected"],
      ["Permissions", (s.permissions || []).join(", ") || "none"]);
    const na = s.native_alignment || [];
    if (na.length) {
      rows.push(["16 KB alignment", `${na.length} .so checked · ${na.filter((a) => a.bits === 64 && a.ok === false).length} misaligned · ${na.filter((a) => a.ok === null).length} unverified`]);
      const stored = na.filter((a) => a.stored);
      rows.push(["16 KB zip alignment", stored.length
        ? `${stored.length} .so stored uncompressed · ${stored.filter((a) => a.zip_aligned === false && (a.bits === 64 || (a.bits == null && /^(arm64-v8a|x86_64|riscv64)$/.test(a.abi || "")))).length} not aligned`
        : "all .so compressed (not applicable)"]);
    }
  }
  const n = r.network_summary;
  if (n) rows.push(["Network", `${n.flows} requests · ${n.ad_requests} ad requests`],
    ["Uninspected (pinned)", (n.pinned_domains || []).join(", ") || "none"]);
  const rt = r.runtime_summary;
  if (rt) rows.push(["Crawl", `${rt.game_mode ? "game-aware" : "UI-tree"}${rt.vision_guided ? " + vision taps" : ""} · ${rt.ad_events} full-screen ads`],
    ["Interstitial ratio", `${rt.navigation?.interstitials ?? "?"} / ${rt.navigation?.actions ?? "?"} actions`]);
  if (r.llm?.summary) rows.push(["AI summary", r.llm.summary]);
  (r.llm?.notes || []).forEach((note) => rows.push(["Note", note]));
  $("#summaries").innerHTML = `<summary>Scan details</summary><dl>${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
}

function renderEvidence(detail) {
  const screens = detail.screens || [];
  const grid = $("#evidenceGrid");
  $("#evidenceHint").textContent = screens.length
    ? `${screens.length} screens captured during the crawl, in order. Click one to enlarge.`
    : "No crawl screenshots for this audit. Run a dynamic or full audit to capture screens.";
  grid.innerHTML = screens.map((s, i) => `<figure>${shotHtml({ path: s.path, caption: s.label }, `data-ev="${i}"`)}
    <figcaption>${s.is_ad ? `<span class="adtag">AD</span>` : ""}${esc(s.label)}<br><span class="muted">${esc((s.activity || "").split(".").pop())}</span></figcaption></figure>`).join("");
}
$("#evidenceGrid").addEventListener("click", (e) => {
  const el = e.target.closest("[data-ev]");
  if (!el) return;
  const shots = (state.detail.screens || []).map((s) => ({ path: s.path, caption: `${s.label}${s.is_ad ? " (full-screen ad)" : ""} · ${s.activity || ""}` }));
  openLightbox(shots, Number(el.dataset.ev), "Crawl screenshots");
});

// ---------------------------------------------------------------------------------------------
// Policy coverage
// ---------------------------------------------------------------------------------------------
const STATUS_ORDER = ["violation", "warning", "review", "needs_answer", "not_run", "ok", "not_applicable"];
const STATUS_LABEL = { violation: "Violation", warning: "Warning", review: "AI flagged", needs_answer: "Needs your answer",
  not_run: "Not checked yet", ok: "OK", not_applicable: "Not applicable" };
const SOURCE_NEED = {
  static: "Scan a build (Static or Full mode).",
  runtime: "Run the emulator crawl (Dynamic or Full mode).",
  network: "Capture network traffic (Dynamic or Full mode with mitmproxy).",
  listing: "Add your store listing (left panel, Store listing).",
};

function coverageRow(p) {
  const safeUrl = /^https:\/\//.test(p.url || "");
  const title = safeUrl ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title)}</a>` : esc(p.title);
  const open = p.unanswered?.length
    ? `<details><summary>${p.unanswered.length} open question${p.unanswered.length > 1 ? "s" : ""}</summary><ul>${p.unanswered.map((q) => `<li>${esc(q.text)}</li>`).join("")}</ul></details>` : "";
  return `<div class="cov-row"><div class="title">${title}</div>
    <div><span class="pill ${esc(p.status)}">${esc(STATUS_LABEL[p.status] || p.status)}</span></div>
    <div class="detail">${esc(p.detail)}<div class="summary">${esc(p.summary)}</div>${open}</div></div>`;
}

function renderCoverage(r) {
  const root = $("#coverageView");
  const cov = r?.coverage;
  if (!cov) {
    root.innerHTML = `<div class="empty"><h3>No policy coverage yet</h3><p>Run an audit to see every Google Play policy area and what was, and was not, checked.</p></div>`;
    return;
  }
  const c = cov.counts;
  const pills = STATUS_ORDER.filter((s) => c[s]).map((s) => `<span class="pill ${s}">${c[s]} ${STATUS_LABEL[s]}</span>`).join("");
  let note;
  if (cov.complete) {
    note = `<div class="cov-note done"><b>Every policy that applies to this app was checked.</b> Scan results are facts about the build. Checklist results are only as accurate as your answers. Google's reviewers make the final call.</div>`;
  } else {
    const todo = [];
    if (cov.unknown_features.length) todo.push(`Say whether these apply: ${esc(cov.unknown_features.map((n) => cov.features[n]?.label || n).join("; "))}. <a href="#" data-goto="checklist">Open the checklist</a>`);
    if (cov.open_questions) todo.push(`Answer ${cov.open_questions} open checklist question${cov.open_questions > 1 ? "s" : ""}. <a href="#" data-goto="checklist">Open the checklist</a>`);
    cov.missing_sources.forEach((s) => todo.push(esc(SOURCE_NEED[s] || s)));
    note = `<div class="cov-note"><b>This verdict is provisional.</b> ${c.needs_answer + c.not_run} of ${cov.policies} policies could not be fully checked. To finish:<ul>${todo.map((t) => `<li>${t}</li>`).join("")}</ul></div>`;
  }
  const areas = cov.areas.map((a) => `<section class="cov-area"><h4>${esc(a.title)}</h4>${a.policies.map(coverageRow).join("")}</section>`).join("");
  const verified = cov.last_verified ? `<p class="hint">Policy list checked against Google's Policy Center on ${esc(cov.last_verified)}. Google changes its policies several times a year.</p>` : "";
  root.innerHTML = `<div class="cov-head">${pills}</div>${note}${areas}${verified}`;
}

document.addEventListener("click", (e) => {
  const link = e.target.closest("[data-goto]");
  if (!link) return;
  e.preventDefault();
  switchTab(link.dataset.goto);
});

// ---------------------------------------------------------------------------------------------
// Checklist: app features + self-assessment questions, saved per app config
// ---------------------------------------------------------------------------------------------
async function loadChecklist() {
  const cfg = $("#configSelect").value;
  if (!cfg) return;
  try { state.checklist = await api(`/api/checklist?config=${encodeURIComponent(cfg)}`); }
  catch (err) { toast(err.message, true); return; }
  renderChecklist();
}

function seg3(name, value, options) {
  return `<span class="seg3" role="radiogroup">${options.map(([v, label]) =>
    `<label><input type="radio" name="${esc(name)}" value="${v}" ${String(value ?? "") === v ? "checked" : ""}><span>${label}</span></label>`).join("")}</span>`;
}

function questionHtml(q) {
  const bad = q.answer && q.answer !== "na" && q.answer !== q.ok;
  const fix = bad ? `<div class="fix ${q.severity === "BLOCK" ? "" : "warn"}"><b>${q.severity === "BLOCK" ? "This would likely get the app rejected." : "This needs attention before you submit."}</b> ${esc(q.fix)}</div>` : "";
  const dep = q.depends_on.length ? `<span class="dep">Only applies if: ${esc(q.depends_on.join("; "))}</span>` : "";
  return `<div class="cl-q ${bad ? "bad" : ""}" data-q="${esc(q.id)}"><div class="label">${esc(q.text)}${dep}</div>${seg3(`q-${q.id}`, q.answer, [["yes", "Yes"], ["no", "No"], ["na", "N/A"]])}${fix}</div>`;
}

function renderChecklistStatus() {
  const d = state.checklist;
  if (!d) return;
  const progress = `${d.answered} of ${d.total} answered`;
  $("#checklistStatus").textContent = progress;
  const l = d.listing || {};
  $("#listingStatus").textContent = l.title || (l.short_description || l.full_description ? "saved" : "not set");
  $("#screensStatus").textContent = d.screens.length ? `${d.screens.length} file${d.screens.length > 1 ? "s" : ""}` : "none";
  $("#clProgress").textContent = progress;
  $("#clProgress").classList.toggle("done", d.total > 0 && d.answered === d.total);
}

function renderChecklist() {
  const d = state.checklist;
  if (!d) return;
  renderChecklistStatus();
  $("#clFeatures").innerHTML = Object.entries(d.features).map(([name, f]) => {
    if (f.derived) {
      return `<div class="cl-feature"><div class="label">${esc(f.label)}<span class="why">${f.value ? "Yes" : "No"} (${esc(f.source)}). Change it in the app config.</span></div></div>`;
    }
    const cur = f.declared === true ? "true" : f.declared === false ? "false" : "";
    const why = f.declared == null && f.value != null ? `<span class="why">Assumed ${f.value ? "yes" : "no"} (${esc(f.source)})</span>`
      : f.declared === false && f.value === true ? `<span class="why">Treated as yes (${esc(f.source)})</span>` : "";
    return `<div class="cl-feature"><div class="label">${esc(f.label)}${why}</div>${seg3(`feat-${name}`, cur, [["true", "Yes"], ["false", "No"], ["", "Not sure"]])}</div>`;
  }).join("");
  let lastPolicy = "";
  $("#clQuestions").innerHTML = d.questions.map((q) => {
    const link = /^https:\/\//.test(q.url || "") ? `<a href="${esc(q.url)}" target="_blank" rel="noopener noreferrer">Google's policy</a>` : "";
    const head = q.policy_id !== lastPolicy ? `<div class="cl-policy">${esc(q.policy)}${link}</div>` : "";
    lastPolicy = q.policy_id;
    return head + questionHtml(q);
  }).join("") || `<p class="muted">No questions apply to this app.</p>`;
}

// Saves run one after another, each sending the state as it is when its turn comes.
function saveChecklist(rerender) {
  const cfg = $("#configSelect").value;
  state.checklistSave = state.checklistSave.then(async () => {
    const d = state.checklist;
    if (!d || !cfg) return;
    const features = Object.fromEntries(Object.entries(d.features).filter(([, f]) => !f.derived).map(([n, f]) => [n, f.declared ?? null]));
    const answers = Object.fromEntries(d.questions.filter((q) => q.answer).map((q) => [q.id, q.answer]));
    try {
      const fresh = await api("/api/checklist", { json: { config: cfg, features, answers } });
      if (cfg !== $("#configSelect").value) return;
      state.checklist = fresh;
      if (rerender) renderChecklist(); else renderChecklistStatus();
    } catch (err) { toast(`Checklist not saved: ${err.message}`, true); }
  });
  return state.checklistSave;
}

$("#tab-checklist").addEventListener("change", (e) => {
  const input = e.target;
  const d = state.checklist;
  if (!d || input.type !== "radio") return;
  if (input.name.startsWith("feat-")) {
    const f = d.features[input.name.slice(5)];
    if (!f) return;
    f.declared = input.value === "" ? null : input.value === "true";
    saveChecklist(true);   // which questions apply depends on the features
  } else if (input.name.startsWith("q-")) {
    const q = d.questions.find((x) => x.id === input.name.slice(2));
    if (!q) return;
    q.answer = input.value;
    const row = input.closest(".cl-q");
    row.outerHTML = questionHtml(q);
    $(`.cl-q[data-q="${CSS.escape(q.id)}"] input:checked`)?.focus();
    saveChecklist(false);
  }
});
$("#openChecklistBtn").addEventListener("click", () => switchTab("checklist"));

// ---------------------------------------------------------------------------------------------
// Store listing editor + screenshots for the AI review
// ---------------------------------------------------------------------------------------------
const tri = (v) => (v === true ? "true" : v === false ? "false" : "");
const LISTING_INPUTS = [["#lsTitle", "#lsTitleCount"], ["#lsShort", "#lsShortCount"], ["#lsFull", "#lsFullCount"]];

function updateListingCounts() {
  const limits = state.checklist?.limits || {};
  for (const [id, countId] of LISTING_INPUTS) {
    const el = $(id), limit = limits[el.dataset.limit];
    const n = Array.from(el.value).length;   // count characters the way Play Console does, not UTF-16 units
    $(countId).textContent = limit ? `${n} / ${limit}` : `${n}`;
    $(countId).classList.toggle("over", !!limit && n > limit);
  }
}
LISTING_INPUTS.forEach(([id]) => $(id).addEventListener("input", updateListingCounts));

$("#editListingBtn").addEventListener("click", async () => {
  if (!state.checklist) await loadChecklist();
  const l = state.checklist?.listing || {};
  $("#lsTitle").value = l.title || "";
  $("#lsDeveloper").value = l.developer_name || "";
  $("#lsShort").value = l.short_description || "";
  $("#lsFull").value = l.full_description || "";
  $("#lsAds").value = tri(l.contains_ads);
  $("#lsIap").value = tri(l.in_app_purchases);
  $("#lsError").textContent = "";
  updateListingCounts();
  openModal("#listingModal");
});

$("#saveListing").addEventListener("click", async () => {
  const flag = (v) => (v === "true" ? true : v === "false" ? false : null);
  const listing = {
    title: $("#lsTitle").value, developer_name: $("#lsDeveloper").value, short_description: $("#lsShort").value,
    full_description: $("#lsFull").value, contains_ads: flag($("#lsAds").value), in_app_purchases: flag($("#lsIap").value),
  };
  try {
    const r = await api("/api/listing", { json: { config: $("#configSelect").value, listing } });
    closeModals();
    toast(r.saved ? "Store listing saved. It is checked in the next audit." : "Store listing cleared");
    loadChecklist();
  } catch (err) { $("#lsError").textContent = err.message; }
});

$("#screensInput").addEventListener("change", async (e) => {
  const cfg = $("#configSelect").value;
  const files = Array.from(e.target.files);
  e.target.value = "";
  let added = 0;
  const failed = [];
  for (const file of files) {
    try {
      const res = await fetch(`/api/screens?config=${encodeURIComponent(cfg)}&name=${encodeURIComponent(file.name)}`,
        { method: "POST", headers: { "X-Playaudit": "1" }, body: file });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || res.statusText);
      added++;
    } catch (err) { failed.push(`${file.name} (${err.message})`); }
  }
  const done = added ? `Added ${added} screenshot${added > 1 ? "s" : ""} for the AI review. ` : "";
  if (failed.length) toast(`${done}Not added: ${failed.join("; ")}`, true);
  else if (added) toast(done.trim());
  loadChecklist();
});

// Two clicks to clear, so one stray click cannot remove the uploaded screenshots.
let clearArmed = null;
$("#clearScreensBtn").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  if (!state.checklist?.screens.length) return toast("No screenshots to clear");
  if (!clearArmed) {
    btn.textContent = "Sure?";
    clearArmed = setTimeout(() => { clearArmed = null; btn.textContent = "Clear"; }, 4000);
    return;
  }
  clearTimeout(clearArmed); clearArmed = null; btn.textContent = "Clear";
  try { await api("/api/screens/clear", { json: { config: $("#configSelect").value } }); toast("Screenshots removed"); }
  catch (err) { toast(err.message, true); }
  loadChecklist();
});

// ---------------------------------------------------------------------------------------------
// Lightbox & modals
// ---------------------------------------------------------------------------------------------
function openLightbox(shots, i, title) {
  state.lightbox = { shots, i, title };
  showLightbox();
  openModal("#lightbox");
}
function showLightbox() {
  const { shots, i, title } = state.lightbox;
  const s = shots[i];
  $("#lbShot").outerHTML = `<div class="shot big" id="lbShot"${s.box ? ` data-box="${s.box.join(",")}"` : ""}><img src="${fileUrl(s.path)}" alt=""></div>`;
  hydrateShots($(".lb-stage"));
  $("#lbCaption").innerHTML = `<b>${esc(title)}</b><br>${esc(s.caption)}${s.box ? `<br><span class="muted">The red box marks where it happened.</span>` : ""}`;
  $("#lbCount").textContent = `${i + 1} / ${shots.length}`;
  $("#lbPrev").disabled = i === 0;
  $("#lbNext").disabled = i === shots.length - 1;
}
$("#lbPrev").addEventListener("click", () => { state.lightbox.i--; showLightbox(); });
$("#lbNext").addEventListener("click", () => { state.lightbox.i++; showLightbox(); });

function openModal(sel) { $(sel).classList.remove("hidden"); }
function closeModals() { $$(".modal").forEach((m) => m.classList.add("hidden")); }
$$(".modal").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m || e.target.closest("[data-close]")) closeModals(); }));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModals();
  if (!$("#lightbox").classList.contains("hidden")) {
    if (e.key === "ArrowLeft" && state.lightbox.i > 0) { state.lightbox.i--; showLightbox(); }
    if (e.key === "ArrowRight" && state.lightbox.i < state.lightbox.shots.length - 1) { state.lightbox.i++; showLightbox(); }
  }
});

// ---------------------------------------------------------------------------------------------
// Tabs & boot
// ---------------------------------------------------------------------------------------------
function switchTab(name) {
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  $$(".tabpane").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${name}`));
}
$$(".tab").forEach((t) => t.addEventListener("click", () => switchTab(t.dataset.tab)));

(async function boot() {
  await loadStatus();
  await Promise.all([loadDevices(), loadUploads(), loadConfigs(), loadJobs()]);
  await loadChecklist();
  screenLoop();
  setInterval(loadDevices, 6000);
  setInterval(loadStatus, 30000);
  const first = $("#jobList [data-job]");
  if (first) openJob(first.dataset.job);
})();
