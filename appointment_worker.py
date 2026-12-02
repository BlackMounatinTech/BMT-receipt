"""Check once a minute for tomorrow's call reminders on the existing instance."""
import logging
import time
from crm_appointments import run_reminders
from crm_priorities_sync import run_due

while True:
    try:
        run_reminders()
    except Exception:
        logging.exception('Appointment reminder check failed')
    try:
        run_due()
    except Exception:
        logging.exception('Daily BMT priority check failed')
    time.sleep(60)
