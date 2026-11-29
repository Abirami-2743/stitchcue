# StitchCue

A voice-first order assistant for neighbourhood tailors. The tailor speaks while measuring,
StitchCue reads the order back to the customer, and cutting starts only after the customer
and the tailor both say yes.

## Run

    docker compose up --build

Open http://localhost:8000. No API keys or `.env` file are needed.

Without Docker: `pip install -r requirements.txt` then `uvicorn app.main:app`

## Pages

| Address | What it is for |
|---|---|
| `/` | Home page and customer reviews |
| `/desk` | Speak a new order; board of orders by due date |
| `/slip` | One order: missing details, read-back, confirmation, status |
| `/ask` | Ask by voice, for example "what is due this week?" |

## Try it

1. On the order desk, tap the mic, or type into the box:
   "Customer Priya, blouse, chest 36, waist 30, shoulder 14, length 15, sleeve 6, due Friday"
2. The slip asks for what is missing. Answer: "front neck 7", then "back neck 8".
3. Correct something: "change waist to 32". The change is highlighted.
4. Play the read-back. Record the customer's yes, then the tailor confirms.
5. Open the Ask page and ask "what is due this week?" or "read Priya's order".

If the app does not catch an answer, it asks again, then asks for only the number,
then shows a number pad.

## Rules the app enforces

- No confirmation while required details are missing.
- Numbers are never guessed. Similar-sounding ones ("15 or 50?") are asked about.
- Two confirmations: the customer's yes and the tailor's. Silence or "yes, but..." does not count.
- Any change after confirmation puts the order back to Draft.
- A stale screen cannot confirm an order that changed.
- Once cutting starts, the order is locked.
- Every order has its own number, and measurements are saved against it. If customers share a name,
  the tailor is warned, and the list shows full name, garment, due date and phone ending.

## Languages

English, Tamil and Hindi, including speech mixed with English. Screen labels are English.
Each language is one file in `config/languages`.

## Optional: Sarvam voice

Copy `.env.example` to `.env`, set `SARVAM_API_KEY`, then run `docker compose up --build`.

- Speech to text: recordings are sent to Sarvam, with a 30-second limit each.
  StitchCue does not save the audio.
- Read-back audio: the sentence to be spoken, which can include the customer's name and
  measurements, is sent to Sarvam.
- This is a paid service. Without a key, or if it fails, the browser's own voice features
  are used. Do not put your key on a public demo that strangers can use.

## Customise

Edit `config/shop.json`: garments, measurements and limits, required fields, statuses,
currency and shop name. Restart to apply (with Docker, `docker compose up --build`).

## Built with

Python, FastAPI, SQLite, and plain HTML, CSS and JavaScript. Order understanding is
rule-based and runs on the server.

## Limits

- Without Sarvam, voice input needs a browser with speech recognition (Chrome or Edge).
  Chrome sends the audio to Google and needs internet. Typing always works.
- Without Sarvam, read-back audio needs a voice for that language on the device.
- Orders are stored on the server running the app. If the connection drops, unsent text is
  kept in the browser, but the app does not work fully offline.
- It does not tell apart two people speaking at once.
- No login or payments: this is a single-shop prototype. Do not enter real customer data
  on a public demo.

## Test

    pip install -r requirements-dev.txt
    pytest