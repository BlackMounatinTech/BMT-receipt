"""Collect a service, area, business contact and optional project photo from a firm's site."""

import hashlib
import io
import ipaddress
import re
import socket
import ssl
import subprocess
import time
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import urllib3
from lxml import html
from PIL import Image

AGENT = "BlackMountainResearch/1.0 (+https://blackmountaintech.ca)"
TLS = ssl.create_default_context()
# The first expression is the service we can actually attribute to the source.
SERVICES = (
    (
        "stamped concrete patios",
        r"stamped (?:concrete )?patios?",
        "a close-up of the finish",
        "dimensions and preferred finish",
    ),
    (
        "paver driveways",
        r"paver driveways?|interlocking (?:paver|brick|stone) driveways?",
        "a finished driveway photographed from the street",
        "driveway dimensions and a photo of the current surface",
    ),
    (
        "concrete driveways",
        r"concrete driveways?",
        "a driveway your crew has finished",
        "dimensions and whether an old slab needs to come out",
    ),
    (
        "paver patios",
        r"paver patios?|patio pavers?",
        "a finished patio with the border and pattern visible",
        "patio dimensions and a photo of the yard",
    ),
    (
        "retaining walls",
        r"retaining walls?",
        "a finished wall photographed from the low side",
        "wall length, height and a photo of the slope",
    ),
    (
        "concrete patios",
        r"concrete patios?",
        "a finished patio and its surface finish",
        "planned dimensions and whether there is an old slab",
    ),
    (
        "grading and excavation",
        r"land grading|site grading|rough grading|finish grading|grading and excavation",
        "a site before and after grading",
        "the site address, access width and approximate area",
    ),
    (
        "excavation",
        r"excavation services?|residential excavation|commercial excavation|excavation contractor",
        "a recent dig showing site access",
        "the address, access width and what needs digging",
    ),
    (
        "site preparation",
        r"site preparation|building pads?",
        "a finished building pad",
        "the footprint, address and planned start date",
    ),
    (
        "land clearing",
        r"land clearing|forestry mulching",
        "a before-and-after of a cleared lot",
        "approximate acreage and a photo of the vegetation",
    ),
    (
        "drainage installation",
        r"french drains?|drainage installation",
        "a drainage installation showing the outlet",
        "where water collects and a photo after rain",
    ),
    (
        "concrete foundations",
        r"concrete foundations?|foundation excavation",
        "a foundation at the formwork or pour stage",
        "the address, plan dimensions and target start date",
    ),
    (
        "concrete flatwork",
        r"concrete flatwork|concrete slabs?",
        "a slab showing the finish and edges",
        "the slab dimensions, intended use and access for the pour",
    ),
    (
        "outdoor kitchens",
        r"outdoor kitchens?",
        "a completed outdoor kitchen",
        "the available space and which utilities are in place",
    ),
    (
        "pool decks",
        r"pool decks?|pool decking",
        "a completed pool deck",
        "the deck area and whether the current surface needs removal",
    ),
    (
        "hardscaping",
        r"hardscaping services?|hardscape (?:installation|construction|design)",
        "a recent finished hardscape project",
        "a yard photo and the feature they want to build",
    ),
)
PATTERNS = [
    (name, re.compile(r"\b(?:" + pattern + r")\b", re.I), photo, ask) for name, pattern, photo, ask in SERVICES
]
PROJECT = re.compile(
    r"patio|paver|driveway|hardscap|excavat|retaining|boulder|deck|kitchen|stamp|walkway|site.?prep|grading|land.?clear|concrete|backyard|foundation",
    re.I,
)
NOT_PHOTO = re.compile(
    r"logo|favicon|avatar|badge|stock|unsplash|freepik|adobe|pexels|team|people|portrait|headshot|icon|placeholder|certif|award|mascot|testimonial|review|sponsor|supplier|truck|sketch|banner|illustration|brandmark|\.svg\b",
    re.I,
)
MAIL = re.compile(r"(?<![\w.+-])([a-z0-9][a-z0-9._%+'-]{0,62}@[a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.I)
FREE = {
    "gmail.com",
    "hotmail.com",
    "outlook.com",
    "yahoo.com",
    "icloud.com",
    "aol.com",
    "comcast.net",
    "att.net",
    "cox.net",
    "msn.com",
    "live.com",
    "sbcglobal.net",
    "bellsouth.net",
}
BAD_MAIL = re.compile(
    r"no.?reply|sentry|webmaster|example|abuse@|policy@|privacy@|legal@|careers?@|hiring@|recruit|billing@|payment|accounts(?:receivable|payable)@|webdesign|insurance@|wixpress|\.jpg$|\.png$|\.webp$",
    re.I,
)
OPT_OUT = re.compile(
    r"no solicitations?|no (?:sales calls|marketing emails|telemarketing)|do not (?:call|email|contact) us (?:with|for|about) (?:offers|marketing|advertising)|permanently closed|domain is for sale|buy this domain",
    re.I,
)
CDNS = (
    "squarespace-cdn.com",
    "squarespace.com",
    "wixstatic.com",
    "website-files.com",
    "wsimg.com",
    "cdn-website.com",
    "irp.cdn-website.com",
    "cloudinary.com",
    "wp.com",
    "imgix.net",
)
PHONE = re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?([2-9]\d{2})\)?[ .-]?(\d{3})[ .-](\d{4})(?!\d)")
PUBLIC_SITE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}\Z", re.I)


