# StitchCue

A voice-first order assistant for neighbourhood tailors. Speak the order, hear it read
back to the customer, and cut only after they say yes.

## Run

    docker compose up --build

Open http://localhost:8000. No API keys or `.env` file are needed.

Without Docker: `pip install -r requirements.txt && uvicorn app.main:app`

## Try it

Open the order desk from the home page. Each order has its own job slip page.
After delivery, the customer's review can be saved from the slip.

1. Tap the mic (Chrome or Edge), or type / dictate into the box:
   "Customer Priya, blouse, chest thirty six, waist thirty, length fifteen, due Friday, price six hundred"
2. Play the read-back to the customer.
3. Correct anything by saying "change waist to thirty two".
4. Record the customer's "yes". Only then can the order move to cutting.

## Rules the app enforces

- No confirmation while required details are missing.
- Hesitant replies ("yes, but...") do not count.
- A change after confirmation cancels it.
- A stale screen cannot confirm an order that changed.
- Once cutting starts, the order is locked.

## Optional: Sarvam voice

Copy `.env.example` to `.env`, set `SARVAM_API_KEY`, then run `docker compose up --build`.
Recordings are sent to Sarvam for transcription and are not saved by StitchCue.
This is a paid service with a 30-second limit per recording. Without a key, or if it fails,
the browser's voice input is used. Do not put your key on a public demo that strangers can use.

## Customise

Edit `config/shop.json`: garments, measurements and limits, spoken words, required
fields, statuses, currency and shop name. Restart to apply.

## Dependencies and limits

- Python, FastAPI, SQLite. Order understanding is rule-based and runs on the server.
- Voice input uses the browser's speech recognition; Chrome sends audio to Google and
  needs internet. Typing always works.
- Speaking and read-back work in English, Tamil and Hindi. Screen labels are English.
  Each language is one file in `config/languages`.
- Read-back audio needs a voice for that language in the browser or device.
- No login: this is a single-shop prototype. Do not enter real customer data on a public demo.

## Test

    pip install -r requirements-dev.txt && pytest