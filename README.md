# 🧵 StitchCue

**Hear it back before you cut it.**

A voice-first order assistant for neighbourhood tailors, in English, Tamil and Hindi,
including the way people really mix them. The tailor speaks while measuring, StitchCue reads
the order back to the customer, and the order is confirmed only after **both** say yes.

Built by Team Star.dev for the Scaler x Wispr Flow competition.

```bash
docker compose up --build      # then open http://localhost:8000
```

No API key, no `.env`, no sign-up.

---

## The problem

A wedding blouse comes back with the wrong neckline. The tailor remembers one thing, the
customer remembers another, and the cloth is already cut.

India had nearly **11 million custom tailors** in 2025
([Data For India, using PLFS](https://www.dataforindia.com/custom-tailoring/)). StitchCue is
for the shop where an order lives in a notebook or in someone's head.

The idea is not "type less". It is **catch the mistake while the customer is still standing there.**

## How it works

```mermaid
flowchart LR
    A([Tailor speaks]) --> B{Anything missing<br/>or doubtful?}
    B -- yes --> C[Ask one question]
    C --> B
    B -- no --> D[Read back in the<br/>customer's language]
    D --> E{Customer says<br/>a clear yes?}
    E -- "no, or 'yes, but...'" --> F[Correct by voice]
    F --> B
    E -- yes --> G{Tailor confirms?}
    G -- yes --> H([Confirmed: safe to cut])
```

## Two-minute tour

1. Open **Order desk**. Tap the mic, or type:
   `Customer Priya, blouse, chest 36, waist 30, shoulder 14, length 15, sleeve 6, due Friday`
2. The job slip asks for what is missing. Answer `front neck 7`, then `back neck 8`.
3. Say `change waist to 32`. The changed value is highlighted.
4. Play the read-back. Type `yes but` and watch it get refused. Then `yes, correct`.
5. Press **Tailor confirms**. Only now is the order ready to cut.
6. Open **Ask** and say `what is due this week?`
7. Take a second order for `Priya Kumar`, then ask `read Priya's order`.

| Page | Purpose |
|---|---|
| `/` | Home and customer reviews |
| `/desk` | Take a new order; order board sorted by due date |
| `/slip` | One order: gaps, read-back, confirmation, progress |
| `/ask` | A separate mic that answers questions and never creates an order |

## Design decisions

A wrong number costs real cloth, so every choice leans towards asking over guessing.

| Decision | Why |
|---|---|
| **Rules, not an LLM, read the order** | The same words always give the same numbers. It runs with no AI key and can be tested line by line. The cost: unfamiliar phrasing can be missed, so the app asks again. |
| **Never guess a number** | Out-of-range values are rejected. "15 or 50?" is asked, not assumed. "Deep back neck" gets "how many inches?" |
| **Two separate yeses** | Silence and "yes, but..." do not count. The customer checks what they want; the tailor checks the tape. |
| **Any change reopens the order** | A correction after confirmation puts it back to Draft, so nobody cuts from an old yes. |
| **Versioned writes** | If the order changed on another screen, a confirmation of the old version is refused. |
| **The order number is the identity** | Names repeat. Measurements are stored against a unique number, and same-name orders are flagged. |
| **Names match across scripts** | An order saved as "Priya" can be found by asking in Tamil or Hindi. Matching is loose, so changing anything still needs a yes. |
| **Voice has a way out** | Repeat the question, then "only the number", then a number pad. Typing always works. |
| **Languages and shop rules are data** | Words, sentences, garments and limits live in JSON files, not in the code. |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI["HTML, CSS, JavaScript"]
    end
    subgraph Server["FastAPI"]
        T["Translate Tamil and Hindi<br/>words to common tokens"] --> P["Rule-based parser"]
        P --> R["Order rules<br/>and read-back"]
    end
    DB[(SQLite)]
    S["Sarvam speech<br/>(optional)"]
    UI <--> Server
    R <--> DB
    Server <-.-> S
```

```
app/                 parser, order rules, voice commands, storage, API
config/shop.json     garments, measurements, limits, statuses, keywords
config/languages/    one file each for English, Tamil, Hindi
static/              the four pages
tests/               automated tests
```

## Voice services, and what happens without them

| Service | Used for | If missing or failing |
|---|---|---|
| Sarvam speech to text (optional, paid) | Better mixed-language recognition | Browser speech recognition |
| Sarvam text to speech (optional, paid) | Spoken questions and read-back | The device's own voices, if it has one for the language |
| Browser speech recognition | Default voice input | Type the order |

To turn Sarvam on, copy `.env.example` to `.env`, set `SARVAM_API_KEY`, and run
`docker compose up --build` again.

A daily cap (`cloud_daily_limit` in `config/shop.json`) limits paid calls. It resets if the server restarts.

**Privacy:** StitchCue does not save audio. With Sarvam on, recordings (up to 30 seconds each)
and the sentences to be spoken, which can include a name and measurements, are sent to Sarvam.
Chrome's speech recognition sends audio to Google. Never commit your `.env`.

## Make it your shop

- **Prices, garments, limits, shop name:** edit `config/shop.json`.
- **New garment:** add it there, and its spoken names in the language files.
- **New language:** add one file in `config/languages/`.

Restart with `docker compose up --build`.

## Run the tests

    pip install -r requirements-dev.txt
    pytest

They cover parsing, confirmation rules, stale writes, voice commands, same-name customers
and phone installation.

## Install on a phone

When served over HTTPS, StitchCue can be added to the home screen: **Install app** in Chrome,
or **Share → Add to Home Screen** in Safari. It still needs a connection to the server.

## Honest limits

- A single-shop prototype with no login. Do not put real customer data on a public demo.
- Orders live on the server, not the phone. Unsent text survives a dropped connection,
  but the app does not work fully offline.
- It does not separate two people speaking at once.
- Screen labels are in English; speech and read-back cover all three languages.
- Recognition accuracy has not yet been measured.

## Next

1. Pilot with real tailors and measure wrong numbers, time to confirm, and return use.
2. Hands-free measuring that repeats each number as it is heard.
3. Send the order to the customer's phone so they can confirm it there.
4. An LLM for unusual phrasing, with the same code checking every number.
5. Offline-first storage.

## Stack

Python, FastAPI, SQLite, plain HTML, CSS and JavaScript, Docker.