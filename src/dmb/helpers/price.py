"""Read price limits such as "under $20" or "between $10 and $25" from a message.

A number counts as a price only when it has a currency marker ($, dollars, usd, bucks)
or sits next to a price word such as budget or spend. This keeps "5 MG" and
"kids under 12" from being read as prices.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"

# Words after a number that mean it is not money
_UNITS = (
    r"mg|mcg|µg|ug|g|grams?|kg|iu|ml|l|liters?|oz|fl|lbs?|ct|count|caps?|capsules?|tabs?|tablets?|"
    r"softgels?|gummies|gummy|chews?|lozenges?|servings?|scoops?|packs?|%|percent|billion|cfu|"
    r"days?|weeks?|months?|years?|yrs?|hours?|minutes?|x|k|calories|kcal|pounds?"
)

_CURRENCY_SUFFIX = r"\s*(?:dollars?|usd|bucks)\b"

# An amount with a currency marker before or after it
_MONEY = rf"(?:\$\s*(?P<{{g}}a>{_NUM})|(?P<{{g}}b>{_NUM})(?={_CURRENCY_SUFFIX})|usd\s*(?P<{{g}}c>{_NUM}))"

# An amount with no currency marker, allowed only in a clear price context
_BARE = rf"(?P<{{g}}d>{_NUM})(?!\s*(?:{_UNITS})\b)(?![\d.,])"


def _money(group: str) -> str:
    return _MONEY.replace("{g}", group)


def _amount(group: str, allow_bare: bool) -> str:
    money = _money(group)
    if not allow_bare:
        return f"(?:{money})"
    return f"(?:{money}|{_BARE.replace('{g}', group)})"


_PRICE_WORDS = r"(?:price[sd]?|cost(?:s|ing)?|budget|spend|pay|paying|cheap(?:er|est)?|afford(?:able)?)"

_MAX_WORDS = (
    r"under|below|less\s+than|lower\s+than|cheaper\s+than|no\s+more\s+than|not\s+more\s+than|"
    r"at\s+most|up\s+to|max(?:imum)?(?:\s+of)?|within|budget\s+(?:of|is|around)|<=?"
)
_MIN_WORDS = r"over|above|more\s+than|greater\s+than|at\s+least|min(?:imum)?(?:\s+of)?|starting\s+at|from|>=?"


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# Ranges are matched first and removed so their numbers are not read twice
_RANGE_PATTERNS = [
    _compile(rf"\bbetween\s+{_amount('x', True)}\s*(?:and|to|-)\s*{_amount('y', True)}"),
    _compile(rf"\bfrom\s+{_amount('x', True)}\s*(?:to|-)\s*{_amount('y', True)}"),
    _compile(rf"{_amount('x', False)}\s*(?:-|to|–)\s*{_amount('y', True)}"),
]

_MAX_PATTERNS = [
    _compile(rf"(?:\b|(?<=\s)|^)(?:{_MAX_WORDS})\s*{_amount('x', False)}"),
    _compile(rf"{_amount('x', False)}\s*(?:or\s+less|or\s+under|and\s+under|and\s+below|max(?:imum)?)\b"),
    _compile(rf"\b{_PRICE_WORDS}\b[\w\s]{{0,20}}?\b(?:{_MAX_WORDS})\s*{_amount('x', True)}"),
    _compile(rf"\b(?:{_MAX_WORDS})\s*{_amount('x', True)}\s*(?:{_PRICE_WORDS})\b"),
]

_MIN_PATTERNS = [
    _compile(rf"(?:\b|(?<=\s)|^)(?:{_MIN_WORDS})\s*{_amount('x', False)}"),
    _compile(rf"{_amount('x', False)}\s*(?:or\s+more|and\s+up|and\s+above|or\s+above|\+)"),
    _compile(rf"\b{_PRICE_WORDS}\b[\w\s]{{0,20}}?\b(?:{_MIN_WORDS})\s*{_amount('x', True)}"),
]


class PriceRange(BaseModel):
    min_price: float | None = None
    max_price: float | None = None

    @property
    def empty(self) -> bool:
        return self.min_price is None and self.max_price is None


def _value(match: re.Match[str], group: str) -> float | None:
    for suffix in ("a", "b", "c", "d"):
        try:
            text = match.group(f"{group}{suffix}")
        except IndexError:
            continue
        if text:
            return float(text.replace(",", ""))
    return None


def _blank(text: str, match: re.Match[str]) -> str:
    start, end = match.span()
    return text[:start] + " " * (end - start) + text[end:]


def parse_price_range(text: str) -> PriceRange:
    """Return the minimum and maximum price a message asks for, if any."""
    work = text.replace("’", "'")
    result = PriceRange()

    for pattern in _RANGE_PATTERNS:
        match = pattern.search(work)
        if match:
            low, high = _value(match, "x"), _value(match, "y")
            if low is not None and high is not None:
                result.min_price, result.max_price = min(low, high), max(low, high)
                return result

    for pattern in _MAX_PATTERNS:
        match = pattern.search(work)
        if match:
            value = _value(match, "x")
            if value is not None:
                result.max_price = value
                work = _blank(work, match)
                break

    for pattern in _MIN_PATTERNS:
        match = pattern.search(work)
        if match:
            value = _value(match, "x")
            if value is not None:
                result.min_price = value
                break

    return result