def host(url):
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def site_url(value):
    if not isinstance(value, str):
        return ""
    if not value.lower().startswith(("https://", "http://")):
        value = "https://" + value
    try:
        p = urlsplit(value.strip())
        h = (p.hostname or "").lower()
        if (
            not PUBLIC_SITE.fullmatch(h)
            or h.endswith((".internal", ".local", ".localhost", ".lan"))
            or p.username
            or p.password
            or p.port not in (None, 80, 443)
        ):
            return ""
        return value.strip().replace(" ", "%20")
    except ValueError:
        return ""


def clean(value, limit=320):
    return " ".join((value or "").split())[:limit]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@lru_cache(maxsize=2048)
def public_ip(hostname):
    # Pin the connection to one of the checked public addresses. Never send the
    # CRM credential, cookies or a local proxy to a contractor's website.
    addresses = [r[4][0] for r in socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)]
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ValueError("Non-public website.")
    return next((a for a in addresses if ":" not in a), addresses[0])


def fetch(url, allowed, kind="html", limit=1400000):
    for _ in range(4):
        url = site_url(url)
        if not url or not allowed(host(url)):
            return 0, "", b""
        parts = urlsplit(url)
        hostname = parts.hostname
        pool = None
        try:
            ip = public_ip(hostname)
            opts = dict(timeout=urllib3.Timeout(connect=4, read=6), retries=False)
            if parts.scheme == "https":
                pool = urllib3.HTTPSConnectionPool(
                    ip,
                    port=parts.port or 443,
                    server_hostname=hostname,
                    assert_hostname=hostname,
                    ssl_context=TLS,
                    **opts,
                )
            else:
                pool = urllib3.HTTPConnectionPool(ip, port=parts.port or 80, **opts)
            target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            with pool.urlopen(
                "GET",
                target,
                headers={"Host": hostname, "User-Agent": AGENT, "Accept-Encoding": "identity"},
                preload_content=False,
                redirect=False,
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.headers.get("Location", ""))
                    continue
                if response.status != 200:
                    return response.status, url, b""
                mime = response.headers.get("Content-Type", "").lower()
                if kind == "html" and "html" not in mime or kind == "image" and "image" not in mime:
                    return 0, url, b""
                body = response.read(limit + 1, decode_content=True)
                if len(body) > limit and kind == "image":
                    return 0, url, b""
                return 200, url, body[:limit]
        except (OSError, ValueError, UnicodeError, urllib3.exceptions.HTTPError):
            return 0, url, b""
        finally:
            if pool is not None:
                pool.close()
    return 0, "", b""


def lines(tree, xpath):
    return [clean(" ".join(el.itertext()), 400) for el in tree.xpath(xpath)]


