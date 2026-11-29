"""Match a name spoken in one script with the same name saved in another (प्रिया / Priya).

Only consonant sounds are compared, which is loose, so it is used across scripts only
and any change to an order still needs a spoken yes.
"""
import re
import unicodedata

SAME_SOUND = str.maketrans({"b": "p", "d": "t", "g": "k", "w": "v", "c": "s", "j": "s", "z": "s", "q": "k"})


def _tidy(letters: str) -> str:
    return re.sub(r"(.)\1+", r"\1", letters.translate(SAME_SOUND))


def skeleton(word: str) -> str:
    if word.isascii():
        return _tidy(re.sub(r"[aeiouh]|[^a-z]", "", word.lower()))
    sounds = []
    for char in word:
        label = unicodedata.name(char, "")
        if " LETTER " in label:
            sounds.append(re.sub(r"[aeiouh]", "", label.split()[-1].lower()))
        elif label.endswith("ANUSVARA"):
            sounds.append("n")
    return _tidy("".join(sounds))


def _script(word: str) -> str:
    return next((unicodedata.name(c, "").split(" ")[0] for c in word if c.isalpha()), "")


def mentions(text: str, name: str) -> bool:
    if re.search(rf"(?<![A-Za-z]){re.escape(name.lower())}(?![A-Za-z])", text.lower()):
        return True
    target = skeleton(name)
    return len(target) >= 2 and any(
        _script(word) != _script(name) and skeleton(word) == target for word in text.split())