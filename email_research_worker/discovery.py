"""Rotate through U.S. contractor websites in public Overture Places row groups."""

import re
from datetime import date

import requests

from crm_outreach_intelligence import normalize_state
from .sites import AGENT, host, site_url

CATALOG = "https://stac.overturemaps.org"
CATEGORY = re.compile(
    r"landscap|excavat|concrete|paving|masonry|hardscap|patio|land.clear|grading|driveway|retaining.wall", re.I
)
SUPPLIER = re.compile(
    r"(?:ready.mix|equipment|supply|supplies|supplier|manufacturer|material|wholesale|garden.center|tool.rental|sculpture|nurser(y|ies)|architect|association|distributor|recycling|cemetery)",
    re.I,
)
DIRECTORY = (
    "facebook.com",
    "instagram.com",
    "nextdoor.com",
    "houzz.com",
    "yelp.com",
    "google.com",
    "business.site",
    "linkedin.com",
    "bbb.org",
    "yellowpages.com",
    "homedepot.com",
    "angi.com",
    "angieslist.com",
    "linktr.ee",
    "youtube.com",
    "thumbtack.com",
    "homeadvisor.com",
)


def trustworthy_site(url):
    clean = site_url(url)
    h = host(clean)
    return (
        clean if h and not h.endswith(".ca") and not any(h == x or h.endswith("." + x) for x in DIRECTORY) else ""
    )


def source_record(row, item_url, release):
    name = (row.get("names") or {}).get("primary") or ""
    category = (row.get("taxonomy") or {}).get("primary") or row.get("basic_category") or ""
    name = " ".join(name.split())
    if (
        not name
        or len(name) > 180
        or not CATEGORY.search(category + " " + name)
        or SUPPLIER.search(category + " " + name)
    ):
        return None
    if row.get("operating_status") not in (None, "", "open") or (row.get("confidence") or 0) < 0.70:
        return None
    addresses = row.get("addresses") or []
    address = next((a for a in addresses if a and a.get("country") == "US" and a.get("locality")), None)
    if not address:
        return None
    state = normalize_state((address.get("region") or "").removeprefix("US-"))
    website = next((v for u in row.get("websites") or [] if (v := trustworthy_site(u))), None)
    if not state or not website:
        return None
    credits = sorted(
        {
            (s.get("dataset") or s.get("provider") or "") + " (" + (s.get("license") or "see source") + ")"
            for s in row.get("sources") or []
            if s and (s.get("dataset") or s.get("provider"))
        }
    )
    return dict(
        company_name=name,
        website=website,
        city=address["locality"],
        state=state,
        discovery_source_url=item_url,
        discovery_credit="Overture Maps "
        + release
        + " · "
        + ", ".join(credits)
        + " · GERS "
        + str(row.get("id") or ""),
        priority=8 if CATEGORY.search(category) else 4,
    )


def get_json(url):
    if not url.startswith(CATALOG + "/"):
        raise ValueError("Unrecognized Overture catalog link.")
    response = requests.get(url, headers={"User-Agent": AGENT}, timeout=(5, 20), allow_redirects=False)
    response.raise_for_status()
    return response.json()


def intersects(box):
    return any(
        box[0] <= east and box[2] >= west and box[1] <= north and box[3] >= south
        for west, south, east, north in ((-125, 24, -66, 50), (-170, 51, -130, 72), (-162, 18, -154, 23))
    )


def catalog(cached):
    if cached.get("checked") == date.today().isoformat():
        return cached
    release = get_json(CATALOG + "/catalog.json")["latest"]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d+", release):
        raise ValueError("Unknown Overture release.")
    if cached.get("release") == release and cached.get("files"):
        return dict(cached, checked=date.today().isoformat())
    collection = get_json(f"{CATALOG}/{release}/places/place/collection.json")
    files = []
    for link in collection["links"]:
        if link["rel"] != "item":
            continue
        item = get_json(link["href"])
        if not intersects(item["bbox"]):
            continue
        path = item["assets"]["aws"]["alternate"]["s3"]["href"]
        if not path.startswith(
            f"s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/"
        ) or not path.endswith(".parquet"):
            raise ValueError("Unknown Overture storage location.")
        files.append({"path": path[5:], "item": link["href"]})
    if not files:
        raise ValueError("No U.S. source files are available.")
    return dict(release=release, checked=date.today().isoformat(), files=files)


def read_groups(index, cursor, max_groups):
    # pyarrow requests the footer and selected column ranges directly. The global
    # release is never downloaded to disk and AWS credentials are never loaded.
    import pyarrow.fs as fs
    import pyarrow.parquet as pq

    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", request_timeout=16, connect_timeout=6)
    file_num, group_num = cursor if cursor else (0, 0)
    read = 0
    seen_files = 0
    files = index["files"]
    while read < max_groups and seen_files <= len(files):
        obj = files[file_num % len(files)]
        parquet = pq.ParquetFile(obj["path"], filesystem=s3)
        slots = {
            parquet.metadata.row_group(0).column(i).path_in_schema: i for i in range(parquet.metadata.num_columns)
        }
        for n in range(group_num, parquet.num_row_groups):
            group = parquet.metadata.row_group(n)
            iso_stats = group.column(slots["addresses.list.element.country"]).statistics
            if iso_stats and iso_stats.has_min_max and not iso_stats.min <= "US" <= iso_stats.max:
                continue
            axes = [
                group.column(slots[k]).statistics for k in ("bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax")
            ]
            if all(a and a.has_min_max for a in axes) and not intersects(
                [axes[0].min, axes[1].min, axes[2].max, axes[3].max]
            ):
                continue
            columns = [
                "id",
                "names.primary",
                "taxonomy.primary",
                "basic_category",
                "confidence",
                "websites",
                "addresses",
                "sources",
                "operating_status",
            ]
            tab = parquet.read_row_group(n, columns=columns, use_threads=False)
            seeds = [s for row in tab.to_pylist() if (s := source_record(row, obj["item"], index["release"]))]
            next_cursor = (file_num, n + 1) if n + 1 < parquet.num_row_groups else ((file_num + 1) % len(files), 0)
            yield seeds, next_cursor
            read += 1
            if read >= max_groups:
                return
        file_num = (file_num + 1) % len(files)
        group_num = 0
        seen_files += 1
