"use strict";
// Cache element references: the dashboard may move into a floating window.
const el = {};
for (const id of ["slot","dash","status","share","analyze","float","notice","result","question","kind",
  "options","answerBox","answer","confidence","explanation","confirm","confirmed","meta","video"]) {
  el[id] = document.getElementById(id);
}

const THUMB_W = 160, THUMB_H = 90;
const NEW_SCREEN = 0.006;   // share of pixels that must differ: ignores timers and counters
const SAME_FRAME = 0.0005;  // much stricter: when a repeat press can be answered locally
const thumbCanvas = Object.assign(document.createElement("canvas"), { width: THUMB_W, height: THUMB_H });
const shotCanvas = document.createElement("canvas");

let stream = null, poller = null, busy = false;
let previous = null;        // last sample, to wait for animations to settle
let reference = null;       // screen the displayed result belongs to
let announced = null;       // screen already flagged as new
let generation = 0;         // bumps on every settled screen change

function setStatus(text) { el.status.textContent = text; }
function notice(text) { el.notice.textContent = text || ""; el.notice.hidden = !text; }

function thumbnail() {
  if (!el.video.videoWidth) return null;
  const ctx = thumbCanvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(el.video, 0, 0, THUMB_W, THUMB_H);
  const data = ctx.getImageData(0, 0, THUMB_W, THUMB_H).data;
  const grey = new Uint8Array(THUMB_W * THUMB_H);
  for (let i = 0; i < grey.length; i++) grey[i] = (data[i*4]*3 + data[i*4+1]*6 + data[i*4+2]) / 10;
  return grey;
}

function difference(a, b) {
  if (!a || !b) return 1;
  let changed = 0;
  for (let i = 0; i < a.length; i++) if (Math.abs(a[i] - b[i]) > 30) changed++;
  return changed / a.length;
}

// Local only: nothing leaves the browser here.
function watch() {
  const now = thumbnail();
  if (!now) return;
  const settled = difference(now, previous) < NEW_SCREEN;
  previous = now;
  if (!settled) return;
  if (difference(now, announced) >= NEW_SCREEN) {
    announced = now;
    generation++;
    if (reference && difference(now, reference) >= NEW_SCREEN) markStale();
    else if (reference) clearStale();
    else if (!busy) setStatus("Screen ready. Press Analyze.");
  }
}

function markStale() {
  el.dash.classList.add("stale");
  el.confirm.disabled = true;
  el.confirmed.hidden = true;
  setStatus("Screen changed. Press Analyze.");
}

function clearStale() {
  el.dash.classList.remove("stale");
  updateConfirm();
  setStatus("Ready");
}

async function share() {
  notice("");
  if (stream) return stop();
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: "browser", frameRate: 5 }, audio: false, selfBrowserSurface: "exclude" });
  } catch (e) {
    notice("Screen sharing was not allowed. Click Share and pick the quiz tab.");
    return;
  }
  el.video.srcObject = stream;
  await el.video.play();
  stream.getVideoTracks()[0].addEventListener("ended", stop);
  el.share.textContent = "Stop sharing";
  el.analyze.disabled = false;
  setStatus("Watching for a question");
  poller = setInterval(watch, 500);
}

function stop() {
  if (stream) stream.getTracks().forEach(t => t.stop());
  clearInterval(poller);
  stream = null; previous = reference = announced = null; generation++;
  el.share.textContent = "Share quiz tab";
  el.analyze.disabled = true;
  el.result.hidden = true;
  el.dash.classList.remove("stale");
  setStatus("Not sharing");
}

