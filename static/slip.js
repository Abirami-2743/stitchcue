const id = Number(new URLSearchParams(location.search).get("id"));

/** Run an action, show any error, then reload the order so the screen is current. */
async function run(action) {
  say("");
  try { await action(); } catch (error) { say(error.message); }
  const warnings = state.order?.warnings;
  try {
    state.order = { ...(await api(`/orders/${id}`)), warnings };
  } catch { return; } // offline or discarded: keep what is on screen and its message
  renderSlip();
}

function showHeard(text) {
  $("heard").hidden = !text;
  $("heard").textContent = text ? `Heard: "${text}". Check the slip matches.` : "";
}

let misses = 0;

/** Nothing understood: ask again, then ask for the number only, then show a number pad. */
function retry(order) {
  const prompts = order.retries[$("lang").value];
  if (!prompts.length) return;
  misses += 1;
  if (misses <= prompts.length) {
    say(prompts[misses - 1]);
    return speak(prompts[misses - 1]);
  }
  const input = el("input", { type: "number", inputMode: "decimal", step: "0.25", min: 0, required: true });
  input.setAttribute("aria-label", order.asks[$("lang").value]);
  const pad = el("form", { id: "pad" }, el("label", { textContent: order.asks[$("lang").value] }), input,
    el("button", { className: "primary", textContent: "Add number" }));
  pad.onsubmit = (event) => { event.preventDefault(); pad.remove(); submit(input.value); };
  $("pad")?.remove();
  $("message").after(pad);
  input.focus();
}

function submit(text) {
  if (!text.trim()) return say("Say or type the change first.");
  showHeard(text);
  return run(async () => {
    const isCommand = await handleCommand(text, id, async (action) => {
      if (action.intent === "cancel") location.href = "/desk";
    });
    if (isCommand) return;
    const before = state.order.version;
    state.order = await api(`/orders/${id}/speech`, { method: "POST", body: { text, lang: $("lang").value } });
    if (state.order.version === before && state.order.status === "draft") {
      $("text").value = "";
      return retry(state.order);
    }
    misses = 0;
    $("pad")?.remove();
    state.changed = state.order.changed || [];
    $("text").value = "";
    speakNext(state.order);
  });
}

const audioUrl = (kind) => `/api/orders/${id}/speech-audio?lang=${$("lang").value}&kind=${kind}`;

/** Say what changed, otherwise ask for the next missing detail. */
function speakNext(order) {
  const lang = $("lang").value;
  if (order.announcement) speak(order.announcement, `/api/spoken/${order.announcement_audio}`);
  else if (order.asks[lang]) speak(order.asks[lang], audioUrl("ask"));
}

function share(order) {
  const text = order.summaries[$("lang").value];
  const copy = () => navigator.clipboard.writeText(text)
    .then(() => say("Copied. Paste it into a message to the customer."), () => say(text));
  if (navigator.share) navigator.share({ text }).catch(copy);
  else copy();
}

const confirmOrder = (reply) => run(async () => {
  const { version } = state.order;  // the version the customer actually heard
  state.order = await api(`/orders/${id}/confirm`, { method: "POST", body: { reply, version, lang: $("lang").value } });
});

const advance = () => run(() =>
  api(`/orders/${id}/advance`, { method: "POST", body: { version: state.order.version } }));

async function discard() {
  try {
    await api(`/orders/${id}`, { method: "DELETE" });
    location.href = "/desk";
  } catch (error) { say(error.message); }
}

function completeness(order) {
  if (!order) return 0;
  if (order.status !== "draft") return 100;
  const garment = state.config.garments[order.data.garment];
  const needed = state.config.required.length + (garment ? garment.required_measurements.length : 1);
  return Math.max(0, Math.round(100 * (needed - order.problems.length) / needed));
}

function renderSlip() {
  const body = $("slip-body");
  const order = state.order;
  const done = completeness(order);
  $("tape-fill").style.width = `${done}%`;
  $("tape-fill").parentElement.setAttribute("aria-valuenow", done);
  const { config } = state;
  const data = order.data;
  const garment = config.garments[data.garment];
  $("badge").textContent = `#${order.id} ${order.status}`;
  $("badge").className = `badge ${order.status === "draft" ? "" : "confirmed"}`;

  const keys = garment ? garment.measurements : Object.keys(data.measurements);
  const sizes = el("dl", { className: "sizes" }, ...keys
    .filter((k) => data.measurements[k] != null || garment?.required_measurements.includes(k))
    .map((k) => {
      const box = fact(config.measurements[k].label, data.measurements[k] ?? "?");
      if (data.measurements[k] == null) box.className = "missing";
      else if (state.changed?.includes(k)) box.className = "changed";
      return box;
    }));

  const facts = el("dl", { className: "facts" },
    fact("Delivery", niceDate(data.due_date)),
    fact("Price", money(data.price)),
    fact("Advance", money(data.advance)),
    fact("Phone", data.phone ?? "Not said"),
    ...Object.entries(data.options).map(([k, v]) => fact(config.options[k].label, v)),
    data.notes && fact("Note", data.notes));

  const issues = [...(order.warnings || []), ...order.problems];
  body.replaceChildren(
    el("p", { className: "who", textContent: `${data.customer_name ?? "Name needed"}, ${garment?.label ?? "garment needed"}` }),
    sizes, facts,
    order.asks[$("lang").value] ? el("p", { className: "ask", textContent: order.asks[$("lang").value] }) : "",
    issues.length ? el("ul", { className: "todo" }, ...issues.map((t) => el("li", { textContent: t }))) : "",
    order.status !== "draft" ? progressPanel(order)
      : order.customer_reply && !order.problems.length ? tailorPanel() : readBackPanel(order),
  );
  $("correct").hidden = !["draft", "confirmed"].includes(order.status);
}

