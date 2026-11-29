"""What the app says back: the next question, changes, due orders and spoken commands.

Sentences come from the language files, so wording changes need no code.
"""
import re
from datetime import date, timedelta

from .names import mentions
from .orders import read_back
from .parser import normalise
from .translate import to_english


def _term(key: str, config: dict, lang: str) -> str:
    return config["languages"][lang]["terms"].get(key) or config["measurements"].get(key, {}).get("label", key)


def spoken_date(iso: str, config: dict, lang: str) -> str:
    day, pack = date.fromisoformat(iso), config["languages"][lang]
    return f"{pack['weekdays'][day.weekday()]}, {day.day} {pack['months'][day.month - 1]}"


def missing_measurement(data: dict, config: dict) -> str | None:
    garment = config["garments"].get(data.get("garment"), {})
    return next((m for m in garment.get("required_measurements", []) if m not in data["measurements"]), None)


def next_question(data: dict, config: dict, lang: str) -> str | None:
    """One missing detail at a time."""
    say = config["languages"][lang]["replies"]
    if not data.get("customer_name"):
        return say["ask_name"]
    if not data.get("garment"):
        return say["ask_garment"]
    if field := missing_measurement(data, config):
        return say["ask_measurement"].format(field=_term(field, config, lang).lower())
    if not data.get("due_date"):
        return say["ask_due"]
    return None


def changes(old: dict, new: dict, config: dict, lang: str) -> tuple[list[str], str]:
    """Values that were replaced (not merely added), for highlighting and announcing."""
    pairs = [(k, old["measurements"].get(k), v) for k, v in new["measurements"].items()]
    pairs += [(k, old.get(k), new.get(k)) for k in ("price", "advance", "due_date")]
    keys, sentences = [], []
    for key, before, after in pairs:
        if before is None or before == after:
            continue
        show = (lambda v: spoken_date(v, config, lang)) if key == "due_date" else (lambda v: f"{v:g}")
        keys.append(key)
        sentences.append(config["languages"][lang]["replies"]["changed"].format(
            field=_term(key, config, lang), old=show(before), new=show(after)))
    return keys, " ".join(sentences)


def summary(data: dict, config: dict, lang: str) -> str:
    """The read-back without its closing question, used as the customer's copy."""
    question = config["languages"][lang]["readback"]["question"]
    return f"{config['shop_name']}: " + read_back(data, config, lang).removesuffix(question).strip()


def tailor_summary(data: dict, config: dict, lang: str) -> str:
    """The order told to the tailor: no greeting to the customer and no question."""
    question = config["languages"][lang]["readback"]["question"]
    return read_back(data, config, lang, "tailor_intro").removesuffix(question).strip()


def detect(text: str, config: dict, lang: str) -> str | None:
    """Is this a command rather than order details?"""
    clean = normalise(to_english(text, config["languages"][lang]["words"])).replace("|", " ")
    words = clean.split()
    has = lambda word: re.search(rf"\b{word}\b", clean)
    if has("due") and "this week" in " ".join(words):
        return "due_week"
    if has("read") and has("order"):
        return "read"
    if has("completed") and (has("order") or len(words) <= 3):
        return "completed"
    for command in ("repeat", "stop", "cancel"):
        if has(command) and len(words) <= 4:
            return command
    return None


def find_orders(text: str, orders: list[dict], config: dict, lang: str) -> list[dict]:
    """By order number if one was said, otherwise by name, preferring unfinished orders."""
    clean = normalise(to_english(text, config["languages"][lang]["words"])).replace("|", " ")
    if m := re.search(r"(?:\border|\bnumber|#) *(?:number )?(\d+)\b", clean):
        return [o for o in orders if o["id"] == int(m[1])]
    named = [o for o in orders if o["data"].get("customer_name")]
    # A second name narrows the search; a first name alone finds everyone who has it.
    matches = ([o for o in named if " " in o["data"]["customer_name"] and mentions(text, o["data"]["customer_name"])]
               or [o for o in named if mentions(text, o["data"]["customer_name"].split()[0])])
    return [o for o in matches if o["status"] != config["statuses"][-1]] or matches


def same_first_name(name: str, orders: list[dict], config: dict) -> list[dict]:
    """Undelivered orders that could be mistaken for this customer's."""
    first = name.split()[0]
    return sorted((o for o in orders if o["status"] != config["statuses"][-1]
                   and (other := o["data"].get("customer_name")) and mentions(other.split()[0], first)),
                  key=lambda o: o["id"])


def list_matches(matches: list[dict], config: dict, lang: str) -> str:
    say = config["languages"][lang]["replies"]
    items = []
    for order in sorted(matches, key=lambda o: o["id"]):
        data = order["data"]
        garment = (config["languages"][lang]["terms"].get(data["garment"]) or config["garments"][data["garment"]]["label"]
                   if data.get("garment")
                   else config["languages"][lang]["terms"]["garment"])
        item = say["several_item"].format(
            id=order["id"], name=data["customer_name"], garment=garment,
            date=spoken_date(data["due_date"], config, lang) if data.get("due_date") else "?")
        if data.get("phone"):
            item += say["several_phone"].format(digits=" ".join(data["phone"][-4:]))
        items.append(item)
    return say["several"].format(count=len(matches), list="; ".join(items))


def retry_prompts(data: dict, config: dict, lang: str) -> list[str]:
    field = missing_measurement(data, config)
    if not field:
        return []
    say = config["languages"][lang]["replies"]
    return [say["retry_repeat"].format(field=_term(field, config, lang).lower()), say["retry_number"]]


def due_this_week(orders: list[dict], config: dict, lang: str, today: date) -> str:
    """Unfinished orders due in the next seven days, earliest first."""
    say, last = config["languages"][lang]["replies"], config["statuses"][-1]
    end = (today + timedelta(days=7)).isoformat()
    due = sorted((o for o in orders if o["status"] != last
                  and today.isoformat() <= (o["data"].get("due_date") or "") <= end),
                 key=lambda o: o["data"]["due_date"])
    if not due:
        return say["due_none"]
    items = [say["due_item"].format(name=o["data"].get("customer_name") or "?",
                                    date=spoken_date(o["data"]["due_date"], config, lang),
                                    state=say["unconfirmed" if o["status"] == "draft" else "confirmed"])
             for o in due]
    return say["due_intro"].format(count=len(due)) + " " + " ".join(items)