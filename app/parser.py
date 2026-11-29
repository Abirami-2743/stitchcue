"""Rule-based order understanding. No AI key, no network, same input -> same output.

Everything shop-specific (garments, words, limits) comes from the config.
"""
import calendar
import re
from datetime import date, timedelta

from .numbers import words_to_digits
from .translate import to_english

NUM = r"(\d+(?:\.\d+)?)"
WEEKDAYS = [d.lower() for d in calendar.day_name]
# thirteen/thirty ... nineteen/ninety are easy to mishear
SOUND_ALIKE = {a: b for teen in range(13, 20) for a, b in ((teen, (teen - 10) * 10), ((teen - 10) * 10, teen))}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}


def normalise(text: str) -> str:
    text = text.lower().replace("₹", " rupees ")
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)  # 1,200 -> 1200
    text = re.sub(r"\.(?!\d)|[,;!?:]", " | ", text)    # keep clause breaks
    text = re.sub(r"v[\s-]neck", "v neck", text)
    text = " ".join(words_to_digits(text).split())
    # "6 hundred" (digit then word, common in mixed speech) and "halfpast 36" (साढ़े)
    text = re.sub(r"\b(\d+) (hundred|thousand)\b", lambda m: str(int(m[1]) * (100 if m[2] == "hundred" else 1000)), text)
    return re.sub(r"\bhalfpast (\d+)\b", r"\1.5", text)


def _alternation(words: list[str]) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


def _stop_words(config: dict) -> set[str]:
    phrases: list[str] = []
    for key in ("name", "phone", "price", "advance", "due", "note"):
        phrases += config["keywords"][key]
    for group in ("garments", "measurements"):
        for item in config[group].values():
            phrases += item["words"]
    for option in config["options"].values():
        for synonyms in option["values"].values():
            phrases += synonyms
    return {p.split()[0] for p in phrases} | set(config["keywords"]["not_names"]) | {"is", "wants", "needs", "a", "an", "one", "the", "and", "with"}


def parse_date(phrase: str, today: date) -> date | None:
    if "day after tomorrow" in phrase:
        return today + timedelta(days=2)
    if "tomorrow" in phrase:
        return today + timedelta(days=1)
    if re.search(r"\btoday\b", phrase):
        return today
    if m := re.search(r"\b(\d{1,3}) (day|week)s?\b", phrase):
        return today + timedelta(days=int(m[1]) * (7 if m[2] == "week" else 1))
    if "next week" in phrase:
        return today + timedelta(days=7)
    for index, day in enumerate(WEEKDAYS):
        if re.search(rf"\b{day}\b", phrase):
            return today + timedelta(days=(index - today.weekday()) % 7 or 7)
    months = "|".join(MONTHS)
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({months})\b", phrase)
    if m:
        day_num, month = int(m[1]), MONTHS[m[2]]
    elif m := re.search(rf"\b({months}) (\d{{1,2}})(?:st|nd|rd|th)?\b", phrase):
        day_num, month = int(m[2]), MONTHS[m[1]]
    else:
        return None
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month, day_num)
        except ValueError:
            continue
        if found >= today:
            return found
    return None


