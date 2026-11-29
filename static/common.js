const $ = (id) => document.getElementById(id);
const state = { config: null, order: null, listening: null };

/** Build DOM nodes with textContent only, so spoken text can never inject HTML. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      headers: { "Content-Type": "application/json" },
      body: options.body && JSON.stringify(options.body),
    });
  } catch {
    throw new Error("No connection. Your words are kept in the box; send them again when you're back.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Try again.");
  }
  return data;
}

const say = (text) => { $("message").textContent = text; };

/** Listening, Thinking or Speaking, shown under the mic. */
const setState = (text) => { const node = $("mic-state"); if (node) node.textContent = text; };

// Notes carried from one page to the next; the app still works if storage is blocked.
function remember(id, note) {
  try { sessionStorage.setItem(`slip-${id}`, JSON.stringify(note)); } catch { /* optional */ }
}
function recall(id) {
  try { return JSON.parse(sessionStorage.getItem(`slip-${id}`)) || {}; } catch { return {}; }
}

// ---------- voice in and out ----------
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

// The chosen language is a per-device convenience, so browser storage is enough.
function language() {
  let code = "en";
  try { code = localStorage.getItem("lang") || code; } catch { /* optional */ }
  return state.config.languages[code] ? code : "en";
}

function setupLanguage(onChange) {
  const select = $("lang");
  select.replaceChildren(...Object.entries(state.config.languages)
    .map(([code, pack]) => el("option", { value: code, textContent: pack.name })));
  select.value = language();
  select.onchange = () => {
    try { localStorage.setItem("lang", select.value); } catch { /* optional */ }
    onChange?.();
  };
}

/**
 * Keep listening through pauses. Stops when the user taps again or stays silent
 * for mic_silence_ms; Chrome ends sessions early on its own, so we restart them.
 */
function listen(onText, onEnd, onPartial = () => {}) {
  return useCloud() ? listenCloud(onText, onEnd) : listenBrowser(onText, onEnd, onPartial);
}

// Set after a cloud failure, so the next tap falls back to the browser's recognition.
let cloudFailed = false;
const canRecord = () => Boolean(window.MediaRecorder && navigator.mediaDevices?.getUserMedia);
const useCloud = () => state.config.cloud_voice.enabled && canRecord() && !(cloudFailed && Recognition);

/** Record until the user taps again (or the service's time limit), then transcribe. */
function listenCloud(onText, onEnd) {
  let recorder, timer, cancelled = false;
  const stop = () => {
    cancelled = true;
    if (recorder?.state === "recording") recorder.stop();
  };
  navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
    const release = () => stream.getTracks().forEach((track) => track.stop());
    if (cancelled) { release(); return onEnd(); }
    const chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.onstop = async () => {
      clearTimeout(timer);
      release();
      say("Writing down what you said...");
      try {
        const type = recorder.mimeType.split(";")[0] || "audio/webm";
        const response = await fetch(`/api/transcribe?lang=${$("lang").value}`, {
          method: "POST", headers: { "Content-Type": type }, body: new Blob(chunks, { type }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail);
        say("");
        onEnd();
        if (data.text) onText(data.text);
        else say("Didn't catch that. Tap and try again, or type.");
      } catch (error) {
        cloudFailed = true;
        say(`${error.message} ${Recognition ? "Tap again to use browser voice." : "Type instead."}`);
        onEnd();
      }
    };
    recorder.start();
    timer = setTimeout(stop, state.config.cloud_voice.max_seconds * 1000);
  }).catch(() => {
    say("Microphone is blocked. Allow it in the browser, or type instead.");
    onEnd();
  });
  return { stop };
}

/**
 * Android Chrome reports one sentence as many growing copies ("customer", "customer Priya", ...).
 * A part that restates the one before replaces it; genuinely new parts are added.
 */
function joinSpeech(parts) {
  const kept = [];
  for (const part of parts) {
    const words = part.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const last = kept.at(-1);
    let same = 0;
    while (last && same < last.length && same < words.length && last[same].toLowerCase() === words[same].toLowerCase()) same += 1;
    const restated = last && (same === last.length || (same >= 3 && same >= Math.min(last.length, words.length) - 1));
    if (restated) kept[kept.length - 1] = words;
    else kept.push(words);
  }
  return kept.map((words) => words.join(" ")).join(" ");
}

function listenBrowser(onText, onEnd, onPartial) {
  const recognition = new Recognition();
  recognition.lang = state.config.languages[$("lang").value].locale;
  recognition.continuous = true;
  recognition.interimResults = true;
  const finished = [];
  let current = "", done = false, timer;
  const stop = () => { done = true; clearTimeout(timer); recognition.stop(); };
  const arm = (ms) => { clearTimeout(timer); timer = setTimeout(stop, ms); };
  recognition.onresult = (event) => {
    current = joinSpeech(Array.from(event.results, (r) => r[0].transcript));
    onPartial(joinSpeech([...finished, current]));
    arm(state.config.mic_silence_ms);
  };
  recognition.onerror = (event) => {
    if (event.error === "no-speech" || event.error === "aborted") return;
    done = true;
    say(event.error === "not-allowed"
      ? "Microphone is blocked. Allow it in the browser, or type instead."
      : "Voice input failed. Check your internet, or type instead.");
  };
  recognition.onend = () => {
    if (current) finished.push(current);
    current = "";
    if (!done) {
      try { return recognition.start(); } catch { /* fall through and finish */ }
    }
    clearTimeout(timer);
    onEnd();
    const text = joinSpeech(finished);
    if (text) onText(text);
    else say("Didn't catch that. Tap and try again, or type.");
  };
  recognition.start();
  arm(state.config.mic_silence_ms * 2); // extra time before the first word
  return { stop };
}

