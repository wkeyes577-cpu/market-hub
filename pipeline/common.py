"""Shared helpers for the daily data job."""
from __future__ import annotations

import csv
import io
import json
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "site" / "data"
HISTORY = ROOT / "history"

UA = os.environ.get(
    "HUB_USER_AGENT",
    "market-hub/1.0 (personal market research dashboard)",
)

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept": "*/*"})


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today() -> date:
    return datetime.now(timezone.utc).date()


_dead_hosts: dict[str, str] = {}
_timeouts: dict[str, int] = {}


def get(url: str, *, params=None, headers=None, timeout=15, retries=1, browser=False):
    """GET with a short retry. A host that times out or refuses the connection is skipped for the rest of the run."""
    from urllib.parse import urlparse

    host = urlparse(url).netloc
    if host in _dead_hosts:
        raise RuntimeError(f"skipped: {host} unreachable earlier this run ({_dead_hosts[host]})")
    h = dict(headers or {})
    if browser:
        h.setdefault(
            "User-Agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        )
    last = None
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            r = _session.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
            r.raise_for_status()
            print(f"  GET {host} {r.status_code} {time.time() - t0:.1f}s")
            return r
        except requests.Timeout as e:
            _timeouts[host] = _timeouts.get(host, 0) + 1
            if _timeouts[host] >= 2:
                _dead_hosts[host] = "timed out twice"
            print(f"  GET {host} FAILED timeout {time.time() - t0:.1f}s")
            last = e
            if host in _dead_hosts:
                raise
        except requests.ConnectionError as e:
            _dead_hosts[host] = "connection refused"
            print(f"  GET {host} FAILED {type(e).__name__} {time.time() - t0:.1f}s")
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  GET {host} FAILED {e} {time.time() - t0:.1f}s")
            if attempt < retries:
                code = getattr(getattr(e, "response", None), "status_code", None)
                time.sleep(20 if code == 429 else 2)
    raise last  # type: ignore[misc]


def post_json(url: str, payload: dict, timeout=20):
    r = _session.post(url, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def read_csv_text(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def load_config(name: str):
    with open(CONFIG / name, encoding="utf-8") as f:
        return json.load(f)


def write_json(name: str, obj) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / name, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def read_json(path: Path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def append_history(name: str, key: str, record: dict) -> list[dict]:
    """Keep a small rolling history file (one record per key, newest last)."""
    HISTORY.mkdir(parents=True, exist_ok=True)
    path = HISTORY / name
    rows = read_json(path, []) or []
    rows = [r for r in rows if r.get("key") != key]
    rows.append({"key": key, **record})
    rows = rows[-800:]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)
    return rows


class Status:
    """Collects per-source success or failure for the status panel."""

    def __init__(self, section: str):
        self.section = section
        self.items: list[dict] = []

    def ok(self, source: str, detail: str = ""):
        self.items.append({"source": source, "ok": True, "detail": detail})

    def fail(self, source: str, err) -> None:
        msg = str(err)[:200]
        self.items.append({"source": source, "ok": False, "detail": msg})
        print(f"[{self.section}] FAILED {source}: {msg}")

    def as_dict(self):
        return {"section": self.section, "items": self.items}


def pct_change(new, old):
    try:
        if new is None or old in (None, 0):
            return None
        return (float(new) / float(old) - 1) * 100
    except (TypeError, ValueError):
        return None


def agree(a, b, tol_abs=None, tol_pct=None):
    """Return 'match', 'mismatch' or 'unchecked' for a cross-check."""
    if a is None or b is None:
        return "unchecked"
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return "unchecked"
    if tol_abs is not None and abs(a - b) <= tol_abs:
        return "match"
    if tol_pct is not None and b != 0 and abs(a / b - 1) * 100 <= tol_pct:
        return "match"
    return "mismatch"


# ---------- image currency rules ----------
import re as _re
from datetime import timedelta as _td

HOTEL_WORDS = _re.compile(r"\b(hotel|hotels|resort|resorts|inn|lodge|suites)\b", _re.I)


def image_url_date(url: str):
    """A date embedded in an image URL (e.g. /wp-content/uploads/2026/11/), or None."""
    m = _re.search(r"/(20\d{2})/(0[1-9]|1[0-2])/", url or "")
    if m:
        return date(int(m.group(1)), int(m.group(2)), 1)
    m = _re.search(r"(20\d{2})[-_]?(0[1-9]|1[0-2])[-_]?([0-3]\d)", url or "")
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def current_image(url: str | None, title: str, published_iso: str | None):
    """Apply Will's rule: city/hotel photos must be within 2 years of this refresh.
    Hotel stories need a verifiable image date; others need a recent article."""
    if not url:
        return None
    cutoff = today() - _td(days=730)
    if HOTEL_WORDS.search(title or ""):
        d = image_url_date(url)
        return url if d and d >= cutoff else None
    if published_iso and published_iso[:10] >= cutoff.isoformat():
        return url
    return None
