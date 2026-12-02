# Make scenarios

Two scenarios, both *Active* with instant webhook triggers ("Immediately as data arrives").

## 1. Integration Webhooks (request intake)

```text
Webhook (API key: x-make-apikey)
  → HTTP: POST /check-availability (X-API-Key, JSON body, parse response)
  → Router
      1st route, filter "Time is free" (data.available = true)
          → Google Sheets: Add a Row
               A Timestamp     formatDate(now; YYYY-MM-DD HH:mm)
               B Name, C Phone, D Language, E Message, F Status = Pending
               H Service, I Preferred date, J Preferred time, K Service line
          → Webhook response 200: {"status": "received", "request_id": "REQ-<row number>"}
          → Google Gemini 2.5 Flash: Italian one-line summary + draft reply in the caller's language
               (uses the exact date and time, DD/MM/YYYY, no weekday)        [error handler: Skip]
          → Google Sheets: Update a Row (G Owner draft)                       [error handler: Skip]
          → HTTP: POST to the "Salon owner email" webhook (data structure body) [error handler: Skip]
      2nd route, filter "Time was just taken" (data.available = false)
          → Webhook response 200: {"status": "conflict", "reason": "<reason>"}
```

Why this order:

- The caller gets the answer right after the row is saved; Gemini, the row update and the e-mail run after
  the response, so they never slow the call down.
- The availability check runs again here because two callers can ask for the same slot within seconds;
  the second one gets `conflict` and the agent offers new times.
- The steps after the response have *Skip* error handlers: if one fails, the request is still saved and the
  run is not marked as failed.

## 2. Salon owner email (notification)

```text
Webhook (fields: request_id, name, phone, language, message, service, service_line,
         preferred_date, preferred_time, owner_draft)
  → Gmail: Send an email to the owner (subject with request_id, HTML table of the fields + draft)
```

Kept separate because Make verifies every connection when a scenario starts: an expired Gmail
authorisation once stopped the whole intake scenario (no row saved). Now a Gmail problem can only stop
the e-mail.

## Google Sheet

One tab (`Sheet1`) with headers `Timestamp, Name, Phone, Language, Message, Status, Owner draft, Service,
Preferred date, Preferred time, Service line`. Columns I and J are plain text so dates and times stay
exactly as sent. Statuses: `Pending` (new), `Confirmed`, `Cancelled`, `Duplicate`.
