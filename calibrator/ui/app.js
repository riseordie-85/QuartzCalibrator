// Quartz Calibrator's page: asks the app on this computer for its state, and draws it.

const KEY = window.CALIBRATOR_KEY;
const STAGES = [
  ["listening", "Listening"],
  ["matching", "Matching"],
  ["aligning", "Fine-tuning"],
  ["saving", "Saving"],
];

async function ask(name, args) {
  const response = await fetch("/api/" + name, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Calibrator-Key": KEY },
    body: JSON.stringify(args || {}),
  });
  return response.json();
}

const $ = (s, root = document) => root.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function clock(ms) {
  const s = Math.round(ms / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

function timeLeft(seconds) {
  if (seconds == null) return "Working out the time…";
  if (seconds < 60) return "Less than a minute left";
  const m = Math.round(seconds / 60);
  return m < 60 ? `About ${m} min left` : `About ${Math.floor(m / 60)} h ${m % 60} min left`;
}

const BOOK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5a2 2 0 0 1 2-2h13.4a.6.6 0 0 1 .6.6v13.114"/><path d="M6 17h14M6 21h14"/><path d="M6 21a2 2 0 1 1 0-4"/></svg>';
const PHONES = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 13.5V13a8 8 0 1 1 16 0v.5"/><path d="M2 20v-1.62a2 2 0 0 1 1.5-1.94l2-.5A2 2 0 0 1 8 17.88v2.24a2 2 0 0 1-2.5 1.94l-2-.5A2 2 0 0 1 2 20Z"/><path d="M22 20v-1.62a2 2 0 0 0-1.5-1.94l-2-.5A2 2 0 0 0 16 17.88v2.24a2 2 0 0 0 2.5 1.94l2-.5A2 2 0 0 0 22 20Z"/></svg>';
const CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>';
let READ_ALONG = "";

let last = { ebook: undefined, audio: undefined, go: "" };

function drawEbook(state) {
  const box = $("#ebook");
  const key = JSON.stringify(state.ebook && state.ebook.path);
  if (last.ebook === key) return;
  last.ebook = key;
  box.classList.toggle("done", !!state.ebook);
  $(".change", box).hidden = !state.ebook;
  const slot = $(".slot", box);
  if (!state.ebook) {
    slot.replaceChildren($("#ebook-empty").content.cloneNode(true));
    if (!state.can_drop) $(".hint", slot).textContent = "Choose the EPUB to line up";
    return;
  }
  const e = state.ebook;
  slot.innerHTML = `
    <div class="chosen">
      <div class="cover" ${e.cover ? `style="background-image:url('${e.cover}')"` : ""}>${e.cover ? "" : BOOK}</div>
      <div class="facts">
        <div class="name">${esc(e.title)}</div>
        <div class="by">${esc(e.author)}</div>
        <div class="chips"><span class="chip">EPUB</span></div>
      </div>
    </div>`;
}

function drawAudio(state) {
  const box = $("#audio");
  const key = JSON.stringify(state.audio && state.audio.path);
  if (last.audio === key) return;
  last.audio = key;
  box.classList.toggle("done", !!state.audio);
  $(".change", box).hidden = !state.audio;
  const slot = $(".slot", box);
  if (!state.audio) {
    slot.replaceChildren($("#audio-empty").content.cloneNode(true));
    if (!state.can_drop) $(".hint", slot).textContent = "Choose the audiobook's folder, or its file";
    return;
  }
  const a = state.audio;
  const none = a.files === 0;
  slot.innerHTML = `
    <div class="chosen">
      <div class="cover audio">${READ_ALONG || PHONES}</div>
      <div class="facts">
        <div class="name">${esc(a.name)}</div>
        <div class="by ${none ? "problem" : ""}">${none ? "No audio files there" : clock(a.duration_ms)}</div>
        <div class="chips">${none ? "" : `<span class="chip">${a.files} file${a.files === 1 ? "" : "s"}</span>`}</div>
      </div>
    </div>`;
}

function drawGo(state) {
  const box = $("#go");
  const job = state.job;
  const ready = state.ebook && state.audio && state.audio.files > 0;
  box.classList.toggle("done", job.state === "done");
  let html;
  if (job.state === "model") {
    html = progressHtml("model", job.fraction, job.detail || "Getting ready", null);
  } else if (job.state === "running") {
    html = progressHtml(job.stage, job.fraction, job.detail, job.seconds_left);
  } else if (job.state === "done") {
    const r = job.result;
    html = `
      <div class="finished">
        <div class="tick">${CHECK}</div>
        <div class="sum">
          <div class="big-line">${r.timed.toLocaleString()} sentences timed</div>
          <div class="small-line">${r.heard}% of the narration matched · ${clock(r.audio_seconds * 1000)} of audio in ${clock(Math.max(r.seconds, 60) * 1000)} on the ${esc(r.device)}</div>
          <div class="small-line">Saved as <b>${esc(r.file)}</b>. Put it next to the EPUB in Quartz Reader's library folder.</div>
        </div>
        <div class="buttons">
          <button class="pill" data-act="reveal">Show in folder</button>
          <button class="pill dark" data-act="again">Calibrate another</button>
        </div>
      </div>`;
  } else {
    const note = job.state === "error" ? `<div class="problem">That didn't work: ${esc(job.error)}</div>`
      : job.state === "cancelled" ? `<div class="problem">Stopped. Nothing was saved.</div>` : "";
    html = `
      <div class="body">
        <div class="save">${state.out ? `Saves as <b>${esc(state.out.split(/[\\/]/).pop())}</b>, next to the ebook.
          <button class="pill small" data-choose="out">Change</button>` : "Choose the ebook and its audiobook, then calibrate."}${note}</div>
        <button class="big" data-act="start" ${ready ? "" : "disabled"}>${READ_ALONG}Calibrate</button>
      </div>`;
  }
  // Redraw the whole widget only when its kind changes; progress just moves the bar.
  const kind = job.state + (job.state === "done" ? "" : ready ? "1" : "0") + (state.out || "");
  if (last.go !== kind || !["running", "model"].includes(job.state)) {
    if (last.go !== kind) $(".slot", box).innerHTML = html;
    last.go = kind;
  } else {
    updateProgress(job.state === "model" ? "model" : job.stage, job.fraction, job.detail, job.seconds_left);
  }
}

function progressHtml(stage, fraction, detail, left) {
  const chips = stage === "model"
    ? `<span class="stage now">Getting the speech model</span>`
    : STAGES.map(([id, label]) => `<span class="stage" data-stage="${id}">${label}</span>`).join("");
  return `
    <div class="stages">${chips}</div>
    <div class="track"><div class="fill"></div></div>
    <div class="line">
      <span class="percent">0%</span><span class="what"></span><span class="left"></span>
      <button class="pill small" data-act="cancel">Cancel</button>
    </div>`;
}

function updateProgress(stage, fraction, detail, left) {
  const box = $("#go");
  const fill = $(".fill", box);
  if (!fill) return;
  fill.style.width = Math.round(fraction * 1000) / 10 + "%";
  $(".percent", box).textContent = Math.floor(fraction * 100) + "%";
  $(".what", box).textContent = detail || "";
  $(".left", box).textContent = stage === "model" ? "" : timeLeft(left);
  const order = STAGES.map((s) => s[0]);
  const at = order.indexOf(stage === "reading" ? "listening" : stage);
  box.querySelectorAll(".stage[data-stage]").forEach((chip, i) => {
    chip.classList.toggle("now", i === at);
    chip.classList.toggle("past", i < at);
  });
}

function draw(state) {
  drawEbook(state);
  drawAudio(state);
  drawGo(state);
  if (["running", "model"].includes(state.job.state)) {
    updateProgress(state.job.state === "model" ? "model" : state.job.stage, state.job.fraction, state.job.detail, state.job.seconds_left);
  }
  const device = $("#device");
  const name = state.job.device || (state.gpu ? "Graphics card ready" : "Using the processor");
  device.hidden = false;
  $("span", device).textContent = state.job.device ? "Listening on the " + state.job.device : name;
}

let busy = false;
async function act(name, args) {
  if (busy) return;
  busy = true;
  try { draw(await ask(name, args)); } finally { busy = false; }
}

document.addEventListener("click", (e) => {
  const choose = e.target.closest("[data-choose]");
  if (choose) return act("choose", { what: choose.dataset.choose });
  const action = e.target.closest("[data-act]");
  if (action) return act(action.dataset.act);
});

// Dropping files: the app window hands their full paths to Calibrator itself; here the page
// only shows where they'll land.
for (const id of ["ebook", "audio"]) {
  const box = document.getElementById(id);
  box.addEventListener("dragover", (e) => { e.preventDefault(); box.classList.add("over"); });
  box.addEventListener("dragleave", () => box.classList.remove("over"));
  box.addEventListener("drop", (e) => { e.preventDefault(); box.classList.remove("over"); setTimeout(refresh, 300); });
}
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => { e.preventDefault(); setTimeout(refresh, 300); });

async function refresh() {
  try { draw(await ask("state")); } catch (_) { /* the app is closing */ }
}

(async () => {
  try {
    READ_ALONG = await (await fetch("/read-along.svg")).text();
    document.getElementById("read-along-icon").innerHTML = READ_ALONG;
  } catch (_) {}
  await refresh();
  setInterval(refresh, 400);
})();
