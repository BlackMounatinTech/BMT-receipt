"""Canonical front-loaded BMT operating roadmap.

This is a planning scenario, not CRM actuals. The dated monthly client floors
are chosen operating milestones. Gross sales and activity are then calculated
backwards from those floors. Daily execution can exceed the monthly minimum
activity while delivery capacity and cash permit.
"""
from __future__ import annotations

import argparse
import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path


RATES = {"booking_rate": 0.05, "show_rate": 0.75,
         "close_rate": 0.30, "churn": 0.02}
PLAN_START = date(2026, 12, 2)
READINESS_DATE = date(2027, 12, 31)
CLOSE_DATE = date(2028, 1, 31)
ACTIVE_FLOORS = (5, 25, 75, 175, 325, 500, 650, 800, 900, 975,
                 1000, 1000, 1000, 1000)

STAFFING_ASSUMPTIONS = {
    "caller_dials_per_day": 200,
    "closer_held_calls_per_day": 5,
    "founder_meeting_hours_per_day": 2,
    "founder_booked_slot_minutes": 40,
    "productive_utilization": 0.85,
    "media_buyer_clients_per_fte": 35,
    "client_success_clients_per_fte": 40,
    "creative_clients_per_fte": 80,
    "onboarding_hours_per_new_client": 6,
    "onboarding_productive_hours_per_day": 6,
    "qa_clients_per_fte": 200,
    "delivery_team_lead_clients_per_fte": 175,
    "staff_training_weeks": 2,
    "management_training_weeks": 4,
    "staff_recruiting_weeks": 3,
    "management_recruiting_weeks": 6,
}

_ROLE_NAMES = {
    "founder": "Founder", "media_buyers": "Media buyer",
    "client_success": "Client success", "creative": "Creative producer",
    "onboarding": "Onboarding specialist", "qa": "Quality assurance",
    "delivery_team_leads": "Delivery team lead",
    "head_of_delivery": "Head of delivery",
    "head_of_client_success": "Head of client success",
    "sales_lead": "Sales lead", "sales_callers": "Caller",
    "sales_closers": "Closer", "controller": "Controller",
    "recruiter": "Recruiter", "systems_engineers": "Systems engineer",
    "general_manager": "General manager", "growth_marketer": "Growth marketer",
    "email_specialist": "Email specialist", "researchers": "Prospect researcher",
    "operations_coordinator": "Operations coordinator",
}
_MANAGEMENT = {"delivery_team_leads", "head_of_delivery", "head_of_client_success",
               "sales_lead", "controller", "general_manager"}
_MILESTONES = (
    "Close the first paid accounts; collect deposits; prove launch and reporting; protect cash.",
    "Reach at least 25 active clients by January 31; train February's sales and delivery capacity.",
    "Reach 75 active clients; other people reproduce sales and delivery; verify renewals.",
    "Reach 175 active clients; team leads own quality, workload and client communication.",
    "Reach 325 active clients; management owns daily handoffs; finance reconciles cash and cohorts.",
    "Reach 500 active clients; validate peak acquisition capacity and retained-client economics.",
    "Reach 650 active clients; keep delivery ahead of demand; begin adviser and data-room work.",
    "Reach 800 active clients; finish core leadership; document company-owned systems and access.",
    "Reach 900 active clients; test 30 days of operating independence and prepare buyer materials.",
    "Reach 975 active clients; buyer outreach, retention review and quality-of-earnings preparation.",
    "Reach 1,000 active clients; review buyer indications and negotiate terms; retain the proven team.",
    "Maintain at least 1,000 active clients; renewals, diligence and closing conditions take priority.",
    "December operating readiness; demonstrate retained earnings and management independence.",
    "January close target; complete legal, working-capital and bank checks and the transition.",
)


def _ceil(value: Decimal | float | int) -> int:
    return int(Decimal(str(value)).to_integral_value(rounding=ROUND_CEILING))


def funnel(deals: int) -> dict:
    """Round each reverse funnel stage before calculating the prior stage."""
    if not isinstance(deals, int) or deals < 0:
        raise ValueError("deals must be a nonnegative whole number")
    held = _ceil(Decimal(deals) / Decimal(str(RATES["close_rate"])))
    booked = _ceil(Decimal(held) / Decimal(str(RATES["show_rate"])))
    dials = _ceil(Decimal(booked) / Decimal(str(RATES["booking_rate"])))
    return {"held_meetings": held, "held": held, "bookings": booked, "dials": dials,
            "minimum_held_meetings": held, "minimum_bookings": booked, "minimum_dials": dials}


def _quarter(value: float) -> float:
    return _ceil(Decimal(str(value)) * 4) / 4


def _workdays(first: date, last: date) -> int:
    return sum((first + timedelta(days=i)).weekday() < 5
               for i in range((last - first).days + 1))