def parse_page(url, body):
    tree = html.fromstring(body, base_url=url)
    for elem in tree.xpath("//style|//script|//template|//noscript|//svg|//form|//iframe"):
        elem.drop_tree()
    page = dict(
        url=url,
        title=clean(" ".join(tree.xpath("//title/text()"))),
        texts=lines(tree, "//h1|//h2|//h3|//h4|//p|//li|//figcaption|//address"),
        body=clean(" ".join(tree.xpath("//body//text()")), 50000),
        links=[],
        emails=[],
        phones=[],
        photos=[],
    )
    for a in tree.xpath("//a[@href]"):
        href = unquote(a.get("href", ""))
        if href.lower().startswith("mailto:"):
            page["emails"].extend((address.lower(), True) for address in MAIL.findall(href[7:].split("?")[0]))
        elif href.lower().startswith("tel:"):
            digits = re.sub(r"\D", "", href[4:]).removeprefix("1")
            if len(digits) == 10:
                page["phones"].append(digits)
        else:
            link = urljoin(url, a.get("href", "")).split("#")[0]
            if site_url(link) and host(link) == host(url):
                page["links"].append((link, clean(" ".join(a.itertext()), 80)))
    for email in MAIL.findall(page["body"]):
        page["emails"].append((email.lower(), False))
    for a, b, c in PHONE.findall(page["body"]):
        page["phones"].append(a + b + c)
    for img in tree.xpath("//img"):
        caption = clean(img.get("alt") or img.get("title"), 180)
        src = img.get("data-src") or img.get("data-original") or img.get("src")
        if not src:
            continue
        asset = urljoin(url, src)
        description = caption + " " + unquote(urlsplit(asset).path.split("/")[-1])
        if not site_url(asset) or NOT_PHOTO.search(description) or not PROJECT.search(description):
            continue
        rank = (
            int(bool(caption)) * 2
            + int(bool(re.search(r"portfolio|gallery|project", urlsplit(url).path, re.I))) * 4
        )
        page["photos"].append((rank, asset, caption, url))
    return page


def choose_pages(home):
    result = []
    for pattern in (
        r"contact|request.a.quote|estimate",
        r"portfolio|gallery|our.work|recent.projects",
        r"patio|driveway|retaining|excavat|grading|hardscap|concrete",
    ):
        choices = [
            u
            for u, text in home["links"]
            if re.search(pattern, urlsplit(u).path + " " + text, re.I)
            and not re.search(r"blog|article|\.pdf|\/tag\/|\/category\/|design.ideas", u, re.I)
            and u != home["url"]
        ]
        if choices:
            choice = min(choices, key=lambda u: len(urlsplit(u).path))
            if choice not in result:
                result.append(choice)
    return result


