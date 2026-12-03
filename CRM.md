# BMT CRM

This extends the existing BMT Receipt Tool service. Keep its service ID, compute plan, disk, booking API, provider credentials and existing CSV contacts.

- Main view: manually entered warm leads. Company, contact, phone/email, conversation, status, follow-up, booked-call details and closer note history.
- New means an active lead not yet marked as seen by the closer. Select Working as Closer to mark it seen. The role selector is a workflow label, not a separate user account.
- Follow-ups use a simple pending/completed action without a date picker, scheduled-date badges or due/upcoming filters. Legacy stored dates remain as historical data and count only as pending intent. Closed Won/Lost records remain available in their own view.
- Follow-ups sits beside Active prospects in the main navigation. Follow-ups includes callbacks such as permission to call the owner on Monday; recording Follow-up does not promote a cold lead. Once interested or deliberately promoted with a saved manual reason, a company appears only in Active prospects, when it needs further follow-up. Its Needs follow-up filter and next steps stay on that page.
- Active prospects are companies that explicitly expressed interest, or strong fits Michael deliberately promotes with a reason saved in their profile notes. The bottom of Follow-ups offers Move to Active Prospects with a required reason and tier choice (default Tier 2), retaining notes and history without logging a call. They use Tier 1 for leads close to booking and Tier 2 for ongoing nurturing. Existing prospects default to Tier 2; lowering a tier keeps their details and history. Sending an outreach contact to a calling list or importing a past conversation does not by itself make them an active prospect; explicit Interested / Booking requested replies still do.
- Outreach contains Conversations and Outreach System as smaller subtabs. The main Outreach tab stays selected in both. Existing `#system` bookmarks and connection-return links still open Outreach System; its controls and refresh behaviour are unchanged.
- Active prospect cards show a short preview of the latest update in the same small text as their meeting status, within the compact card. Click the card for the complete note and history. Successful saves update the preview immediately. Followed up clears the pending follow-up and Follow-up status, records completion time, and retains the actual latest note, tier and meeting history. It does not record a call.
- Use Needs reschedule or No-show on a booked meeting to return it to Active prospects. Keep the old appointment and Zoom link as history, stop its meeting reminders, then book a new time when agreed.
- After a manual DM reply is visibly accepted in the native thread, record it with POST /api/outreach-inbox/<id>/manual-reply using reply_to, exact text, actual sent_at, source_url, proof and a stable external_key. This logs the reply and resolves only the answered inbound messages; it never sends or resumes automation.
- Use Refresh list to load changes from another session. Conflicting saves are rejected rather than overwriting newer lead details or notes.
- Tools retains the existing company profiles, legacy sent-profile contacts, receipts and meeting reminders. No cold list or legacy CSV is automatically imported as warm leads.
- Michael explicitly approved password-free access on November 6, 2026 after being informed that anyone with the URL can read/change leads and use the email tools. Leave BMT_CRM_PASSWORD unset for public access. Setting it later enables shared login. Never commit passwords or put them in the vault.
- Database: BMT_DATA_DIR/bmt_crm.sqlite3 (production /var/data/bmt_crm.sqlite3). Production requires the existing mounted disk. Lead timestamps are stored in UTC and displayed in Vancouver time.
- Existing /consultation/* public booking API and health check are unchanged.
- No paid resources are added or resized.

Verification: python3 -m unittest discover -s tests -p test_crm.py -v

The CRM was developed in an isolated worktree so pre-existing edits to profile PDFs and construction_snapshot.py were not included.
