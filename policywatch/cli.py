"""Commands.

fetch      read each policy from the insurer and store a private copy
backfill   load older copies from the Internet Archive
reread     extract the text again from the stored files, after changing how files are read
ledger     compare stored copies and add new changes to data/changes.json
render     write the website from data/*.json
update     everything the daily run does: fetch, ledger, render
health     exit 1 when a policy has not been read successfully for some days
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import gzip
import os
import re
import sys
import urllib.error
from pathlib import Path

from . import core, diff, net, site

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"
STAMP = "%Y%m%d%H%M%S"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def load_sources() -> list[dict]:
    return json.loads((ROOT / "sources.json").read_text())


def load_config() -> dict:
    config = load_json(ROOT / "config.json", {})
    for key in ("site_url", "repo_url", "contact_url"):
        # An unset repository variable arrives as an empty string: it must not win.
        config[key] = (os.environ.get(key.upper()) or config.get(key, "")).rstrip("/")
    return config


def snapshots(source_id: str) -> list[dict]:
    folder = STATE / source_id
    files = sorted(p for p in folder.glob("2*.json")) if folder.exists() else []
    return [json.loads(p.read_text()) for p in files]


def _last_length(source_id: str, before: str) -> int | None:
    earlier = [s for s in snapshots(source_id) if s["ts"] < before]
    return earlier[-1]["length"] if earlier else None


def _confirmed_cut(source_id: str, text: str, fingerprint: str, ts: str) -> bool:
    """A policy that lost most of its text is held back once, then believed.

    An error page can look like a drastic cut, so the first sighting is refused.
    When a separate read shows exactly the same short text, the insurer really
    did shorten the policy, and hiding that would be the worse mistake.
    """
    if not core.looks_like_policy(text)[0]:
        return False  # not a policy at all, whatever its length
    marker = STATE / source_id / "_cut.json"
    earlier = load_json(marker, {})
    if earlier.get("fingerprint") == fingerprint and earlier.get("ts") != ts:
        marker.unlink()
        return True
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"fingerprint": fingerprint, "ts": ts}))
    return False


def ingest(source: dict, body: bytes, content_type: str, ts: str, origin: str) -> tuple[bool, str]:
    """Store one copy of a policy. Returns (stored, reason-if-not)."""
    text = core.extract_text(body, content_type)
    units = core.sentences(text)
    ok, why = core.looks_like_policy(text, _last_length(source["id"], ts))
    if not ok and not _confirmed_cut(source["id"], text, core.fingerprint(units), ts):
        return False, why
    record = {
        "ts": ts,
        "origin": origin,
        "length": sum(len(u) for u in units),
        "fingerprint": core.fingerprint(units),
        "units": units,
        # The text as extracted, so that a later change to the sentence rules
        # can be applied to old copies exactly as it is to new ones.
        "text": text,
    }
    folder = STATE / source["id"]
    folder.mkdir(parents=True, exist_ok=True)
    # The file itself is kept too, so a better way of reading it can be applied to old copies.
    (folder / f"{ts}.body.gz").write_bytes(gzip.compress(body))
    (folder / f"{ts}.json").write_text(json.dumps(record))
    return True, ""


def cmd_reread(args: argparse.Namespace) -> int:
    """Extract the text again from every stored file, after a change to how files are read."""
    for source in _wanted(args):
        done = missing = 0
        for path in sorted((STATE / source["id"]).glob("2*.json")):
            body = path.with_name(f"{path.stem}.body.gz")
            if not body.exists():
                missing += 1
                continue
            record = json.loads(path.read_text())
            # Without the server's label, the file's own first bytes say whether it is a PDF.
            record["text"] = core.extract_text(gzip.decompress(body.read_bytes()))
            record["units"] = core.sentences(record["text"])
            record["fingerprint"] = core.fingerprint(record["units"])
            record["length"] = sum(len(u) for u in record["units"])
            path.write_text(json.dumps(record))
            done += 1
        print(f"{source['id']:44} read again {done:3}  no file kept {missing}")
    return 0


def _write_check(source_id: str, status: str, detail: str) -> None:
    folder = STATE / source_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "_last_check.json").write_text(
        json.dumps({"ts": _now().strftime(STAMP), "status": status, "detail": detail})
    )


def _wanted(args: argparse.Namespace) -> list[dict]:
    only = getattr(args, "only", None)
    return [s for s in load_sources() if not only or s["id"] in only]


def fetch_one(source: dict) -> tuple[str, str]:
    """Read one policy from the insurer. Returns (status, detail)."""
    try:
        body, content_type = net.fetch(source["url"])
        stored, why = ingest(source, body, content_type, _now().strftime(STAMP), "live")
        status, detail = ("ok", "") if stored else ("suspect", why)
    except net.Blocked:
        status, detail = "blocked", "the site's robots rules disallow this address"
    except urllib.error.HTTPError as error:
        status, detail = "failed", f"HTTP {error.code}"
    except Exception as error:  # noqa: BLE001 - one bad site must not stop the run
        status, detail = "failed", f"{type(error).__name__}: {error}"[:160]
    _write_check(source["id"], status, detail)
    return status, detail


def cmd_fetch(args: argparse.Namespace) -> int:
    failures = 0
    for source in _wanted(args):
        status, detail = fetch_one(source)
        failures += status != "ok"
        print(f"{status:8} {source['id']:22} {detail}")
    return 1 if failures and args.strict else 0


def backfill_one(source: dict, since: int) -> tuple[int, int, dict[str, int]]:
    """Load Internet Archive copies. Returns (captures, stored, reasons-not-stored)."""
    stamps = net.wayback_captures(source["url"], since)
    stored, reasons = 0, {}
    for stamp in stamps:
        if (STATE / source["id"] / f"{stamp}.json").exists():
            continue
        try:
            body, content_type = net.wayback_fetch(source["url"], stamp)
            ok, why = ingest(source, body, content_type, stamp, "archive")
        except Exception as error:  # noqa: BLE001
            ok, why = False, type(error).__name__
        stored += ok
        if not ok:
            reasons[why] = reasons.get(why, 0) + 1
    return len(stamps), stored, reasons


def cmd_backfill(args: argparse.Namespace) -> int:
    for source in _wanted(args):
        try:
            captures, stored, reasons = backfill_one(source, args.since)
        except Exception as error:  # noqa: BLE001
            print(f"{source['id']:22} capture list failed: {error}")
            continue
        print(f"{source['id']:22} captures {captures:3}  stored {stored:3}  unusable {reasons or 0}")
    return 0


def distinct_versions(snaps: list[dict]) -> list[dict]:
    """First sighting of each distinct text, in time order, minus stale copies.

    The Internet Archive sometimes replays an older copy under a newer date, and
    insurers serve stale copies from caches. Two rules catch them:
    - a text seen before is a replay, not a change back (cost: a true rollback
      to an exact earlier text is not reported);
    - a text never seen before whose printed date is older than one already
      seen is an old version captured late.
    """
    seen: set[str] = set()
    newest: dict[str, tuple[int, int, int]] = {}
    versions = []
    for snap in snaps:
        if versions and snap["fingerprint"] == versions[-1]["fingerprint"]:
            versions[-1]["last_ts"] = snap["ts"]  # still the same text on this later date
        if snap["fingerprint"] in seen:
            continue
        seen.add(snap["fingerprint"])
        dates = {k: core.parse_date(snap["meta"].get(k)) for k in ("effective", "last_review")}
        if any(d and k in newest and d < newest[k] for k, d in dates.items()):
            continue
        for key, parsed in dates.items():
            if parsed:
                newest[key] = max(parsed, newest.get(key, parsed))
        versions.append({**snap, "last_ts": snap.get("ts")})
    return versions


def when(change: dict) -> tuple[int, int, int]:
    """Sort key: the insurer's printed date when there is one, else the copy's date."""
    if change["version_date"]:
        return core.parse_date(change["version_date"][1])
    stamp = change["seen_ts"]
    return (int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))


def trim(source: dict, text: str) -> str:
    """Cut a web page down to the policy, using the source's `start` and `end` patterns.

    Without this, an edit to a site's menu reads as an edit to the policy. A
    pattern that no longer matches leaves the text alone. `skip` removes one
    passage, such as a sidebar that lists other policies.
    """
    if source.get("skip"):
        text = re.sub(source["skip"], " ", text, count=1)
    if source.get("start"):
        found = list(re.finditer(source["start"], text))
        text = text[found[-1].start() :] if found else text
    if source.get("end"):
        found = re.search(source["end"], text)
        text = text[: found.start()] if found else text
    return text


def compute(source: dict) -> tuple[dict | None, list[dict]]:
    """What the stored copies of one policy say: (policy facts, changes)."""
    snaps = snapshots(source["id"])
    if not snaps:
        return None, []
    for snap in snaps:
        # Re-derive from stored text so rule changes apply to old copies too.
        flat = trim(source, snap.get("text") or " ".join(snap["units"]))
        snap["units"] = core.sentences(flat)
        snap["fingerprint"] = core.fingerprint(snap["units"])
        snap["meta"] = core.extract_meta(flat)
    live = [s for s in snaps if s["origin"] == "live"]
    facts = {
        "meta": snaps[-1]["meta"],
        "latest_ts": snaps[-1]["ts"],
        "first_ts": snaps[0]["ts"],
        "first_meta": snaps[0]["meta"],
        "last_ok_ts": live[-1]["ts"] if live else None,
    }
    changes, keys = [], set()
    versions = distinct_versions(snaps)
    for before, after in zip(versions, versions[1:]):
        found = diff.compare(before["units"], after["units"], mixed=source.get("scope") == "mixed")
        if found is None:
            continue
        key = f"{source['id']}-{after['ts'][:8]}"
        if key in keys:
            key = f"{source['id']}-{after['ts']}"
        keys.add(key)
        changes.append(
            {
                "key": key,
                "id": source["id"],
                "insurer": source["insurer"],
                "title": source["title"],
                "url": source["url"],
                "seen_ts": after["ts"],
                "previous_ts": before["last_ts"],
                "origin": after["origin"],
                "version_date": core.version_date(before["meta"], after["meta"]),
                "meta_before": before["meta"],
                "meta_after": after["meta"],
                **found,
            }
        )
    return facts, changes


def merge_ledger(ledger: list[dict], computed: list[dict]) -> tuple[list[dict], list[str]]:
    """Add changes the ledger does not hold yet. Published entries never change."""
    held = {change["key"] for change in ledger}
    fresh = [change for change in computed if change["key"] not in held]
    merged = sorted(ledger + fresh, key=when, reverse=True)
    return merged, [change["key"] for change in fresh]


def write_ledger(rebuild: bool) -> list[str]:
    previous = {p["id"]: p for p in load_json(DATA / "policies.json", [])}
    policies, computed = [], []
    for source in load_sources():
        facts, changes = compute(source)
        old = previous.get(source["id"], {})
        if facts is None:  # no stored copies: keep what was published before
            facts = {k: old.get(k) for k in ("meta", "latest_ts", "last_ok_ts", "first_ts", "first_meta")}
        facts["last_ok_ts"] = facts["last_ok_ts"] or old.get("last_ok_ts")
        if old.get("first_ts") and old["first_ts"] < (facts["first_ts"] or "9"):  # older copies since lost
            facts["first_ts"], facts["first_meta"] = old["first_ts"], old.get("first_meta")
        check = load_json(STATE / source["id"] / "_last_check.json", None) or old.get("check")
        policies.append({**source, **facts, "check": check})
        computed += changes
    ledger = [] if rebuild else load_json(DATA / "changes.json", [])
    merged, fresh = merge_ledger(ledger, computed)
    DATA.mkdir(exist_ok=True)
    (DATA / "policies.json").write_text(json.dumps(policies, indent=2) + "\n")
    (DATA / "changes.json").write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return fresh


def cmd_ledger(args: argparse.Namespace) -> int:
    fresh = write_ledger(args.rebuild)
    total = len(load_json(DATA / "changes.json", []))
    print(f"{total} changes in the ledger, {len(fresh)} new: {' '.join(fresh[:20])}")
    return 0


def cmd_render(_: argparse.Namespace) -> int:
    pages = site.write(
        ROOT / "site",
        load_json(DATA / "policies.json", []),
        load_json(DATA / "changes.json", []),
        load_json(ROOT / "reviews.json", {}),
        load_config(),
        _now(),
    )
    print(f"wrote {pages} pages to site/")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    for source in _wanted(args):
        if not snapshots(source["id"]):
            # Nothing to compare against (first run, or the private store was
            # lost): the Internet Archive supplies the copy from before.
            try:
                backfill_one(source, _now().year - 1)
            except Exception as error:  # noqa: BLE001
                print(f"{source['id']:22} no archive copies: {error}")
        status, detail = fetch_one(source)
        print(f"{status:8} {source['id']:22} {detail}")
    cmd_ledger(argparse.Namespace(rebuild=False))
    return cmd_render(args)


def stale(policies: list[dict], now: dt.datetime, days: int) -> list[tuple[str, str]]:
    """Policies not read successfully within `days`: (id, why)."""
    late = []
    for policy in policies:
        last = policy.get("last_ok_ts")
        if not last:
            late.append((policy["id"], "never read from the insurer"))
            continue
        age = now - dt.datetime.strptime(last, STAMP).replace(tzinfo=dt.timezone.utc)
        if age > dt.timedelta(days=days):
            detail = (policy.get("check") or {}).get("detail") or "no detail recorded"
            late.append((policy["id"], f"last read {age.days} days ago ({detail})"))
    return late


def cmd_health(args: argparse.Namespace) -> int:
    late = stale(load_json(DATA / "policies.json", []), _now(), args.days)
    for policy_id, why in late:
        print(f"STALE {policy_id:22} {why}")
    print(f"{len(late)} of the watched policies need attention")
    return 1 if late else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="policywatch", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run, text: str) -> argparse.ArgumentParser:
        command = sub.add_parser(name, help=text)
        command.set_defaults(run=run)
        return command

    fetch = add("fetch", cmd_fetch, "read each policy from the insurer")
    fetch.add_argument("--only", nargs="*")
    fetch.add_argument("--strict", action="store_true", help="exit 1 if any source fails")
    reread = add("reread", cmd_reread, "extract the text again from the stored files")
    reread.add_argument("--only", nargs="*")
    backfill = add("backfill", cmd_backfill, "load older copies from the Internet Archive")
    backfill.add_argument("--since", type=int, default=2024)
    backfill.add_argument("--only", nargs="*")
    ledger = add("ledger", cmd_ledger, "add newly found changes to data/changes.json")
    ledger.add_argument("--rebuild", action="store_true", help="recompute every entry from stored copies")
    add("render", cmd_render, "write the website from data/*.json")
    update = add("update", cmd_update, "fetch, ledger and render in one step")
    update.add_argument("--only", nargs="*")
    health = add("health", cmd_health, "exit 1 when a policy has gone unread")
    health.add_argument("--days", type=int, default=3)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
