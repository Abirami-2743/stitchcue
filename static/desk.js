const openSlip = (id) => { location.href = `/slip?id=${id}`; };

async function submit(text) {
  if (!text.trim()) return say("Say or type the order first.");
  say("");
  try {
    const order = await api("/orders", { method: "POST", body: { text, lang: $("lang").value } });
    remember(order.id, { heard: text, warnings: order.warnings });
    openSlip(order.id);
  } catch (error) {
    say(`${error.message} Heard: "${text}"`);
  }
}

async function renderBoard() {
  const orders = await api("/orders");
  if (!orders.length) {
    $("orders").replaceChildren(el("p", { className: "hint", textContent: "No orders yet. Speak the first one above." }));
    return;
  }
  $("orders").replaceChildren(...orders.map((order) => {
    const data = order.data;
    const label = state.config.garments[data.garment]?.label ?? "Garment not set";
    return el("article", { className: "order" },
      el("div", {},
        el("p", {}, el("strong", { textContent: `#${order.id} ${data.customer_name ?? "No name"}, ${label}` })),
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
