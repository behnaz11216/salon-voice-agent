# ElevenLabs webhook tools

Both tools are workspace webhook tools attached to the agent. URLs are placeholders here; the keys are
ElevenLabs **workspace secrets** used as secret headers, never stored in this repository.

## `check_availability`

| Setting | Value |
|---|---|
| Method / URL | `POST https://<your-vercel-app>.vercel.app/check-availability` |
| Header | `X-API-Key` → secret `vercel_api_key` |
| Description | Check which appointment times are free for one service line before taking the caller's details. Call it once you know the service area and the preferred day (and the time, if the caller gave one). Returns available (true/false), reason, free_times and up to three alternatives with weekday, date and time. |

Body parameters (all `string`, value type *LLM Prompt*):

| Name | Required | Description |
|---|---|---|
| `service_line` | yes (enum: `makeup`, `hair`, `nails`, `colour`, `face_body`) | One of: makeup, hair, nails, colour, face_body. |
| `preferred_date` | yes | Date as YYYY-MM-DD, for example 2026-12-02. Convert relative dates using today's date from the system prompt. |
| `preferred_time` | no | Time as HH:MM in 24-hour format, for example 15:00. Leave it empty if the caller only asks which times are free. |

## `submit_salon_request`

| Setting | Value |
|---|---|
| Method / URL | `POST https://hook.<zone>.make.com/<webhook-id>` |
| Header | `x-make-apikey` → secret `make_webhook_key` |
| Interruption mode | `disable_during_tool_and_turn` (the caller cannot cut the call short while the request is sent) |
| Pre-tool speech | `force` (the agent says a short line such as "Sending your request now") |
| Description | Use this tool only after the caller confirms the appointment request details. Send the caller's name, phone number, language (it or en), the requested service, the preferred date as YYYY-MM-DD, the preferred time as HH:MM (24-hour) and a short summary. Work out the real calendar date from today's date given in the system prompt; never send relative words such as 'tomorrow' or 'next Monday'. Do not use it for general questions or unconfirmed requests. A request is not a confirmed booking. Tell the caller it was sent only if this tool succeeds. |

Body parameters (all `string`, required, value type *LLM Prompt*):

| Name | Description |
|---|---|
| `name` | Caller's full name. |
| `phone` | Caller's phone number, including country code. |
| `language` | Use exactly it for Italian or en for English. |
| `service` | The service the caller wants, in a few words (for example: haircut, colour, beard trim). |
| `service_line` | One of: makeup, hair, nails, colour, face_body (enum). The same value used with check_availability. |
| `preferred_date` | Requested date in YYYY-MM-DD format. Convert relative dates using today's date from the system prompt. |
| `preferred_time` | Requested time in 24-hour HH:MM format, for example 15:00 for 3 PM. |
| `message` | One-line summary for the salon owner with the full date written out. Never use relative words. |

Responses from Make:

```json
{"status": "received", "request_id": "REQ-12"}
{"status": "conflict", "reason": "taken"}
```