def parse_order(text: str, config: dict, today: date, lang: str = "en", current_garment: str | None = None) -> tuple[dict, list[str]]:
    """Return (fields heard in this utterance, warnings to show the tailor)."""
    kw = config["keywords"]
    clean = normalise(to_english(text, config["languages"][lang]["words"]))
    fields: dict = {}
    warnings: list[str] = []
    # "length one five" -> 15: two single digits right after a measurement word
    names = "|".join(re.escape(w) for spec in config["measurements"].values() for w in spec["words"])
    clean = re.sub(rf"\b({names})\b((?: is| to)?) (\d) (\d)\b(?! *\d)", r"\1\2 \3\4", clean)

    # "32, no, 34" keeps 34 and says so
    words = _alternation(kw["self_correction"])
    pattern = rf"{NUM}(?: \|)* (?:{words})(?: \|)* (?={NUM})"
    for m in re.finditer(pattern, clean):
        warnings.append(f"You corrected yourself: using {m[2]}, not {m[1]}.")
    clean = re.sub(pattern, "", clean)

    if m := re.search(rf"\b(?:{_alternation(kw['note'])})\b(?: that)? (.+)$", clean):
        fields["notes"] = m[1].replace(" |", ",").strip(" ,").capitalize()
        clean = clean[: m.start()]  # words inside a note must not change the order

    stop = _stop_words(config)
    # Keywords are tried in config order, so "this is Priya" wins over a stray "customer ..."
    for keyword in kw["name"]:
        for m in re.finditer(rf"\b{re.escape(keyword)}\b(?: to)? (?=([^\d|]+))", clean):
            name = []
            for word in m[1].split():
                if word in stop or word in WEEKDAYS or len(name) == 3:
                    break
                name.append(word)
            if name:
                fields["customer_name"] = " ".join(name).title()
                break
        if "customer_name" in fields:
            break

    for key, garment in config["garments"].items():
        if re.search(rf"\b(?:{_alternation(garment['words'])})\b", clean):
            fields["garment"] = key
            break

    if m := re.search(rf"\b(?:{_alternation(kw['phone'])})\b(?: is| to)? ((?:\d[ -]?)+)", clean):
        digits = re.sub(r"\D", "", m[1])
        if len(digits) == config["phone_digits"]:
            fields["phone"] = digits
        else:
            warnings.append(f"Phone number needs {config['phone_digits']} digits, heard {len(digits)}.")

    measurements = {}
    # One pass over all words, longest first, so "sleeve length" is never also read as "length".
    word_to_key = {w: key for key, spec in config["measurements"].items() for w in spec["words"]}
    heard: dict[str, float] = {}
    for word, number in re.findall(rf"\b({_alternation(list(word_to_key))})\b(?: size| is| to| of)* {NUM}", clean):
        heard[word_to_key[word]] = float(number)  # a later correction wins
    for key, value in heard.items():
        spec = config["measurements"][key]
        # limits depend on the garment: a 40 inch length is fine for a pant, not a blouse
        limits = config["garments"].get(fields.get("garment") or current_garment, {}).get("limits", {})
        low, high = limits.get(key, (spec["min"], spec["max"]))
        if low <= value <= high:
            measurements[key] = value
        else:
            other = SOUND_ALIKE.get(value)
            if other and low <= other <= high:
                warnings.append(f"{spec['label']}: did you mean {other} or {value:g}? Say it digit by digit.")
            else:
                warnings.append(f"{spec['label']} {value:g} looks wrong. Say it again.")
    if measurements:
        fields["measurements"] = measurements
    for key in ("front_neck", "back_neck"):  # "deep back neck" has no number: ask, never guess
        spec = config["measurements"][key]
        if key not in heard and re.search(rf"\b(?:{_alternation(spec['words'])})\b", clean):
            warnings.append(f"{spec['label']}: how many inches?")

    options = {}
    for key, option in config["options"].items():
        hits = [(m.start(), label) for label, words in option["values"].items()
                for m in re.finditer(rf"\b(?:{_alternation(words)})\b", clean)]
        if hits:
            options[key] = max(hits)[1]
    if options:
        fields["options"] = options

    for field in ("price", "advance"):
        pattern = rf"\b(?:{_alternation(kw[field])})\b(?: is| to| of| rupees| rs)* {NUM}"
        if found := re.findall(pattern, clean):
            fields[field] = float(found[-1])

    if "advance" not in fields:  # "200 already paid": the amount comes first
        if found := re.findall(rf"{NUM}(?: rupees)? (?:{_alternation(kw['paid_after'])})\b", clean):
            fields["advance"] = float(found[-1])

    if "price" not in fields:  # "600 rupees", but not the advance amount
        rest = re.sub(rf"\b(?:{_alternation(kw['advance'])})\b(?: is| to| of| rupees| rs)* {NUM}(?: rupees)?", "", clean)
        if found := re.findall(rf"{NUM} rupees\b", rest):
            fields["price"] = float(found[-1])

    if m := re.search(rf"\b(?:{_alternation(kw['due'])})\b([^|]*)", clean):
        when = parse_date(m[1], today)
        if not when:  # "Friday delivery": the date often comes first in everyday speech
            when = parse_date(" ".join(clean[: m.start()].split()[-4:]), today)
        if when:
            fields["due_date"] = when.isoformat()
        else:
            warnings.append("Couldn't understand the delivery date. Try 'due Friday' or 'due 5 December'.")
    elif when := parse_date(re.sub(r"\btoday\b|\b\d+ (?:day|week)s?\b", "", clean), today):
        fields["due_date"] = when.isoformat()  # just "Tuesday" is a delivery date too

    return fields, warnings


def is_yes(reply: str, config: dict, lang: str = "en") -> bool:
    """A yes only counts when nothing in the reply hesitates or asks for a change."""
    clean = normalise(to_english(reply, config["languages"][lang]["words"]))
    said = lambda words: re.search(rf"\b(?:{_alternation(words)})\b", clean)
    return bool(said(config["keywords"]["yes"])) and not said(config["keywords"]["no"])