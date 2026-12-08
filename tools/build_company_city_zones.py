"""Build the CRM's compact GeoNames split-region index from US.zip and CA.zip.

Usage: python tools/build_company_city_zones.py US.zip CA.zip
Source country files: https://download.geonames.org/export/dump/
"""
import gzip
import io
import json
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from crm_company_timezone import canonical_zone, normalized, _REGION_NAMES, _UNIFORM

CANADA_ADMIN = {'01':'AB','02':'BC','03':'MB','04':'NB','05':'NL','07':'NS','08':'ON',
                '09':'PE','10':'QC','11':'SK','12':'YT','13':'NT','14':'NU'}


def build(archives):
    places = defaultdict(dict)
    for path in archives:
        with ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n in ('US.txt', 'CA.txt'))
            with archive.open(name) as raw:
                for line in io.TextIOWrapper(raw, encoding='utf-8'):
                    record = line.rstrip('\n').split('\t')
                    if record[6] != 'P' or record[7] in ('PPLH', 'PPLQ', 'PPLW'):
                        continue
                    region = CANADA_ADMIN.get(record[10]) if name == 'CA.txt' else record[10]
                    if region not in _REGION_NAMES or region in _UNIFORM:
                        continue
                    zone = canonical_zone(record[17])
                    if not zone:
                        continue
                    for spelling in (record[1], record[2]):
                        key = normalized(spelling)
                        # A named section/neighborhood is not normally a standalone
                        # postal city. Prefer independent populated places for a city field.
                        rank = int(record[7] != 'PPLX')
                        old_rank, zones = places[region].get(key, (-1, None))
                        if rank > old_rank:
                            places[region][key] = (rank, {zone})
                        elif rank == old_rank:
                            zones.add(zone)
    result = {region: {key: '|'.join(sorted(zones)) for key, (_, zones) in rows.items()}
              for region, rows in places.items()}
    # Phenix City's own business hours use Eastern Time, across the legal zone line.
    # https://phenixcityal.us/contact-us/
    result['AL']['phenix city'] = 'America/New_York'
    # https://www.westwendovercity.com/services/general-city-services/city-hall-office-hours
    result['NV']['west wendover'] = 'America/Denver'
    # https://www.lloydminster.ca/media/gkigxwdu/welcometolloydminster_web.pdf
    result['SK']['lloydminster'] = 'America/Denver'
    payload = dict(source='GeoNames US and Canada country extracts. https://www.geonames.org/',
                   license='CC BY 4.0 https://creativecommons.org/licenses/by/4.0/',
                   regions=result)
    data = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    (ROOT/'geo'/'company-city-zones.json.gz').write_bytes(gzip.compress(data, mtime=0))


if __name__ == '__main__':
    build(sys.argv[1:])
