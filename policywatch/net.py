"""Polite fetching: robots rules are honored and requests are spaced out."""

from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

USER_AGENT = "Mozilla/5.0 (compatible; gac-policy-watch/0.1)"
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_last_hit: dict[str, float] = {}


class Blocked(Exception):
    """The site's robots rules disallow this URL."""


def _wait(host: str, gap: float) -> None:
    since = time.monotonic() - _last_hit.get(host, 0.0)
    if since < gap:
        time.sleep(gap - since)
    _last_hit[host] = time.monotonic()


def _open(url: str, timeout: int = 45) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body, content_type = response.read(), response.headers.get("Content-Type", "")
    # Raw archive replays keep the original gzip encoding.
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return body, content_type


def allowed(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = parts.netloc
    if host not in _robots:
        parser = urllib.robotparser.RobotFileParser()
        try:
            body, _ = _open(f"{parts.scheme}://{host}/robots.txt", timeout=20)
            parser.parse(body.decode("utf-8", "replace").splitlines())
            _robots[host] = parser
        except urllib.error.HTTPError as error:
            # A missing robots file means no rules; other errors mean unknown, so stay out.
            _robots[host] = None if error.code in (404, 410) else _deny_all()
        except OSError:
            _robots[host] = _deny_all()
    parser = _robots[host]
    return True if parser is None else parser.can_fetch(USER_AGENT, url)


def _deny_all() -> urllib.robotparser.RobotFileParser:
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(["User-agent: *", "Disallow: /"])
    return parser


def fetch(url: str, gap: float = 1.5) -> tuple[bytes, str]:
    if not allowed(url):
        raise Blocked(url)
    _wait(urllib.parse.urlsplit(url).netloc, gap)
    return _open(url)


def wayback_captures(url: str, since_year: int, cap: int = 12) -> list[str]:
    """Timestamps of archived copies worth fetching.

    PDFs are byte-identical between edits, so one capture per distinct digest is
    enough. HTML digests change with page furniture, so take one per month.
    """
    query = urllib.parse.urlencode(
        {
            "url": url,
            "output": "json",
            "fl": "timestamp,digest,mimetype",
            "filter": "statuscode:200",
            "from": str(since_year),
        }
    )
    _wait("web.archive.org", 1.5)
    body, _ = _open(f"https://web.archive.org/cdx/search/cdx?{query}", timeout=90)
    rows = json.loads(body or b"[]")[1:]
    return pick_captures(rows, cap)


def pick_captures(rows: list[list[str]], cap: int) -> list[str]:
    pdf = sum("pdf" in row[2] for row in rows) > len(rows) / 2
    first: dict[str, str] = {}
    for timestamp, digest, _ in rows:
        first.setdefault(digest if pdf else timestamp[:6], timestamp)
    stamps = sorted(first.values())
    if pdf and len(stamps) > cap:
        step = (len(stamps) - 1) / (cap - 1)
        stamps = sorted({stamps[round(i * step)] for i in range(cap)})
    return stamps


def wayback_fetch(url: str, timestamp: str) -> tuple[bytes, str]:
    _wait("web.archive.org", 1.5)
    return _open(wayback_url(url, timestamp, raw=True), timeout=90)


def wayback_url(url: str, timestamp: str, raw: bool = False) -> str:
    return f"https://web.archive.org/web/{timestamp}{'id_' if raw else ''}/{url}"
