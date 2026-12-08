"""Resolve North American contractor time zones from their company location."""
import gzip
import json
from functools import lru_cache
from pathlib import Path
import re
import unicodedata


# Canonical representatives for the current booking clocks. Keep existing appointment
# labels readable, and group regional identifiers only when their clock rules agree.
LEGACY_LABELS = {
    'Eastern': 'America/New_York', 'Central': 'America/Chicago', 'Mountain': 'America/Denver',
    'Pacific (US)': 'America/Los_Angeles', 'Arizona': 'America/Phoenix', 'Vancouver': 'Etc/GMT+7',
    'Alaska': 'America/Anchorage', 'Aleutian': 'America/Adak', 'Hawaii': 'Pacific/Honolulu',
    'Atlantic': 'America/Halifax', 'Newfoundland': 'America/St_Johns', 'Saskatchewan': 'America/Regina',
    'Yukon': 'America/Whitehorse', 'Eastern Standard': 'America/Atikokan', 'Atlantic Standard': 'America/Blanc-Sablon',
}
_ZONE_LABELS = {zone: label for label, zone in LEGACY_LABELS.items()}
_ALIASES = dict(LEGACY_LABELS)
for _label, _zones in {
    'Eastern': 'Detroit Toronto Nipigon Thunder_Bay Iqaluit Pangnirtung Montreal Indianapolis '
               'Fort_Wayne Louisville Indiana/Indianapolis Indiana/Marengo Indiana/Petersburg '
               'Indiana/Vevay Indiana/Vincennes Indiana/Winamac Kentucky/Louisville Kentucky/Monticello',
    'Central': 'Winnipeg Rainy_River Menominee Indiana/Knox Indiana/Tell_City Knox_IN Rankin_Inlet '
               'Resolute North_Dakota/Center North_Dakota/Beulah North_Dakota/New_Salem',
    'Mountain': 'Boise Edmonton Cambridge_Bay Inuvik Yellowknife Shiprock',
    'Vancouver': 'Vancouver Dawson_Creek Fort_Nelson Creston',
    'Alaska': 'Juneau Nome Sitka Yakutat Metlakatla',
    'Atlantic': 'Moncton Glace_Bay Goose_Bay Halifax',
    'Saskatchewan': 'Swift_Current', 'Yukon': 'Dawson',
    'Eastern Standard': 'Coral_Harbour',
}.items():
    for _name in _zones.split():
        _ALIASES['America/' + _name] = LEGACY_LABELS[_label]
_ALIASES.update({zone: zone for zone in _ZONE_LABELS})


def canonical_zone(value):
    return _ALIASES.get(value, '')


def label_for(zone):
    return _ZONE_LABELS.get(canonical_zone(zone), '')


def normalized(value):
    value = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().casefold()
    value = re.sub(r'\bst\.?\b', 'saint', value)
    value = re.sub(r'\bmt\.?\b', 'mount', value)
    value = re.sub(r'\bft\.?\b', 'fort', value)
    return ' '.join(re.sub(r'[^a-z0-9 ]', '', value.replace('-', ' ')).split())


