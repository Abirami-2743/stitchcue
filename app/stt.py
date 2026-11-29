"""Optional Sarvam voice: speech-to-text and text-to-speech. Used only when SARVAM_API_KEY is set.

The key stays on the server and audio is passed through without being saved.
"""
import base64
import json
import os
import urllib.error
import urllib.request
import uuid


class SpeechError(Exception):
    pass


def api_key() -> str:
    return os.getenv("SARVAM_API_KEY", "").strip()


_used = {"day": None, "calls": 0}


def spend(day: str, limit: int) -> None:
    """Cap paid calls per day so a public link can't drain the credits. Resets if the server restarts."""
    if _used["day"] != day:
        _used.update(day=day, calls=0)
    if _used["calls"] >= limit:
        raise SpeechError("Sarvam voice: today's limit is used up.")
    _used["calls"] += 1


def _multipart(fields: dict[str, str], audio: bytes, content_type: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    body = b""
    for name, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech"\r\n'
             f"Content-Type: {content_type}\r\n\r\n").encode() + audio + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def _send(request: urllib.request.Request) -> dict:
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        reason = {403: "the API key was rejected", 429: "the usage limit was reached"}.get(error.code, f"error {error.code}")
        raise SpeechError(f"Sarvam voice failed: {reason}.") from error
    except (OSError, ValueError) as error:
        raise SpeechError("Couldn't reach Sarvam voice.") from error


def synthesise(text: str, locale: str, settings: dict) -> bytes:
    """Return the sentence as MP3 audio."""
    payload = {"text": text[:2500], "language_code": locale, "model": settings["model"],
               "speaker": settings["speaker"], "pace": settings["pace"], "output_audio_codec": "mp3"}
    request = urllib.request.Request(settings["url"], data=json.dumps(payload).encode(), method="POST",
                                     headers={"api-subscription-key": api_key(), "Content-Type": "application/json"})
    try:
        return base64.b64decode(_send(request)["audios"][0])
    except (KeyError, IndexError, ValueError) as error:
        raise SpeechError("Sarvam voice returned no audio.") from error


def transcribe(audio: bytes, content_type: str, locale: str, settings: dict) -> str:
    fields = {"model": settings["model"], "mode": settings["mode"], "language_code": locale}
    body, header = _multipart(fields, audio, content_type)
    request = urllib.request.Request(settings["url"], data=body, method="POST",
                                     headers={"api-subscription-key": api_key(), "Content-Type": header})
    return _send(request).get("transcript", "").strip()