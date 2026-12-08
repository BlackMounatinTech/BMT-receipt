import unittest

from crm_company_timezone import label_for, resolve


class CompanyTimezoneTests(unittest.TestCase):
    def test_locality_outranks_stale_clock_and_old_meeting(self):
        self.assertEqual(resolve(dict(location='Evansville, IN', lead_timezone='America/Indiana/Indianapolis',
                                      call_zone='Eastern', booking_version=1)), 'America/Chicago')
        self.assertEqual(resolve(dict(location='Miami, FL')), 'America/New_York')
        self.assertEqual(resolve(dict(location='Pensacola, FL')), 'America/Chicago')

    def test_country_and_postcodes_from_imports(self):
        for address, expected in (
            ('2000 Campbell Rd,Houston,Texas77080,USA', 'America/Chicago'),
            ('Springfield, Tennessee37172, USA', 'America/Chicago'),
            ('West Leechburg, Pennsylvania15656 / Pittsburgh region, USA', 'America/New_York'),
            ('St. John’s, Newfoundland and Labrador, Canada', 'America/St_Johns'),
            ('Campbell River, BC V9W 2C3', 'Etc/GMT+7'),
        ):
            with self.subTest(address=address):
                self.assertEqual(resolve({'location':address}), expected)

    def test_border_cities_and_consistent_area(self):
        for place, label in (
            ('El Paso, TX', 'Mountain'), ('Boise, ID', 'Mountain'), ('Coeur d’Alene, ID','Pacific (US)'),
            ('Phenix City, AL','Eastern'), ('West Wendover, NV', 'Mountain'),
            ('Lloydminster, SK','Mountain'), ('Regina, SK','Saskatchewan'), ('Cranbrook, BC','Mountain'),
            ('Georgetown / Chattanooga, TN','Eastern'), ('Crestview, FL','Central'),
        ):
            with self.subTest(place=place):
                self.assertEqual(label_for(resolve(dict(location=place))),label)

    def test_ambiguous_locations_and_missing_location_do_not_use_caller_or_past_appointment(self):
        for place in ('', 'Florida', 'Georgetown, TN', 'Nashville, TN / Knoxville, TN'):
            with self.subTest(place=place):
                self.assertEqual(resolve(dict(location=place, call_zone='Eastern', booked_at='2026-10-10')), '')
        self.assertEqual(resolve(dict(location='Texas', timezone_research_location='El Paso, TX')), 'America/Denver')

    def test_older_imports_and_explicit_zones(self):
        self.assertEqual(resolve(dict(call_zone='Pacific (US)')), 'America/Los_Angeles')
        self.assertEqual(resolve(dict(lead_timezone='America/Detroit')), 'America/New_York')
        self.assertEqual(resolve(dict(lead_timezone='America/Indiana/Knox')), 'America/Chicago')
        self.assertEqual(resolve(dict(lead_timezone='Mars/Sol')), '')
