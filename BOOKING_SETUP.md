# Calling and booking setup

Calling → Upload lead sheet accepts CSV and the first tab of XLSX. It recognizes
Company and Phone number headers within the first 20 rows, including the existing
BMT 100 Saturday Leads +2 workbook. Optional Contact, Email, Location, Notes,
Website and Time zone columns are imported. A preview shows new, reused, duplicate
and excluded rows before committing. Imports do not send messages. Existing lead
details/history are preserved. Imported cold contacts stay outside Active prospects.

The 30-minute sales booking form lets you choose Phone call or Zoom call. Confirm
the customer's preferred format, local time and email. For a phone appointment,
confirm the number to dial. The optional project and target area personalize the ad.
Booking checks availability and sends a calendar invitation and the BMT confirmation.
The prospect receives the same ad examples for either format. In Booked, use the
saved callback number or the Zoom link at the agreed time.

The top-right counter is shared across lists and users. It counts saved call
attempts, including no answer and booking attempts, rather than unique companies.
Existing Phone outcome notes are backfilled once; DMs are excluded. Booking retries
do not add another call for the same lead revision. Today follows Vancouver's
UTC−7 calendar day and rolls over at midnight. New day resets only today's count
using an event marker; the overall count and call history are retained. Each saved
outcome is counted transactionally, so rejected/stale saves cannot inflate totals.

Call notes autosave after typing pauses and before moving between leads. A Saved
indicator confirms the server write. Unsaved drafts are also kept per lead in the
browser, so a reload or failed connection does not silently discard the draft.
Notes use their own optimistic version and do not increment the cold-call counter.
Earlier notes recorded with a call outcome remain visible in Calling.

Follow up opens a date field and an explicit Save follow-up & next button. Saved
dates appear in the Follow-ups navigation tab, including future dates and cold
leads; due and overdue items are labelled. A follow-up date is a CRM reminder,
not a Zoom appointment or a Google Calendar event, and sends no email.

Production disk verified in Render November 23, 2026: 1 GB mounted at /var/data.
crm_call_notes and follow-up dates use the existing bmt_crm.sqlite3 on that disk.

## Connect the existing Render service

Keep the existing service, disk and credentials. No new paid services are needed by
this code. Existing account/provider plan restrictions still apply. Configure these
environment variables through Render; never commit real secrets:

- ZOOM_ACCOUNT_ID, ZOOM_CLIENT_ID, ZOOM_CLIENT_SECRET: for workflows that use video, an activated internal
  Server-to-Server OAuth app with permission to create meetings for configured hosts.
  Each zoom_user must belong to that authorized Zoom account.
- GOOGLE_CALENDAR_CLIENT_ID, GOOGLE_CALENDAR_CLIENT_SECRET,
  GOOGLE_CALENDAR_REFRESH_TOKEN: server-side OAuth credentials authorized by the
  business calendar owner, with offline access and Calendar event write plus free/busy
  access (for example the calendar.events and calendar.events.freebusy scopes).
  Enable the Calendar API in that Google project. The token must be authorized to
  read availability and write events for every configured calendar_id.
- SMTP_USER and SMTP_PASSWORD: the existing Google Workspace mailbox and app
  password. Restore Workspace billing before attempting real sends. A regular Google
  password cannot replace the app password. Keep sender settings on the server.
- BMT_BOOKING_HOSTS: a JSON array, initially one host; add the closer later:

```json
[{"id":"michael","name":"Michael","email":"michael@blackmountaintechnologies.ca","zoom_user":"michael@blackmountaintechnologies.ca","calendar_id":"michael@blackmountaintechnologies.ca"}]
```

Use a business-owned calendar for the organizer identity in invitations. A closer
may be the Zoom host and attendee while BMT's business calendar organizes the event;
ensure that calendar includes their availability or uses their delegated calendar.
For video appointments, the closer must be able to host the selected Zoom user without Michael joining.
Connections shows credential presence only; validate with an explicitly authorized
test booking before sending to real prospects. Google invitations and the branded
SMTP confirmation are separate emails. The existing worker targets 75 minutes before
a new sales appointment, with catch-up through 60 minutes before the call. It spaces a
short-notice confirmation and reminder by at least ten minutes. A call booked too
late for that window receives the confirmation.

## Recovery and limits

Each booking persists its successful steps. Resume retries unfinished steps and reuses
the deterministic Google event ID. For video bookings, a lost Zoom-create response or
interrupted in-flight process needs provider review, preventing accidental duplicates.
Check Zoom, Calendar and Sent mail before retrying an ambiguous send. In-flight jobs
are not automatically retried on startup. Inspect crm_booking_jobs on the persistent
disk and reconcile provider artifacts before clearing busy/review state manually.

Use the Booked editor to change a new appointment's time or a phone call's callback
number. Saving updates the existing Google event. Zoom reschedules reuse the booked
room link. Use the updated confirmation action to send the prospect
the new details. Edits made directly in Google Calendar require reconciliation. Complete
bookings reserve their CRM slot. No OAuth credentials are collected by the public UI.
The existing password-free access policy remains unchanged.

## Verify

`python -m unittest discover -s tests -p 'test_*.py' -v`

Provider calls in calling tests are mocked. No live Zoom meetings, Google invitations
or customer emails are created by tests.

## Production verification — November 23, 2026

Connected the internal Zoom app BMT CRM Booking with only
`meeting:write:meeting:admin`, and the internal Google OAuth client BMT CRM Booking
with Calendar event and free/busy access. All six provider credentials are in the
existing Render service's private environment. The sender is
michael@blackmountaintechnologies.ca. No credentials are stored in this repository.

One explicitly labelled internal test booked a 30-minute Zoom meeting, wrote its
Google Calendar invitation, and sent the BMT confirmation to Michael's own Gmail.
Both emails were observed in the recipient inbox. The test calendar event was then
canceled, the Zoom meeting deleted (recoverable for seven days), and the test CRM
record closed with a verification note. The test did not increase cold-call counts.
Live connection readiness verified true for Zoom, Google Calendar and email.

## Lead local clock

Calling cards show a live company clock and its current offset from Vancouver
(UTC-7). Company time zones persist separately from appointment time zones.
The CRM determines the company clock from its business location, using the city
in split-zone states. Saved company-zone evidence covers unresolved locations.
Gather Information can supply a verified location before a new booking.
The existing BMT 100 Saturday list uses the researched Eastern company zones.
Run `node tests/test_lead_time.cjs` for seasonal offset checks.

## Correct a booked recipient

Open a booked lead → Edit email / resend confirmation, or use Edit email / resend
on the booking result. Save email & resend booking persists a new booking message
version, replaces the customer attendee on the existing Google event, and sends
the confirmation. Time, Zoom meeting, host and unrelated guests stay intact.
Corrections preserve a durable pending state; retry the same address to finish a
failed Calendar/email step. An interrupted SMTP claim is held for Sent mail review.
Calendar attendee updates follow the provider API: https://developers.google.com/workspace/calendar/api/v3/reference/events/patch

## Optional follow-up dates

Calling follow-ups accept either a selected date or a note with no date. No date
clears any previously selected date. The Follow-ups tab includes both, sorts dated
items first, and labels undated items No date set. Undated items are not overdue.
