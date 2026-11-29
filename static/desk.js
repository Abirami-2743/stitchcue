const openSlip = (id) => { location.href = `/slip?id=${id}`; };

async function submit(text) {
  if (!text.trim()) return say("Say or type the order first.");
  say("");
  try {
    if (await handleCommand(text, null, async () => { say("Order updated."); await renderBoard(); })) return;
    const order = await api("/orders", { method: "POST", body: { text, lang: $("lang").value } });
    remember(order.id, { heard: text, warnings: order.warnings });
    $("text").value = "";
    openSlip(order.id);
  } catch (error) {
    say(`${error.message} Heard: "${text}"`);
  }
}

/** A small log of how confirmation is going. */
function renderLog(orders) {
  const confirmed = orders.filter((o) => o.confirmed_at);
  const seconds = confirmed.map((o) => (new Date(o.confirmed_at) - new Date(o.created_at)) / 1000).sort((a, b) => a - b);
  const corrections = orders.reduce((sum, o) => sum + (o.data.corrections || 0), 0);
  $("log").textContent = confirmed.length
    ? `Confirmed: ${confirmed.length}. Median time to confirm: ${Math.round(seconds[Math.floor(seconds.length / 2)])} s. Corrections: ${corrections}.`
    : `Corrections so far: ${corrections}.`;
}

async function renderBoard() {
  const last = state.config.statuses.at(-1);
  const rank = (o) => `${o.status === last ? 1 : 0}${o.data.due_date || "9999"}`;
  const orders = (await api("/orders")).sort((a, b) => rank(a).localeCompare(rank(b)));
  renderLog(orders);
  if (!orders.length) {
    const samples = el("button", { type: "button", textContent: "Load two sample orders" });
    samples.onclick = async () => {
      try { await api("/samples", { method: "POST" }); await renderBoard(); } catch (error) { say(error.message); }
    };
    $("orders").replaceChildren(el("p", { className: "hint", textContent: "No orders yet. Speak the first one above." }), samples);
    return;
  }
  $("orders").replaceChildren(...orders.map((order) => {
    const data = order.data;
    const label = state.config.garments[data.garment]?.label ?? "Garment not set";
    return el("article", { className: "order" },
      el("div", {},
        el("p", {}, el("strong", { textContent: `#${order.id} ${data.customer_name ?? "No name"}, ${label}${data.phone ? `, phone ending ${data.phone.slice(-4)}` : ""}` })),
        el("p", { className: "hint", textContent: `${order.status}. Delivery: ${niceDate(data.due_date)}. Price: ${money(data.price)}` })),
      el("a", { className: "button", href: `/slip?id=${order.id}`, textContent: "Open slip" }));
  }));
}

async function start() {
  state.config = await api("/config");
  $("shop").textContent = state.config.shop_name;
  setupLanguage(() => { $("text").placeholder = state.config.languages[language()].example; });
  $("text").placeholder = state.config.languages[language()].example;
  $("examples").replaceChildren(...state.config.examples.slice(0, 2).map((text) => el("li", {},
    el("button", { type: "button", textContent: text, onclick: () => { $("text").value = text; $("text").focus(); } }))));
  setupInput(submit);
  await renderBoard();
}

start().catch(() => say("Couldn't reach the server. Check that it's running, then reload."));