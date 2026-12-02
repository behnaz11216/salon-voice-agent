# Salon voice agent

A voice receptionist for a (fictional) hair and beauty salon in Italy. Callers speak Italian or English; the
agent tells them which services the salon offers, checks free times for the service they want, takes their
name and phone number and sends an **appointment request** to the salon. A staff member then confirms it.
The agent never books or confirms an appointment by itself.

Built with ElevenLabs Agents (voice + tool calling), Make (automation), Google Sheets (request log),
Gemini 2.5 Flash (draft reply for the owner) and a small Python/FastAPI service on Vercel (availability).

## What a call looks like

1. The agent greets the caller in Italian (formal *Lei*) and switches to English if the caller asks.
2. It asks which service the caller wants and maps it to one of five service lines
   (make-up, hair, nails, colour, face and body).
3. It turns "next Friday at 3" into an exact date and time and calls **`check_availability`**.
   If the time is taken (or the salon is closed), it offers the nearest free times *in the same line*.
4. It asks for name and phone number (saying they are used only for this request), repeats everything,
   reads the phone number digit by digit and asks for confirmation.
5. It calls **`submit_salon_request`**. Make re-checks the time (two callers may ask for the same slot at
   once), logs the request in Google Sheets as *Pending* and answers with a request number (`REQ-12`).
6. A second Make scenario drafts a reply with Gemini and e-mails the owner.

## Architecture

```mermaid
flowchart LR
    caller((Caller)) <--> agent[ElevenLabs agent<br/>prompt + guardrails]
    agent -- check_availability --> api[Availability API<br/>FastAPI on Vercel]
    api -- read only --> sheet[(Google Sheet<br/>requests)]
    agent -- submit_salon_request --> make1[Make: Integration Webhooks]
    make1 -- re-check --> api
    make1 -- "free: add row, reply REQ-n" --> sheet
    make1 -- "taken: reply conflict" --> agent
    make1 -- Gemini draft, then notify --> make2[Make: Salon owner email]
    make2 --> gmail[Gmail to owner]
```

| Part | Role |
|---|---|
| ElevenLabs agent | Voice, language detection (IT/EN), system prompt, two webhook tools, guardrails |
| `check_availability` → this repo | Free start times per service line, clashes, alternatives ([`app/`](app/)) |
| Make "Integration Webhooks" | Webhook (API-key protected) → availability re-check → router → add row → reply → Gemini draft → update row → hand-off |
| Make "Salon owner email" | Webhook → Gmail, kept separate so an e-mail problem never blocks saving a request |
| Google Sheets | The request log (status `Pending`, `Confirmed`, `Cancelled`, `Duplicate`) |

Details: [agent prompt](docs/agent-prompt.md), [tool definitions](docs/elevenlabs-tools.md),
[Make scenarios](docs/make-scenarios.md).

## Salon rules (demo salon)

| Rule | Value |
|---|---|
| Open | Tuesday–Saturday, 9:00–18:00, lunch 13:00–13:30 (Europe/Rome) |
| Appointment | 60 minutes, can start every 30 minutes (15 start times a day) |
| Service lines | `makeup`, `hair`, `nails`, `colour`, `face_body` |
| Capacity | 1 customer at a time per line (one stylist per line); a caller may book two lines at the same time |
| Holds a time | requests with status `Pending` or `Confirmed` (not `Duplicate` or `Cancelled`) |
| Notice / window | at least 1 hour from now, at most 4 weeks ahead |

All rules are constants at the top of [`app/availability.py`](app/availability.py).

## Availability API

`POST /check-availability` (header `X-API-Key`)

```json
{"service_line": "hair", "preferred_date": "2026-12-02", "preferred_time": "15:00"}
```

Answer when the time is already held in that line:

```json
{
  "service_line": "hair",
  "date": "2026-12-02",
  "weekday": "Wednesday",
  "requested_time": "15:00",
  "available": false,
  "reason": "taken",
  "free_times": ["09:00", "09:30", "...", "14:00", "16:00", "16:30", "17:00"],
  "alternatives": [
    {"date": "2026-12-02", "weekday": "Wednesday", "time": "14:00"},
    {"date": "2026-12-02", "weekday": "Wednesday", "time": "16:00"},
    {"date": "2026-12-02", "weekday": "Wednesday", "time": "13:30"}
  ],
  "last_bookable_date": "2026-12-27"
}
```

Leave out `preferred_time` to get all free times of a day. `reason` is one of `available`, `taken`,
`date_only`, `closed_day`, `not_a_start_time`, `too_soon`, `in_the_past`, `too_far_ahead`. Wrong input
(unknown line, a date that is not `YYYY-MM-DD`) returns 422, a missing or wrong key 401.
`GET /health` returns `{"status": "ok"}`.

The weekday is part of the answer on purpose, so the language model can read it instead of working it out
(an early version of the flow once paired a date with the wrong weekday).

## Safety and privacy

- **Never a fake booking:** the prompt and the tool descriptions say a request is not a confirmed
  appointment; the agent only reads back what the tools returned.
- **Guardrails** (ElevenLabs): Focus, prompt-injection blocking and content filters (sexual, violence,
  harassment, self-harm). Medical/legal blocking is off on purpose, so "I'm allergic to hair dye" does not
  end the call.
- **Data minimisation:** the agent asks only for name and phone number, says why, never reads out other
  customers' details. Demo data only.
- **Secrets:** both webhooks need a key (`X-API-Key` for the API, `x-make-apikey` for Make), stored as
  ElevenLabs workspace secrets and Vercel environment variables, never in this repo. The Google service
  account has read-only access to the sheet.
- **Interruptions:** the submit tool cannot be interrupted mid-call, which fixed a duplicate-request bug.

## Testing

- `pytest`: 44 tests for the slot logic, the API (input checks, key check, error codes) and the sheet reader.
- End-to-end test calls (Nov–Dec 2026): relative dates, closed days, a taken slot with alternatives,
  two services in one call, language switch, Make conflict path (tested with a request for a held slot).

## Run locally (Windows)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -v
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000/docs.

### Settings (environment variables)

| Name | Meaning |
|---|---|
| `SALON_SHEET_ID` | ID of the Google Sheet with the requests |
| `SALON_WORKSHEET` | Tab name, default `Sheet1` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Full JSON key of a Google service account with **Viewer** access to the sheet |
| `API_KEY` | Shared secret the agent and Make send in `X-API-Key` |

The sheet needs these headers in row 1: `Status`, `Preferred date`, `Preferred time`, `Service line`.
Rows missing any of them are ignored. Deployed on Vercel (Hobby) with `vercel deploy --prod`;
`app/main.py` is picked up as the FastAPI entrypoint.

## Repository layout

```text
app/availability.py   slot rules, clashes, alternatives
app/main.py           FastAPI app (/check-availability, /health)
app/sheets.py         read-only Google Sheets reader
tests/                pytest suite
docs/                 agent prompt, tool definitions, Make scenarios
```

## Limitations and next steps

- It collects **requests**; staff still confirm by hand. Next step: write confirmed appointments to a
  calendar and let the agent book directly.
- Fixed 60-minute appointments and one stylist per line; service-specific durations are not modelled yet.
- Request numbers come from the sheet row. When two requests arrive in the same second, Google Sheets'
  insert mode can give both the same row number (seen once, Dec 2026, when the agent sent two requests in
  parallel). The prompt now makes the agent send requests one at a time. Make's "process data in order"
  would also prevent it, but it disables the webhook reply, so a real deployment should take request IDs
  from a database instead of row numbers.
- No phone number yet: calls run through the ElevenLabs web widget; a SIP/Twilio number is a later step.
