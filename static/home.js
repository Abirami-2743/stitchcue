const stars = (n) => "★".repeat(n) + "☆".repeat(5 - n);

async function start() {
  const reviews = await api("/reviews");
  if (!reviews.length) {
    $("review-list").replaceChildren(el("p", { textContent: "No reviews yet. A customer can leave one once their order is delivered." }));
    return;
  }
  const average = reviews.reduce((sum, r) => sum + r.rating, 0) / reviews.length;
  $("average").textContent = `${average.toFixed(1)} out of 5 from ${reviews.length} delivered order${reviews.length > 1 ? "s" : ""}`;
  $("review-list").replaceChildren(...reviews.slice(0, 6).map((r) => el("figure", {},
    el("p", { className: "stars", textContent: stars(r.rating), ariaLabel: `${r.rating} out of 5` }),
    el("blockquote", { textContent: r.comment }),
    el("figcaption", { textContent: r.name }))));
}

start().catch(() => { $("review-list").textContent = "Reviews couldn't load. Reload the page."; });
