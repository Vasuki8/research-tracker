"""Date parsing for the many formats the sources use. Everything returns a datetime.date or None."""

from __future__ import annotations

import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def _safe(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    if not (1990 <= y <= 2100):
        return None
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(text: str | None) -> date | None:
    """Parse one date string written in any common form. Returns None if nothing is found."""
    if not text:
        return None
    s = text.strip()
    # ISO 8601, with or without time.
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return _safe(int(m[1]), int(m[2]), int(m[3]))
    # RFC 822 (RSS pubDate), e.g. "Mon, 14 Dec 2026 10:00:00 GMT".
    try:
        dt = parsedate_to_datetime(s)
        if dt:
            return dt.date()
    except (TypeError, ValueError, IndexError):
        pass
    return find_date(s)


def find_date(text: str | None) -> date | None:
    """Find the first full date (day, month and year) inside free text."""
    found = find_dates(text)
    return found[0][1] if found else None


def find_dates(text: str | None) -> list[tuple[int, date]]:
    """All full dates in free text, as (position, date), in order."""
    if not text:
        return []
    s = text.lower()
    out: list[tuple[int, date]] = []
    patterns = [
        # 14 Dec 2026, 10 December, 2026, 30 Sep 26
        (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-]+{_MON}\.?,?[\s\-]+(\d{{4}}|\d{{2}})\b", lambda g: _safe(int(g[2]), MONTHS[g[1]], int(g[0]))),
        # Dec 14, 2026 / December 7 2026
        (rf"\b{_MON}\.?[\s\-]+(\d{{1,2}})(?:st|nd|rd|th)?,?[\s\-]+(\d{{4}})\b", lambda g: _safe(int(g[2]), MONTHS[g[0]], int(g[1]))),
        # 14.12.2026, 14/12/2026 (Indian sites write day first)
        (r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", lambda g: _safe(int(g[2]), int(g[1]), int(g[0]))),
    ]
    for pat, build in patterns:
        for m in re.finditer(pat, s):
            d = build(m.groups())
            if d:
                out.append((m.start(), d))
    out.sort(key=lambda t: t[0])
    return out


def date_from_url(url: str) -> tuple[date | None, str]:
    """Guess a publication date from a link. Returns (date, precision) with precision 'day', 'month' or ''."""
    u = url.lower()
    # 20261214 (yyyymmdd) bounded by non-digits.
    for m in re.finditer(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", u):
        d = _safe(int(m[1]), int(m[2]), int(m[3]))
        if d:
            return d, "day"
    # 10_12_2026 or 10-12-2026 (dd mm yyyy)
    m = re.search(r"(?<!\d)(\d{2})[_-](\d{2})[_-](20\d{2})(?!\d)", u)
    if m:
        d = _safe(int(m[3]), int(m[2]), int(m[1]))
        if d:
            return d, "day"
    # /2026/12/14/
    m = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", u)
    if m:
        d = _safe(int(m[1]), int(m[2]), int(m[3]))
        if d:
            return d, "day"
    # dec-7-2026
    m = re.search(rf"{_MON}[-_](\d{{1,2}})[-_](20\d{{2}})(?!\d)", u)
    if m:
        d = _safe(int(m[3]), MONTHS[m[1]], int(m[2]))
        if d:
            return d, "day"
    # 202611 (yyyymm), e.g. beigebook202611
    m = re.search(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(?!\d)", u)
    if m:
        return _safe(int(m[1]), int(m[2]), 1), "month"
    # december-2026, Sep-2026, oct%202026
    m = re.search(rf"{_MON}(?:[-_ ]|%20)?(20\d{{2}})(?!\d)", u)
    if m:
        return _safe(int(m[2]), MONTHS[m[1]], 1), "month"
    return None, ""


def to_date(value: str | date | datetime | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parse_date(value)
