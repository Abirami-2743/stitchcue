"""Business rules: what is missing, what gets read aloud, what may happen next."""
from datetime import date


def empty_order() -> dict:
    return {"customer_name": None, "phone": None, "garment": None, "measurements": {},
            "options": {}, "due_date": None, "price": None, "advance": None, "notes": None}


def merge(data: dict, heard: dict, config: dict) -> dict:
    merged = {**data, **{k: v for k, v in heard.items() if k not in ("measurements", "options")}}
    for group in ("measurements", "options"):
        merged[group] = {**data.get(group, {}), **heard.get(group, {})}
    garment = config["garments"].get(merged["garment"])
    if garment:  # drop anything that doesn't apply to this garment
        for group in ("measurements", "options"):
            merged[group] = {k: v for k, v in merged[group].items() if k in garment[group]}
    return merged


def problems(data: dict, config: dict, today: date) -> list[str]:
    """Everything that must be fixed before the customer can confirm."""
    names = {"customer_name": "customer name", "garment": "garment", "due_date": "delivery date", "price": "price"}
    found = [f"Add the {names.get(f, f)}." for f in config["required"] if data.get(f) in (None, "")]
    garment = config["garments"].get(data.get("garment"))
    if garment:
        found += [f"Add the {config['measurements'][m]['label'].lower()} measurement."
                  for m in garment["required_measurements"] if m not in data["measurements"]]
    if data.get("advance") is not None and data.get("price") is not None and data["advance"] > data["price"]:
        found.append("Advance is more than the price.")
    if data.get("due_date") and date.fromisoformat(data["due_date"]) < today:
        found.append("Delivery date is in the past.")
    return found


def read_back(data: dict, config: dict, lang: str = "en", intro: str = "intro") -> str:
    """The sentence spoken to the customer, built from that language's templates."""
    pack = config["languages"][lang]
    line, terms = pack["readback"], pack["terms"]
    key = data.get("garment")
    garment = terms.get(key) or config["garments"].get(key, {}).get("label") or terms["garment"]
    if lang == "en":
        garment = garment.lower()
    parts = [line[intro].format(name=data.get("customer_name") or terms["customer"], garment=garment)]
    sizes = [f"{terms.get(k) or config['measurements'][k]['label']} {v:g}" for k, v in data["measurements"].items()]
    if sizes:
        parts.append(line["sizes"].format(list=", ".join(sizes)))
    if data["options"]:
        parts.append(", ".join(terms.get(v, v) for v in data["options"].values()) + ".")
    if data.get("notes"):
        parts.append(line["note"].format(note=data["notes"]))
    if data.get("due_date"):
        due = date.fromisoformat(data["due_date"])
        parts.append(line["due"].format(weekday=pack["weekdays"][due.weekday()], day=due.day,
                                        month=pack["months"][due.month - 1]))
    if data.get("price") is not None:
        parts.append(line["price"].format(price=f"{data['price']:g}"))
        if data.get("advance") is not None:
            parts.append(line["advance"].format(advance=f"{data['advance']:g}",
                                                balance=f"{data['price'] - data['advance']:g}"))
    parts.append(line["question"])
    return " ".join(parts)


def next_status(current: str, config: dict) -> str | None:
    """Statuses move one step at a time; only confirmation can leave 'draft'."""
    flow = config["statuses"]
    index = flow.index(current)
    return flow[index + 1] if 0 < index < len(flow) - 1 else None