function toggleMic(submit) {
  if (state.listening) return state.listening.stop();
  window.speechSynthesis?.cancel();
  say("");
  const setPressed = (on) => {
    $("mic").setAttribute("aria-pressed", on);
    $("mic").textContent = on ? "Listening, tap when done" : "Tap and speak";
    setState(on ? "Listening" : "");
  };
  state.listening = listen(
    (text) => { $("text").value = text; submit(text); },
    () => { state.listening = null; setPressed(false); },
    (partial) => { $("text").value = partial; },
  );
  setPressed(true);
}

let player;
let lastSpoken = null;

function stopSpeaking() {
  player?.pause();
  window.speechSynthesis?.cancel();
}

/** Sarvam voice when a key is set; otherwise, or if it fails, the browser's voice. */
async function speak(text, url, button) {
  if (!text) return;
  lastSpoken = { text, url };
  stopSpeaking();
  const label = button?.textContent;
  // messages appear on the button when there is one, where the person is looking
  const report = (message) => {
    if (!button) return;
    button.textContent = message;
    setTimeout(() => { button.textContent = label; }, 6000);
  };
  if (!state.config.cloud_voice.enabled || !url) return speakBrowser(text, report);
  if (button) button.textContent = "Preparing audio...";
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error((await response.json()).detail);
    player = new Audio(URL.createObjectURL(await response.blob()));
    player.onplay = () => setState("Speaking");
    player.onpause = player.onended = () => setState("");
    await player.play();
    if (button) button.textContent = label;
  } catch (error) {
    if (button) { button.textContent = label; say(error.message); }
    speakBrowser(text, report);
  }
}

let pending = null; // a command waiting for yes or no

/** Handle spoken commands. Returns false when the words are ordinary order details. */
async function handleCommand(text, orderId, onDone) {
  const lang = $("lang").value;
  const result = await api("/command", {
    method: "POST", body: { text, lang, order_id: orderId, pending: Boolean(pending) },
  });
  if (result.intent === null) return false;
  $("text").value = "";
  const announce = (r) => { say(r.say); speak(r.say, r.audio && `/api/spoken/${r.audio}`); };
  if (pending) {
    const action = pending;
    pending = null;
    if (result.intent !== "yes") { announce(result); return true; }
    if (action.intent === "cancel") await api(`/orders/${action.order_id}`, { method: "DELETE" });
    else await api(`/orders/${action.order_id}/complete`, { method: "POST", body: { version: action.version } });
    await onDone(action);
    return true;
  }
  if (result.intent === "stop") stopSpeaking();
  else if (result.intent === "repeat") lastSpoken ? speak(lastSpoken.text, lastSpoken.url) : say("Nothing to repeat yet.");
  else {
    if (result.intent === "cancel" || result.intent === "completed") pending = result;
    announce(result);
  }
  return true;
}

function speakBrowser(text, report) {
  if (!window.speechSynthesis) return report("This browser can't speak. Read the text to the customer.");
  const { locale, name } = state.config.languages[$("lang").value];
  const prefix = locale.split("-")[0];
  const voices = window.speechSynthesis.getVoices();
  const voice = voices.find((v) => v.lang.replace("_", "-") === locale) || voices.find((v) => v.lang.startsWith(prefix));
  if (!voice && prefix !== "en") {
    return report(`This browser has no ${name} voice. Try Microsoft Edge, or read the text to the customer.`);
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = locale;
  if (voice) utterance.voice = voice;
  utterance.rate = 0.9;
  utterance.onstart = () => setState("Speaking");
  utterance.onend = utterance.onerror = () => setState("");
  window.speechSynthesis.speak(utterance);
}

const money = (value) => value == null ? "Not said" : `${state.config.currency}${value}`;
const niceDate = (iso) => iso
  ? new Date(`${iso}T00:00`).toLocaleDateString(state.config.locale, { weekday: "short", day: "numeric", month: "short" })
  : "Not said";
const fact = (term, value) => el("div", {}, el("dt", { textContent: term }), el("dd", { textContent: value }));


/** Wire up the mic button and text form; both end in the same submit function. */
function setupInput(submit) {
  if (state.config.cloud_voice.enabled && canRecord()) {
    $("mic-help").textContent = `Sarvam voice is on. Tap, speak for up to ${state.config.cloud_voice.max_seconds} seconds, then tap again.`;
  } else if (!Recognition) {
    $("mic").disabled = true;
    $("mic-help").textContent = "This browser has no built-in voice input. Use Chrome or Edge, or type below.";
  } else {
    $("mic-help").textContent = "Voice input is handled by your browser and needs internet in Chrome.";
  }
  $("mic").after(el("p", { id: "mic-state", className: "mic-state", role: "status" }));
  // Unsent words survive a dropped network or a reload.
  const key = `unsent${location.pathname}${location.search}`;
  const keep = () => { try { localStorage.setItem(key, $("text").value); } catch { /* optional */ } };
  try { $("text").value = localStorage.getItem(key) || ""; } catch { /* optional */ }
  const send = async (text) => {
    keep();
    setState("Thinking");
    try { await submit(text); } finally { keep(); setState(""); }
  };
  $("text").oninput = keep;
  $("mic").onclick = () => toggleMic(send);
  $("say").onsubmit = (event) => { event.preventDefault(); send($("text").value); };
}