function progressPanel(order) {
  const delivered = order.status === state.config.statuses.at(-1);
  return el("div", { className: "readback" },
    el("p", {
      className: "stamp",
      textContent: order.status === "confirmed" ? "Customer and tailor confirmed. Ready to cut." : `Order status: ${order.status}`,
    }),
    el("button", { type: "button", textContent: "Share customer copy", onclick: () => share(order) }),
    order.next_status && el("button", {
      type: "button", className: "primary", textContent: `Mark as ${order.next_status}`, onclick: advance,
    }),
    delivered && (order.reviewed
      ? el("p", {}, "Review saved. ", el("a", { href: "/#reviews", textContent: "See reviews" }))
      : reviewForm()));
}

function reviewForm() {
  const rating = el("select", { id: "rating", required: true },
    el("option", { value: "", textContent: "Choose a rating" }),
    ...[5, 4, 3, 2, 1].map((n) => el("option", { value: n, textContent: `${n} out of 5` })));
  const comment = el("textarea", { id: "comment", rows: 3, minLength: 3, maxLength: 300, required: true });
  const form = el("form", {},
    el("h3", { textContent: "Customer's review" }),
    el("label", { htmlFor: "rating", textContent: "Rating" }), rating,
    el("label", { htmlFor: "comment", textContent: "In the customer's words. Their first name is shown publicly." }), comment,
    el("button", { className: "primary", textContent: "Save review" }));
  form.onsubmit = (event) => {
    event.preventDefault();
    run(() => api(`/orders/${id}/review`, { method: "POST", body: { rating: Number(rating.value), comment: comment.value } }));
  };
  return form;
}

const tailorConfirm = () => run(async () => {
  state.order = await api(`/orders/${id}/tailor-confirm`, { method: "POST", body: { version: state.order.version } });
});

function tailorPanel() {
  return el("div", { className: "readback" },
    el("h3", { textContent: "Customer said yes. Tailor, do you confirm?" }),
    el("p", { className: "hint", textContent: "Check the measurements against your tape. To change one, use the box below." }),
    el("div", { className: "row" },
      el("button", { type: "button", className: "primary", textContent: "Tailor confirms", onclick: tailorConfirm })));
}

function readBackPanel(order) {
  const ready = order.problems.length === 0;
  const reply = el("input", { id: "reply", placeholder: "Customer's reply, for example: yes, correct", maxLength: 200 });
  reply.setAttribute("aria-label", "Customer's reply");
  const hear = el("button", { type: "button", textContent: "Hear customer's reply", disabled: !ready, hidden: !Recognition && !useCloud() });
  let reply_session = null;
  hear.onclick = () => {
    if (reply_session) return reply_session.stop();
    hear.textContent = "Listening, tap when done";
    reply_session = listen((text) => confirmOrder(text), () => {
      reply_session = null;
      hear.textContent = "Hear customer's reply";
    });
  };
  const form = el("form", {},
    reply,
    el("div", { className: "row" },
      el("button", { className: "primary", textContent: "Customer says yes", disabled: !ready }),
      hear,
      el("button", { type: "button", textContent: "Discard draft", onclick: discard })));
  form.onsubmit = (event) => {
    event.preventDefault();
    if (reply.value.trim()) confirmOrder(reply.value);
    else say("Type what the customer answered.");
  };
  return el("div", { className: "readback" },
    el("h3", { textContent: ready ? "Read this to the customer" : "Finish the slip to confirm" }),
    ready && el("blockquote", { textContent: order.read_backs[$("lang").value] }),
    ready && el("button", { type: "button", textContent: "Play read-back aloud", onclick: (event) => speak(order.read_backs[$("lang").value], audioUrl("readback"), event.target) }),
    form);
}

async function start() {
  state.config = await api("/config");
  const note = recall(id);
  state.order = { ...(await api(`/orders/${id}`)), warnings: note.warnings };
  showHeard(note.heard);
  setupLanguage(renderSlip);
  setupInput(submit);
  window.speechSynthesis?.getVoices(); // voices load lazily
  renderSlip();
  if (note.heard) speakNext(state.order); // just created: ask the first question aloud
}

start().catch((error) => {
  $("correct").hidden = true;
  say(`${error.message} Go back to the order desk and pick an order.`);
});