_REGION_NAMES = {
    'AL':'Alabama','AK':'Alaska','AZ':'Arizona','AR':'Arkansas','CA':'California','CO':'Colorado',
    'CT':'Connecticut','DE':'Delaware','DC':'District of Columbia','FL':'Florida','GA':'Georgia',
    'HI':'Hawaii','ID':'Idaho','IL':'Illinois','IN':'Indiana','IA':'Iowa','KS':'Kansas',
    'KY':'Kentucky','LA':'Louisiana','ME':'Maine','MD':'Maryland','MA':'Massachusetts',
    'MI':'Michigan','MN':'Minnesota','MS':'Mississippi','MO':'Missouri','MT':'Montana',
    'NE':'Nebraska','NV':'Nevada','NH':'New Hampshire','NJ':'New Jersey','NM':'New Mexico',
    'NY':'New York','NC':'North Carolina','ND':'North Dakota','OH':'Ohio','OK':'Oklahoma',
    'OR':'Oregon','PA':'Pennsylvania','RI':'Rhode Island','SC':'South Carolina','SD':'South Dakota',
    'TN':'Tennessee','TX':'Texas','UT':'Utah','VT':'Vermont','VA':'Virginia','WA':'Washington',
    'WV':'West Virginia','WI':'Wisconsin','WY':'Wyoming','AB':'Alberta','BC':'British Columbia',
    'MB':'Manitoba','NB':'New Brunswick','NL':'Newfoundland and Labrador','NS':'Nova Scotia',
    'NT':'Northwest Territories','NU':'Nunavut','ON':'Ontario','PE':'Prince Edward Island',
    'QC':'Quebec','SK':'Saskatchewan','YT':'Yukon',
}
_REGION_CODES = {name.casefold(): code for code, name in _REGION_NAMES.items()}
_REGION_CODES.update({code.casefold(): code for code in _REGION_NAMES})
_REGION_RE = re.compile(r'(?:^|[\s,])(' + '|'.join(map(re.escape, sorted(_REGION_CODES, key=len, reverse=True))) + r')$', re.I)
_COUNTRY = re.compile(r'(?:,\s*|\s+|^)(?:U\.S\.A?\.?|USA|US|United States(?: of America)?|Canada)$', re.I)
_POSTAL = re.compile(r'(?:\d{5}(?:-\d{4})?|\b[A-Z]\d[A-Z]\s?\d[A-Z]\d)$', re.I)
_UNIFORM = {}
for _label, _regions in {
    'Eastern':'CT DC DE GA MA MD ME NC NH NJ NY OH PA RI SC VA VT WV',
    'Central':'AR IA IL LA MN MO MS OK WI MB',
    'Mountain':'CO MT NM UT WY AB', 'Pacific (US)':'CA WA',
    'Hawaii':'HI', 'Atlantic':'NB NS PE', 'Yukon':'YT',
}.items():
    _UNIFORM.update(dict.fromkeys(_regions.split(), LEGACY_LABELS[_label]))


@lru_cache(maxsize=1)
def _city_zones():
    # Offline lookup derived from GeoNames populated places in split-zone regions.
    with gzip.open(Path(__file__).with_name('geo') / 'company-city-zones.json.gz', 'rt', encoding='utf-8') as source:
        return json.load(source)['regions']


@lru_cache(maxsize=8192)
def _location_zone(location):
    """Return zone and precision, allowing street addresses and older imported locations."""
    if not location:
        return '', 0
    # Each explicit city/state pair contributes evidence. In "Austin / Round Rock,
    # TX" both place names share a state. Never pick a side between conflicting zones.
    location = unicodedata.normalize('NFKD', location).encode('ascii', 'ignore').decode()
    zones = set()
    precision = 0
    pending = []
    for part in re.split(r'[/;]', location):
        part = _COUNTRY.sub('', part.strip()).rstrip(' ,')
        part = _POSTAL.sub('', part).rstrip(' ,')
        match = _REGION_RE.search(part)
        if not match:
            pending.append(part.split(',')[-1].strip())
            continue
        region = _REGION_CODES[match[1].casefold()]
        city = part[:match.start(1)].rstrip(' ,').split(',')[-1].strip()
        places = [*pending, city]
        pending.clear()
        if region in _UNIFORM:
            zones.add(_UNIFORM[region])
            precision = max(precision, 1)
            continue
        cities = _city_zones().get(region, {})
        candidates = [set(cities[name].split('|')) for name in map(normalized, places) if name in cities]
        if candidates:
            # Two towns can disambiguate a repeated name (Georgetown / Chattanooga,
            # TN), but a pair spanning two time zones cannot identify one clock.
            possible = set.intersection(*candidates)
            if len(possible) != 1:
                return '', 0
            zones.update(possible)
            precision = 2
    return (zones.pop(), precision) if len(zones) == 1 else ('', 0)


def resolve(lead):
    """Use location first, then existing company evidence; never default to the caller."""
    lead = dict(lead) if not hasattr(lead, 'get') else lead
    zone, precision = _location_zone(lead.get('location') or '')
    researched, research_precision = _location_zone(lead.get('timezone_research_location') or '')
    if research_precision > precision:
        return researched
    if zone:
        return zone
    saved = canonical_zone(lead.get('lead_timezone'))
    if saved:
        return saved
    # Old calling imports put their company time-zone evidence in call_zone. Once a
    # meeting exists, that field describes its appointment and is kept separate.
    if not any(lead.get(k) for k in ('call_start_utc', 'booked_at', 'booking_version', 'call_date')):
        return canonical_zone(lead.get('call_zone'))
    return ''
