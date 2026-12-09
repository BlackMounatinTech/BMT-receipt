"""Poll the Instantly inbox and process explicitly enabled outreach work on Render."""
import logging
import time

import crm_email_dispatch
import crm_email_outreach


def tick():
    # One failing provider operation must not prevent incoming replies being read.
    for operation in (crm_email_outreach.sync, crm_email_dispatch.run_once):
        try:
            operation()
        except Exception:
            logging.exception('Email outreach %s failed', operation.__name__)
    try:
        # Independent staging keys make crash recovery safe per recipient.
        for _ in range(12):
            if not crm_email_outreach.process_staged():
                break
    except Exception:
        logging.exception('Email staging failed')


def main():
    while True:
        tick()
        time.sleep(60)


if __name__ == '__main__':
    main()