async function analyze() {
  if (busy || !stream) return;
  const frame = thumbnail();
  if (!frame) return notice("No picture yet. Wait a second and retry.");
  // Same frame as the answer on screen: a second press means "check again".
  const force = !!reference && difference(frame, reference) < SAME_FRAME && !el.dash.classList.contains("stale");

  const scale = Math.min(1, 1600 / el.video.videoWidth);
  shotCanvas.width = Math.round(el.video.videoWidth * scale);
  shotCanvas.height = Math.round(el.video.videoHeight * scale);
  shotCanvas.getContext("2d").drawImage(el.video, 0, 0, shotCanvas.width, shotCanvas.height);
  const image = shotCanvas.toDataURL("image/jpeg", 0.85).split(",")[1];

  busy = true; el.analyze.disabled = true; el.result.hidden = true; reference = null;
  el.dash.classList.remove("stale");
  notice(""); setStatus("Reading and answering…");
  announced = frame;
  const startedAt = generation;
  try {
    const response = await fetch("/api/analyze", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ image, force }),
      signal: AbortSignal.timeout(90000) });
    const data = await response.json();
    if (!stream) return;
    if (!response.ok) throw new Error(data.error);
    if (data.status !== "ok") { notice(data.message); setStatus("No answer"); return; }
    render(data);
    reference = frame;
    if (startedAt !== generation && difference(thumbnail(), frame) >= NEW_SCREEN) markStale();
    else setStatus("Ready");
  } catch (e) {
    notice(e.name === "TimeoutError" ? "Timed out. Press Analyze to retry." : (e.message || "Request failed."));
    setStatus("Error");
  } finally {
    busy = false; el.analyze.disabled = !stream;
  }
}

function node(tag, text) {
  const n = el.dash.ownerDocument.createElement(tag);
  if (text !== undefined) n.textContent = text;   // textContent only: screen text is untrusted
  return n;
}

function render(data) {
  const single = data.selection === "single" || data.selection === "true_false";
  const letter = i => String.fromCharCode(65 + i);
  el.question.textContent = data.question;
  el.kind.textContent = { single: "Choose one", true_false: "True or false",
    multiple: "Choose all that apply", unknown: "Check whether more than one answer is allowed" }[data.selection];
  el.options.replaceChildren(...data.options.map((text, i) => {
    const li = node("li"), label = node("label"), input = node("input");
    input.type = single ? "radio" : "checkbox";
    input.name = "choice"; input.value = i;   // never pre-ticked: the choice is yours
    input.addEventListener("change", () => { el.confirmed.hidden = true; updateConfirm(); });
    if (data.answer_indices.includes(i)) li.className = "suggested";
    label.append(input, node("span", `${letter(i)}. ${text}`));
    li.append(label);
    return li;
  }));
  el.answer.textContent = data.answer_indices.length
    ? data.answer_indices.map(i => `${letter(i)}. ${data.options[i]}`).join(" + ")
    : "No suggestion";
  el.confidence.textContent = `${data.confidence} confidence`;
  el.confidence.className = data.confidence;
  el.explanation.textContent = data.explanation;
  el.meta.textContent = data.cached ? "Reused earlier answer (no new reasoning call)" : `${(data.ms / 1000).toFixed(1)} s`;
  el.confirm.disabled = true;
  el.confirmed.hidden = true;
  el.result.hidden = false;
}

function chosen() { return [...el.options.querySelectorAll("input:checked")].map(i => Number(i.value)); }
function updateConfirm() { el.confirm.disabled = !chosen().length || el.dash.classList.contains("stale"); }

el.confirm.addEventListener("click", () => {
  el.confirmed.textContent = `Now tap ${chosen().map(i => String.fromCharCode(65 + i)).join(" + ")} in the quiz.`;
  el.confirmed.hidden = false;
});
el.share.addEventListener("click", share);
el.analyze.addEventListener("click", analyze);

function onKey(e) {
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
  if (e.key.toLowerCase() === "a") analyze();
  const n = Number(e.key);
  const inputs = el.options.querySelectorAll("input");
  if (n >= 1 && n <= inputs.length && !el.result.hidden) inputs[n - 1].click();
}
document.addEventListener("keydown", onKey);

el.float.addEventListener("click", async () => {
  if (!window.documentPictureInPicture) return notice("Floating mode needs Chrome or Edge on desktop.");
  const pip = await documentPictureInPicture.requestWindow({ width: 420, height: 640 });
  const css = pip.document.createElement("link");
  css.rel = "stylesheet"; css.href = `${location.origin}/style.css`;
  pip.document.head.append(css);
  pip.document.body.append(el.dash);
  pip.document.addEventListener("keydown", onKey);
  pip.addEventListener("pagehide", () => el.slot.append(el.dash));
});