@lru_cache(maxsize=2048)
def accepts_mail(domain):
    try:
        output = subprocess.run(
            ["/usr/bin/dig", "+time=2", "+tries=1", "+short", "MX", domain],
            capture_output=True,
            text=True,
            timeout=4,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(re.fullmatch(r"\d+\s+(?:[\w-]+\.)+[\w-]+\.?", line.strip()) for line in output.splitlines())


def project_photo(pages, business_host, service):
    subject = next(
        (
            s
            for s in (
                "patio",
                "driveway",
                "wall",
                "deck",
                "kitchen",
                "foundation",
                "grading",
                "excavation",
                "clearing",
                "drainage",
                "slab",
                "hardscap",
            )
            if s in service
        ),
        None,
    )
    similar = {
        "excavation": r"excavat|dig|site.prep",
        "clearing": r"clear|mulch",
        "grading": r"grad|site.prep",
        "drainage": r"drain|trench",
        "slab": r"slab|flatwork",
        "hardscap": r"hardscap|patio|paver|stone",
    }
    candidates = []
    for page in pages:
        for rank, asset, caption, url in page["photos"]:
            described = caption + " " + unquote(urlsplit(asset).path.split("/")[-1])
            if subject and not re.search(similar.get(subject, subject), described, re.I):
                continue
            candidates.append((rank, asset, caption, url))
    candidates.sort(reverse=True)
    eligible = lambda h: h == business_host or any(h == c or h.endswith("." + c) for c in CDNS)
    for _, asset, caption, source in candidates[:3]:
        status, _, raw = fetch(asset, eligible, kind="image", limit=4500000)
        if status != 200 or not raw:
            continue
        try:
            with Image.open(io.BytesIO(raw)) as im:
                w, h = im.size
                if min(w, h) < 340 or max(w, h) < 640 or w * h > 25000000 or max(w, h) / min(w, h) > 3.5:
                    continue
                im.verify()
                return dict(
                    photo_url=asset,
                    photo_source_url=source,
                    photo_width=w,
                    photo_height=h,
                    photo_file_hash=hashlib.sha256(raw).hexdigest(),
                    photo_caption=caption,
                    photo_review="Source and image file checked automatically. Project ownership requires review.",
                )
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
    return {}


def inspect(seed, state_names):
    origin = site_url(seed.get("website", ""))
    business_host = host(origin)
    if not origin or seed.get("state") not in state_names or not seed.get("city"):
        return None
    home_parts = urlsplit(origin)
    base = home_parts.scheme + "://" + home_parts.netloc + "/"
    within = lambda h: h == business_host
    status, _, txt = fetch(urljoin(base, "robots.txt"), within, kind="text", limit=150000)
    if status not in (200, 404, 410):
        return None
    robots = RobotFileParser()
    robots.parse(
        txt.decode(errors="replace").splitlines() if status == 200 and b"user-agent" in txt.lower() else []
    )
    delay = robots.crawl_delay(AGENT) or robots.crawl_delay("*") or 0
    if delay > 4:
        return None
    pages = []
    urls = [base]
    for url in urls:
        if not robots.can_fetch(AGENT, url):
            continue
        if delay:
            time.sleep(delay)
        status, actual, data = fetch(url, within)
        if status != 200 or not data or not robots.can_fetch(AGENT, actual):
            continue
        try:
            page = parse_page(actual, data)
        except (ValueError, TypeError, UnicodeError, html.etree.ParserError):
            continue
        if OPT_OUT.search(page["body"]):
            return None
        pages.append(page)
        if len(pages) == 1:
            urls.extend(choose_pages(page))
    if not pages:
        return None
    company, city, state = seed["company_name"], seed["city"], seed["state"]
    city_pattern = re.compile(r"\b" + re.escape(city) + r"\b", re.I)
    state_pattern = re.compile(r"\b" + re.escape(state_names[state]) + r"\b", re.I)
    region = re.compile(
        r"(?:[, ]\s*"
        + re.escape(state)
        + r"[ ,]+\d{5}\b|\b"
        + re.escape(city)
        + r"\s*,\s*"
        + re.escape(state)
        + r"\b)",
        re.I,
    )
    loc = next(
        (
            p
            for p in pages
            if city_pattern.search(p["body"]) and (state_pattern.search(p["body"]) or region.search(p["body"]))
        ),
        None,
    )
    if not loc:
        return None
    name_tokens = {t for t in re.findall(r"[a-z0-9]+", company.lower()) if len(t) > 2} - {
        "the",
        "llc",
        "inc",
        "company",
        "concrete",
        "construction",
        "service",
        "services",
        "landscaping",
        "contractor",
        "contractors",
        "hardscapes",
        "landscape",
        "builders",
        "and",
    }
    text = " ".join(p["title"] + " " + p["body"][:600] for p in pages).lower()
    if not (company.lower() in text or any(re.search(r"\b" + re.escape(t) + r"\b", text) for t in name_tokens)):
        return None
    contacts = []
    for p in pages:
        for address, linked in p["emails"]:
            domain = address.split("@")[-1]
            if BAD_MAIL.search(address) or domain != business_host and domain not in FREE:
                continue
            weight = 4 * (domain == business_host) + 3 * linked + 2 * ("contact" in p["url"].lower())
            contacts.append((weight, address, p["url"]))
    if not contacts:
        return None
    _, email, email_url = max(contacts)
    if not accepts_mail(email.rsplit("@", 1)[1]):
        return None
    phone = next((num for p in pages for num in p["phones"]), None)
    if not phone:
        return None
    options = []
    for p in pages:
        for line in p["texts"]:
            if re.search(r"\b(?:blog|inspiration|read more|where to buy|we do not|we don.t)\b", line, re.I):
                continue
            for idx, (name, pattern, photo, ask) in enumerate(PATTERNS):
                if pattern.search(line):
                    weight = (
                        8 * bool(pattern.search(urlsplit(p["url"]).path.replace("-", " ")))
                        + 6 * (len(line) <= 125)
                        + 3 * (len(line) >= 10)
                        - idx / 20
                    )
                    options.append((weight, name, photo, ask, line, p["url"]))
    if not options:
        return None
    _, service, photo, ask, evidence, source = max(options)
    row = dict(
        company_name=company,
        website=pages[0]["url"],
        email=email,
        phone=f"({phone[:3]}) {phone[3:6]}-{phone[6:]}",
        city=city,
        state=state,
        service=service,
        evidence_url=source,
        evidence_excerpt=evidence,
        email_source_url=email_url,
        location_source_url=loc["url"],
        email_verification="Published on the business website. Domain accepts mail. Individual mailbox untested.",
        email_mx_checked_at=now(),
        checked_at=now(),
        opening_line=f"I saw {service} listed on your website while looking at contractors around {city}.",
        outreach_angle=f"For {city}, I’d give {service} a focused ad featuring {photo}. I’d ask homeowners for {ask} before you call them back.",
        discovery_source_url=seed.get("discovery_source_url", ""),
        discovery_credit=seed.get("discovery_credit", ""),
        ad_status="Unverified",
    )
    row.update(project_photo(pages, business_host, service))
    return row
