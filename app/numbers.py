"""Turn spoken English numbers into digits: 'thirty six and a half' -> '36.5'."""
import re

UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: (i + 2) * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000}


def _read_number(tokens: list[str], i: int) -> tuple[int | None, int]:
    """Read one number starting at tokens[i]; return (value, next index).

    Adjacent single digits stay separate so phone numbers survive.
    """
    total, current, last = 0, 0, None
    while i < len(tokens):
        word = tokens[i]
        if word in UNITS and (last is None or last == "scale" or (last == "tens" and 0 < UNITS[word] < 10)):
            current += UNITS[word]
            last = "unit"
        elif word in TENS and last in (None, "scale"):
            current += TENS[word]
            last = "tens"
        elif word in SCALES and last not in (None, "scale") or (word == "thousand" and last == "scale"):
            if word == "hundred":
                current *= 100
            else:
                total, current = total + current * 1000, 0
            last = "scale"
        elif word == "and" and last == "scale" and i + 1 < len(tokens) and (tokens[i + 1] in UNITS or tokens[i + 1] in TENS):
            i += 1
            continue
        else:
            break
        i += 1
    return (total + current if last else None), i


def words_to_digits(text: str) -> str:
    tokens = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text).split()
    out: list[str] = []
    i = 0
    while i < len(tokens):
        value, end = _read_number(tokens, i)
        if value is None:
            out.append(tokens[i])
            i += 1
        else:
            out.append(str(value))
            i = end
    joined = " ".join(out)
    joined = re.sub(r"(\d+) and (?:a |one )?half\b", r"\1.5", joined)
    joined = re.sub(r"(\d+) and (?:a )?quarter\b", r"\1.25", joined)
    return re.sub(r"(\d+) point (\d)\b", r"\1.\2", joined)