def _required_staff(row: dict) -> tuple[dict, dict]:
    a = row["ending_clients"]
    d = row["workdays"]
    util = STAFFING_ASSUMPTIONS["productive_utilization"]
    callers = _ceil(row["dials"] / (d * 200 * util))
    closers = _ceil(row["held_meetings"] / (d * 5 * util))
    # The founder covers early sales. Total capacity demand is reported separately.
    founder_covers_sales = row["month_start"] < "2027-02-01"
    # A founder calendar slot is a booked appointment, not a held call. Allow
    # explicitly for no-shows and keep the remaining workday for prospecting,
    # follow-up, delivery and hiring instead of double-booking founder hours.
    founder_booked_slots = (d * STAFFING_ASSUMPTIONS["founder_meeting_hours_per_day"] * 60
                            / STAFFING_ASSUMPTIONS["founder_booked_slot_minutes"] * util
                            if founder_covers_sales else 0)
    founder_held_capacity = founder_booked_slots * RATES["show_rate"]
    early_closer_cover = _quarter(max(0, row["held_meetings"] - founder_held_capacity)
                                  / (d * 5 * util))
    onboarding = _quarter(row["new_clients"] * 6 / (d * 6 * util))
    # Founder covers startup launch hours while the first specialists are trained.
    if row["month_start"] == "2026-12-01":
        onboarding = 0
    result = {
        "founder": 1,
        "media_buyers": _quarter(a / 35),
        "client_success": _quarter(a / 40) if a >= 20 else 0,
        "creative": _quarter(a / 80),
        "onboarding": onboarding,
        "qa": _ceil(a / 200) if a >= 75 else 0,
        "delivery_team_leads": _ceil(a / 175) if a >= 100 else 0,
        "head_of_delivery": int(a >= 40),
        "head_of_client_success": int(a >= 150),
        "sales_lead": int(a >= 50),
        "sales_callers": 0 if founder_covers_sales else callers,
        "sales_closers": early_closer_cover if founder_covers_sales else closers,
        "controller": 0 if a < 25 else 0.25 if a < 200 else 0.5 if a < 400 else 1,
        "recruiter": 0 if a < 100 else 0.5 if a < 300 else 1,
        "systems_engineers": 0 if a < 50 else 0.5 if a < 250 else 1 if a < 700 else 2,
        "general_manager": int(a >= 250),
        "growth_marketer": int(a >= 100),
        "email_specialist": 0 if a < 100 else 0.5 if a < 300 else 1,
        "researchers": 0 if a < 50 else 0.5 if a < 250 else 1 if a < 750 else 2,
        "operations_coordinator": 0.5 if a < 25 else 1,
    }
    return result, {"sales_callers": callers, "sales_closers": closers,
                    "includes_founder_coverage": founder_covers_sales,
                    "founder_booked_slot_capacity": founder_booked_slots,
                    "founder_held_meeting_capacity": founder_held_capacity,
                    "dedicated_closer_fte_required": result["sales_closers"]}


def monthly_plan() -> list[dict]:
    rows = []
    active = Decimal(0)
    keep = Decimal(1) - Decimal(str(RATES["churn"]))
    staffing = {key: 0 for key in _ROLE_NAMES}
    all_events = []
    for i, floor in enumerate(ACTIVE_FLOORS):
        ordinal = 2026 * 12 + 11 + i
        year, zero_month = divmod(ordinal, 12)
        month = zero_month + 1
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        opening = active
        gross = _ceil(max(Decimal(0), Decimal(floor) - opening * keep))
        active = opening * keep + Decimal(gross)
        row = {
            "month_start": first.isoformat(), "month_end": last.isoformat(),
            "month_key": first.strftime("%Y-%m"), "label": first.strftime("%B %Y"),
            "active_floor": floor, "target_clients": floor, "target_date": last.isoformat(),
            "opening_clients": float(opening), "expected_churn": float(opening * (1 - keep)),
            "new_clients": gross, "gross_new_clients": gross, "ending_clients": float(active),
            "monthly_fee_revenue_run_rate": float(active * 3000),
            "workdays": _workdays(max(first, PLAN_START), last),
            "milestone": _MILESTONES[i], "hires": [], "hire_events": [], "recruiting": [],
            "funnel_basis": "Minimum funnel for this month's initial-payment cohort; outreach and bookings must precede paid deals, with a seven-day planning lag.",
            **funnel(gross),
        }
        required, capacity = _required_staff(row)
        previous = staffing.copy()
        staffing = {key: max(staffing[key], required[key]) for key in staffing}
        row["staffing_required"] = required
        row["staffing"] = staffing.copy()
        row["staffing_total_fte"] = sum(staffing.values())
        row["sales_capacity_required"] = capacity
        for key, total in staffing.items():
            delta = total - previous[key]
            if key == "founder" or delta <= 0:
                continue
            training = 4 if key in _MANAGEMENT else 2
            recruiting = 6 if key in _MANAGEMENT else 3
            needed = max(first, PLAN_START)
            paid = max(PLAN_START, needed - timedelta(weeks=training))
            recruit = max(PLAN_START, paid - timedelta(weeks=recruiting))
            productive = paid + timedelta(weeks=training)
            all_events.append({
                "role": key, "role_name": _ROLE_NAMES[key], "new_fte": delta,
                "recruit_start": recruit.isoformat(), "paid_start": paid.isoformat(),
                "productive_date": productive.isoformat(), "needed_by": needed.isoformat(),
                "capacity_month": first.isoformat(), "training_weeks": training,
                "recruiting_weeks": recruiting,
                "startup_cover_needed": productive > needed,
            })
        rows.append(row)
    # Put cash commitments in the month they start, not the later capacity month.
    for row in rows:
        for event in all_events:
            if event["paid_start"][:7] == row["month_key"]:
                row["hire_events"].append(event.copy())
                count = f'{event["new_fte"]:g}'
                row["hires"].append(
                    f'{event["role_name"]} +{count} FTE: paid start {event["paid_start"]}; '
                    f'productive {event["productive_date"]}'
                    + ("; founder covers startup training gap" if event["startup_cover_needed"] else ""))
            if event["recruit_start"][:7] == row["month_key"]:
                row["recruiting"].append(
                    f'{event["role_name"]} +{event["new_fte"]:g} FTE: recruit by '
                    f'{event["recruit_start"]} for paid start {event["paid_start"]}')
    return rows


