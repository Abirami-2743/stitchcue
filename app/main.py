"""HTTP API plus the static web app."""
import hashlib
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import assistant, store, stt
from .config import ROOT, get_config
from .orders import empty_order, merge, next_status, problems, read_back
from .parser import is_yes, normalise, parse_order

app = FastAPI(title="StitchCue")


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    lang: str = "en"


class Confirmation(BaseModel):
    version: int
    reply: str = Field(min_length=1, max_length=200)
    lang: str = "en"


class Version(BaseModel):
    version: int


class Command(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    lang: str = "en"
    order_id: int | None = None
    pending: bool = False  # True when this is the yes/no answer to a command


class Review(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=3, max_length=300)


def today() -> date:
    return datetime.now(ZoneInfo(get_config()["timezone"])).date()


def known(lang: str) -> str:
    if lang not in get_config()["languages"]:
        raise HTTPException(422, "That language isn't set up.")
    return lang


# Only sentences the server itself wrote can be turned into audio.
spoken: dict[str, tuple[str, str]] = {}


def remember(sentence: str, lang: str) -> str:
    key = hashlib.sha256(f"{lang}:{sentence}".encode()).hexdigest()[:20]
    spoken[key] = (sentence, lang)
    while len(spoken) > 200:
        spoken.pop(next(iter(spoken)))
    return key


def charge() -> None:
    try:
        stt.spend(today().isoformat(), get_config()["cloud_daily_limit"])
    except stt.SpeechError as error:
        raise HTTPException(429, str(error)) from error


def audio_for(sentence: str, lang: str) -> Response:
    config = get_config()
    if not stt.api_key():
        raise HTTPException(503, "Sarvam voice: key not set.")
    charge()
    try:
        audio = stt.synthesise(sentence, config["languages"][lang]["locale"], config["cloud_speech"])
    except stt.SpeechError as error:
        raise HTTPException(502, str(error)) from error
    return Response(audio, media_type="audio/mpeg")


def view(order: dict, warnings: list[str] | None = None) -> dict:
    config = get_config()
    blocking = problems(order["data"], config, today()) if order["status"] == "draft" else []
    return {**order, "problems": blocking, "warnings": warnings or [],
            "read_backs": {code: read_back(order["data"], config, code) for code in config["languages"]},
            "summaries": {code: assistant.summary(order["data"], config, code) for code in config["languages"]},
            "asks": {code: assistant.next_question(order["data"], config, code) if order["status"] == "draft" else None
                     for code in config["languages"]},
            "retries": {code: assistant.retry_prompts(order["data"], config, code) for code in config["languages"]},
            "next_status": next_status(order["status"], config),
            "reviewed": any(r["order_id"] == order["id"] for r in store.reviews())}


def load(order_id: int) -> dict:
    order = store.get(order_id)
    if not order:
        raise HTTPException(404, "Order not found.")
    return order


def save(order: dict, version: int, **changes) -> None:
    if not store.update(order["id"], version, **changes):
        raise HTTPException(409, "This order changed. Read it to the customer again.")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config_for_browser():
    config = get_config()
    languages = {code: {k: pack[k] for k in ("name", "locale", "example", "ask_help", "ask_missed")}
                 for code, pack in config["languages"].items()}
    return {**config, "languages": languages,
            "cloud_voice": {"enabled": bool(stt.api_key()), "max_seconds": config["cloud_voice"]["max_seconds"]}}


@app.post("/api/transcribe")
async def transcribe(request: Request, lang: str = "en"):
    config = get_config()
    pack = config["languages"][known(lang)]
    if not stt.api_key():
        raise HTTPException(503, "Sarvam voice: key not set.")
    audio = await request.body()
    if not 0 < len(audio) <= 5_000_000:
        raise HTTPException(422, "The recording is empty or too long.")
    kind = request.headers.get("content-type", "audio/webm").split(";")[0]
    if not kind.startswith("audio/"):
        raise HTTPException(422, "Send an audio recording.")
    charge()
    try:
        text = await run_in_threadpool(stt.transcribe, audio, kind, pack["locale"], config["cloud_voice"])
    except stt.SpeechError as error:
        raise HTTPException(502, str(error)) from error
    return {"text": text}


@app.get("/api/orders/{order_id}/speech-audio")
def read_back_audio(order_id: int, lang: str = "en", kind: str = "readback"):
    config, data = get_config(), load(order_id)["data"]
    known(lang)
    sentence = (assistant.next_question(data, config, lang) if kind == "ask" else None) \
        or read_back(data, config, lang)
    return audio_for(sentence, lang)


@app.get("/api/spoken/{key}")
def spoken_audio(key: str):
    if key not in spoken:
        raise HTTPException(404, "That sentence has expired.")
    return audio_for(*spoken[key])


@app.post("/api/command")
def command(body: Command):
    """Voice commands. Returns intent=None when the words are ordinary order details."""
    config, lang = get_config(), known(body.lang)
    say = config["languages"][lang]["replies"]

    def reply(intent, sentence="", order=None):
        return {"intent": intent, "say": sentence, "audio": remember(sentence, lang) if sentence else None,
                "order_id": order["id"] if order else None, "version": order["version"] if order else None}

    if body.pending:
        yes = is_yes(body.text, config, lang)
        return reply("yes" if yes else "no", "" if yes else say["kept"])
    intent = assistant.detect(body.text, config, lang)
    if intent in (None, "repeat", "stop"):
        return reply(intent)
    orders = store.all_orders()
    if intent == "due_week":
        return reply(intent, assistant.due_this_week(orders, config, lang, today()))
    matches = assistant.find_orders(body.text, orders, config, lang)
    if not matches and body.order_id:
        matches = [load(body.order_id)]
    if len(matches) > 1:
        return reply("none", assistant.list_matches(matches, config, lang))
    if not matches:
        return reply("none", say["not_found"])
    order = matches[0]
    if intent == "read":
        warning = say["not_confirmed"] + " " if order["status"] == "draft" else ""
        return reply(intent, warning + assistant.tailor_summary(order["data"], config, lang), order)
    if intent == "cancel":
        if order["status"] != "draft":
            return reply("none", "Only drafts can be discarded.")
        return reply(intent, say["cancel_ask"], order)
    if order["status"] == "draft":
        return reply("none", say["not_confirmed"], order)
    return reply(intent, say["complete_ask"].format(name=order["data"].get("customer_name")), order)


@app.post("/api/orders/{order_id}/complete")
def complete(order_id: int, body: Version):
    order, last = load(order_id), get_config()["statuses"][-1]
    if order["status"] in ("draft", last):
        raise HTTPException(409, "Only a confirmed, unfinished order can be completed.")
    save(order, body.version, status=last)
    return view(load(order_id))


@app.post("/api/samples", status_code=201)
def load_samples():
    """Two demo orders, only into an empty board."""
    config = get_config()
    if store.all_orders():
        raise HTTPException(409, "Sample orders load only into an empty board.")
    for text in config["sample_orders"]:
        heard, _ = parse_order(text, config, today())
        store.create(merge(empty_order(), heard, config))
    return {"ok": True}


@app.get("/api/orders")
def list_orders():
    return [view(o) for o in store.all_orders()]


@app.post("/api/orders", status_code=201)
def new_order(speech: Speech):
    config = get_config()
    heard, warnings = parse_order(speech.text, config, today(), known(speech.lang))
    if not heard:
        raise HTTPException(422, warnings[0] if warnings else "No order details heard. Try one of the examples.")
    data = merge(empty_order(), heard, config)
    name = data.get("customer_name")
    others = assistant.same_first_name(name, store.all_orders(), config) if name else []
    order = store.create(data)
    if others:
        numbers = ", ".join(f"#{o['id']}" for o in others)
        warnings = [*warnings, f"{name.split()[0]} also has order {numbers}. This is a new order, #{order['id']}. "
                               "Add a phone number or second name to tell them apart."]
    return view(order, warnings)


@app.post("/api/orders/{order_id}/speech")
def add_speech(order_id: int, speech: Speech):
    """More details or a correction. Any change cancels an earlier confirmation."""
    config, order = get_config(), load(order_id)
    if order["status"] not in ("draft", "confirmed"):
        raise HTTPException(409, "Cutting has started, so this order can no longer be changed.")
    lang, text = known(speech.lang), speech.text
    # A bare number answers the question that was just asked ("What is the shoulder measurement?")
    number = normalise(text).replace("|", "").strip()
    field = assistant.missing_measurement(order["data"], config)
    if field and re.fullmatch(r"\d+(\.\d+)?", number):
        text, lang = f"{config['measurements'][field]['words'][0]} {number}", "en"
    heard, warnings = parse_order(text, config, today(), lang, order["data"].get("garment"))
    data = merge(order["data"], heard, config)
    if data == order["data"]:
        return view(order, warnings or ["Nothing changed. Try 'change waist to 32'."])
    changed, announcement = assistant.changes(order["data"], data, config, speech.lang)
    data["corrections"] = order["data"].get("corrections", 0) + len(changed)
    save(order, order["version"], data=data, status="draft", confirmed_at=None, customer_reply=None)
    result = view(load(order_id), warnings)
    return {**result, "changed": changed, "announcement": announcement,
            "announcement_audio": remember(announcement, speech.lang) if announcement else None}


@app.post("/api/orders/{order_id}/confirm")
def confirm(order_id: int, body: Confirmation):
    config, order = get_config(), load(order_id)
    if order["status"] != "draft":
        raise HTTPException(409, "This order is already confirmed.")
    if blocking := problems(order["data"], config, today()):
        raise HTTPException(422, " ".join(blocking))
    if not is_yes(body.reply, config, known(body.lang)):
        raise HTTPException(422, "That wasn't a clear yes. Fix the order or ask the customer again.")
    save(order, body.version, customer_reply=body.reply)  # still a draft until the tailor agrees
    return view(load(order_id))


@app.post("/api/orders/{order_id}/tailor-confirm")
def tailor_confirm(order_id: int, body: Version):
    """The second yes. Only after both does the order become Confirmed."""
    config, order = get_config(), load(order_id)
    if order["status"] != "draft" or not order["customer_reply"]:
        raise HTTPException(409, "The customer has to say yes first.")
    if blocking := problems(order["data"], config, today()):
        raise HTTPException(422, " ".join(blocking))
    save(order, body.version, status="confirmed", confirmed_at=store.now())
    return view(load(order_id))


@app.post("/api/orders/{order_id}/advance")
def advance(order_id: int, body: Version):
    order = load(order_id)
    target = next_status(order["status"], get_config())
    if not target:
        raise HTTPException(409, "The customer must confirm before work can start."
                            if order["status"] == "draft" else "This order is finished.")
    save(order, body.version, status=target)
    return view(load(order_id))


@app.delete("/api/orders/{order_id}", status_code=204)
def discard(order_id: int):
    if load(order_id)["status"] != "draft":
        raise HTTPException(409, "Only drafts can be discarded.")
    store.delete(order_id)


@app.get("/api/orders/{order_id}")
def one_order(order_id: int):
    return view(load(order_id))


@app.post("/api/orders/{order_id}/review", status_code=201)
def review(order_id: int, body: Review):
    """Reviews are only accepted for finished orders, so each one traces to real work."""
    order = load(order_id)
    if order["status"] != get_config()["statuses"][-1]:
        raise HTTPException(409, "A review can be added after the order is delivered.")
    words = (order["data"].get("customer_name") or "Customer").split()
    if not store.add_review(order_id, words[0], body.rating, body.comment.strip()):
        raise HTTPException(409, "This order already has a review.")
    return {"ok": True}


@app.get("/api/reviews")
def list_reviews():
    return [{k: r[k] for k in ("name", "rating", "comment", "created_at")} for r in store.reviews()]


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def page(name: str):
    def serve():
        return FileResponse(ROOT / "static" / f"{name}.html")
    return serve


for route, name in {"/": "index", "/desk": "desk", "/slip": "slip", "/ask": "ask"}.items():
    app.get(route, include_in_schema=False)(page(name))