"""Parse Google AI Mode answers from the ScrapingBee Google API."""
import asyncio
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from selectolax.lexbor import LexborHTMLParser

HIGHLIGHT = re.compile(r"\s*\[Highlight (?:start|end)\]\s*")
# Inline source labels, such as "Reddit · r/SaaS +2" after a word joiner
SOURCE_LABEL = re.compile(
    r"\u2060\s*[^\u00b7\u2060]{1,40}?\s\u00b7\s(?:\S+(?:\s\S+){0,4}?\s\+\d+|\S+)")
TRACKING_PARAMS = {"srsltid", "utm_source", "utm_medium", "utm_campaign"}
GOTO_LIMIT = asyncio.Semaphore(5)  # max goto lookups sent to google.com at the same time
GOOGLE_SORRY = asyncio.Event()  # set once Google serves its /sorry page


def clean_text(text):
    """Remove highlight markers and source labels, and collapse whitespace."""
    text = SOURCE_LABEL.sub(" ", text or "").replace("\u2060", " ")
    return " ".join(HIGHLIGHT.sub(" ", text).split())


def source_urls(answer):
    """Merge links and citations. Each list can hold URLs the other lacks."""
    urls = [link["url"] for link in answer.get("links", [])]
    for citation in answer.get("citations", []):
        urls += citation.get("urls", [])
    return urls


def answer_tables(html):
    """Return each table in the answer HTML as a list of rows of cell text."""
    tree = LexborHTMLParser(html or "")
    tree.strip_tags(["script", "style"])  # product cells can embed scripts
    tables = []
    for table in tree.css("table"):
        rows = [[" ".join(cell.text(separator=" ").split())
                 for cell in tr.css("th, td")]
                for tr in table.css("tr")]
        tables.append([row for row in rows if any(row)])
    return tables


def normalize_url(url):
    """Drop tracking parameters and fragments so URLs compare cleanly."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query)
             if k not in TRACKING_PARAMS]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path,
                       urlencode(query), ""))


def domain_of(url):
    parts = urlsplit(url)
    host = parts.netloc.lower().removeprefix("www.")
    if host.startswith("google.") and "ibp=oshop" in parts.query:
        return "google-shopping"  # product cards, not a cited publisher
    if host.startswith("google.") and parts.path == "/goto":
        return "unresolved"  # lookup failed; retried if the link appears again
    return host


async def resolve_goto(client, url, cache):
    """Return the destination of a google.com/goto link, or the link itself."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    if not (re.fullmatch(r"google\.[a-z]{2,3}(\.[a-z]{2})?", host)
            and parts.path == "/goto"):
        return url
    if url in cache:
        return cache[url]
    if GOOGLE_SORRY.is_set():
        return url  # Google is rate-limiting this IP: send no more lookups
    async with GOTO_LIMIT:
        try:
            # GET without following the redirect, then read Location.
            resp = await client.get(url, follow_redirects=False, timeout=15)
        except httpx.HTTPError:
            return url
    location = urlsplit(resp.headers.get("location", ""))
    rate_limited = (location.netloc.endswith("google.com")
                    and location.path.startswith("/sorry"))
    if rate_limited:
        GOOGLE_SORRY.set()
    if resp.status_code != 302 or rate_limited:
        return url  # not resolved: keep the raw link and don't cache it
    cache[url] = location.geturl()
    return cache[url]
