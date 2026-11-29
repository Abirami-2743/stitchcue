"""Map Tamil, Hindi (or any configured language) words to the English the parser reads."""
import re
import unicodedata


def to_english(text: str, words: dict[str, str]) -> str:
    """Replace whole words or phrases, longest first. Unknown words (names) are kept."""
    text = unicodedata.normalize("NFC", text).replace("।", ". ")
    if not words:
        return text
    table = {unicodedata.normalize("NFC", k): v for k, v in words.items()}
    keys = "|".join(re.escape(k) for k in sorted(table, key=len, reverse=True))
    # (?<!\S) and (?!...) instead of \b: Indian vowel signs are not "word" characters to Python
    return re.sub(rf"(?<!\S)(?:{keys})(?=$|[\s.,!?;:])", lambda m: table[m[0]], text)
