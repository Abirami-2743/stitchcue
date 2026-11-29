"""Map Tamil, Hindi (or any configured language) words to the English the parser reads."""
import re
import unicodedata


def to_english(text: str, words: dict[str, str]) -> str:
    """Replace whole words or phrases, longest first. Unknown words (names) are kept."""
    text = unicodedata.normalize("NFC", text).replace("।", ". ")
    if not words:
        return text
    table = {unicodedata.normalize("NFC", k): v for k, v in words.items()}
    # "re:" entries are patterns, for words that take many endings (weekdays and the like)
    for pattern in [k for k in table if k.startswith("re:")]:
        text = re.sub(rf"(?<!\S)(?:{pattern[3:]})(?=$|[\s.,!?;:])", table.pop(pattern), text)
    text = re.sub(r"(?<=\d)-?(?:ஆம்|ம்)(?=$|[\s.,!?;:])", "", text)  # 5ஆம் -> 5
    keys = "|".join(re.escape(k) for k in sorted(table, key=len, reverse=True))
    # (?<!\S) and (?!...) instead of \b: Indian vowel signs are not "word" characters to Python
    return re.sub(rf"(?<!\S)(?:{keys})(?=$|[\s.,!?;:])", lambda m: table[m[0]], text)