def roadmap() -> dict:
    return {
        "metadata": {
            "version": "frontloaded-20261202", "currency": "USD",
            "plan_start": PLAN_START.isoformat(), "readiness_date": READINESS_DATE.isoformat(),
            "close_date": CLOSE_DATE.isoformat(), "enterprise_value_target": 108000000,
            "retained_clients_target": 1000, "monthly_fee": 3000,
            "monthly_revenue_run_rate_target": 3000000, "ebitda_margin_target": 0.30,
            "annual_ebitda_run_rate_target": 10800000, "target_ebitda_multiple": 10,
            "valuation_basis": "Conditional forward run-rate target; not a buyer offer, trailing earnings or personal net proceeds.",
            "method": "Chosen front-loaded active-client floors; gross deals backsolved after monthly churn; each reverse funnel stage rounded up.",
            "activity_basis": "The monthly funnel is the minimum required for that month's paid-deal cohort, not an execution calendar. Schedule upstream activity before paid deals; advance prospecting can exceed these minimums and does not create automatic wins.",
            "booking_to_paid_lead_days": 7,
            "booking_to_paid_lead_days_basis": "Editable planning assumption, not an observed sales-cycle guarantee. The financial workbook shifts required upstream weekly execution one week before paid deals.",
            "default_daily_execution_dials": 125,
            "daily_execution_basis": "Founder calling-day baseline before scheduled-meeting and delivery constraints; December 3 has a separate 250-dial, 14-hour time budget. Bookings and eventual paid deals are expectations, not same-day tasks or CRM actuals.",
            "collection_basis": "New clients mean initial payment collected; invoice balances, renewals, cash costs and owner draws are modeled in the financial workbook.",
            "staffing_basis": "Productive FTE requirements retain and redeploy the prior peak. Paid hiring starts before productive capacity; startup training gaps need founder cover. All costs remain financial-workbook assumptions.",
            "founder_sales_capacity_basis": "Before February, founder meetings have a two-hour weekday block: 40 minutes per booked appointment including notes, 85% utilization and 75% show rate. January therefore includes a 0.5-FTE closer productive January 1, paid December 18, to support 70 held meetings without double-booking founder time. Dedicated full-time closers have five held calls per weekday at 85% utilization.",
            "calendar_basis": "Weekdays only, no holiday calendar. December 2026 starts December 2. January 2028 close date is an end-month planning placeholder.",
            "annual_retention_at_selected_churn": (1 - RATES["churn"]) ** 12,
            "annual_gross_retention_goal": 0.90,
            "retention_note": "The 2% monthly churn stress case gives 78.5% annual cohort retention, below the 90% goal supporting the exit ambition.",
        },
        "rates": RATES.copy(), "staffing_assumptions": STAFFING_ASSUMPTIONS.copy(),
        "months": monthly_plan(),
        "daily_frontload": {
            "date": "2026-12-03", "available_hours": 14, "calling_hours": 8,
            "target_dials": 250, "expected_bookings": 12.5,
            "expected_eventual_held_meetings": 9.375,
            "expected_eventual_paid_deals": 2.8125,
            "dials_for_eight_expected_bookings": 160,
            "assumed_all_in_minutes_per_attempt": 1.92,
            "timing_note": "Bookings, held meetings and paid deals occur at different times. Only already scheduled sales meetings are due tomorrow; downstream expectations are not same-day promises.",
            "time_budget_minutes": {"calling": 480, "scheduled_sales_meetings_and_notes": 120,
                                    "follow_up": 45, "delivery": 60, "preparation": 30,
                                    "review_and_hiring": 30, "breaks_and_lunch": 75},
        },
    }


def export_plan(path: str | Path | None = None) -> dict:
    data = roadmap()
    target = Path(path) if path else Path(__file__).parent / "crm_static" / "roadmap-plan.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write the canonical frontend JSON export")
    parser.add_argument("--output", help="Optional JSON export path")
    args = parser.parse_args()
    if args.write or args.output:
        export_plan(args.output)
    else:
        print(json.dumps(roadmap(), indent=2, ensure_ascii=False))
