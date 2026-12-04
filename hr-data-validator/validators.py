"""Deterministic, framework-free field validators for HR onboarding data.

Design rules
------------
* Pure functions: no Streamlit / pandas imports, trivially unit-testable.
* Every validator returns a ``FieldResult``: a normalised value, OR one clear
  error message, plus optional "notes" describing auto-fixes that were applied.
* Error messages never echo a raw Aadhaar number (only counts / rule names).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches
from typing import Optional, Sequence

# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
NULL_TOKENS = frozenset(
    {"", "nan", "null", "none", "n/a", "na", "nil", "-", "--", "?", "#n/a", "undefined"}
)
MIN_JOINING_DATE = date(1980, 1, 1)

_INVISIBLE_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_SCI_RE = re.compile(r"^\d+(\.\d+)?[eE][+-]?\d+$")  # e.g. 9.87654E+09 (Excel damage)
_FLOAT_INT_RE = re.compile(r"^\d+\.0+$")  # e.g. 9876543210.0


@dataclass(frozen=True)
class FieldResult:
    """Outcome of validating one cell."""

    value: str = ""
    error: Optional[str] = None
    notes: tuple = ()

    @property
    def ok(self) -> bool:
        return self.error is None


def _err(message: str) -> FieldResult:
    return FieldResult(error=message)


def clean_text(value) -> str:
    """Trim, collapse whitespace, drop zero-width / non-breaking characters."""
    if value is None:
        return ""
    s = str(value).replace("\u00a0", " ")
    s = _INVISIBLE_RE.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def is_missing(value) -> bool:
    return clean_text(value).lower() in NULL_TOKENS


# --------------------------------------------------------------------------- #
# Employee ID
# --------------------------------------------------------------------------- #
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,29}$")


def validate_employee_id(raw) -> FieldResult:
    if is_missing(raw):
        return _err("Employee ID is missing")
    s = clean_text(raw)
    notes = []
    if _FLOAT_INT_RE.match(s):
        s = s.split(".")[0]
        notes.append("Removed trailing '.0' from Employee ID")
    if not _ID_RE.match(s):
        return _err(
            "Employee ID has invalid characters or is longer than 30 characters "
            "(allowed: letters, digits, . _ / -)"
        )
    return FieldResult(value=s, notes=tuple(notes))


def id_key(value: str) -> str:
    """Case-insensitive key used for duplicate detection (E1001 == e1001)."""
    return value.casefold()


# --------------------------------------------------------------------------- #
# Name
# --------------------------------------------------------------------------- #
_NAME_PUNCT = set(" .'’-")


def _is_name_char(c: str) -> bool:
    # Letters (any script) + combining marks (Devanagari matras etc.) + light punctuation
    import unicodedata

    return c in _NAME_PUNCT or unicodedata.category(c)[0] in ("L", "M")


def validate_name(raw) -> FieldResult:
    if is_missing(raw):
        return _err("Name is missing")
    s = clean_text(raw)
    if len(s) < 2 or len(s) > 100:
        return _err("Name must be between 2 and 100 characters")
    bad = []
    for c in s:
        if not _is_name_char(c) and c not in bad:
            bad.append(c)
    if bad:
        shown = ", ".join(repr(c) for c in bad[:5])
        return _err(f"Name contains invalid characters: {shown}")
    if sum(c.isalpha() for c in s) < 2:
        return _err("Name must contain at least two letters")
    return FieldResult(value=s)


# --------------------------------------------------------------------------- #
# Email
# --------------------------------------------------------------------------- #
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$"
)
_DOMAIN_TYPOS = {
    "gmial.com": "gmail.com",
    "gmai.com": "gmail.com",
    "gmail.con": "gmail.com",
    "gamil.com": "gmail.com",
    "yahooo.com": "yahoo.com",
    "yaho.com": "yahoo.com",
    "hotmial.com": "hotmail.com",
    "outlok.com": "outlook.com",
}


def validate_email(raw) -> FieldResult:
    if is_missing(raw):
        return _err("Email is missing")
    s = clean_text(raw)
    if " " in s:
        return _err("Email contains spaces")
    n_at = s.count("@")
    if n_at == 0:
        return _err("Email is missing '@'")
    if n_at > 1:
        return _err("Email has more than one '@' (or multiple addresses)")
    local, domain = s.split("@")
    if not local:
        return _err("Email has nothing before '@'")
    if not domain:
        return _err("Email has nothing after '@'")
    if ".." in s or local.startswith(".") or local.endswith("."):
        return _err("Email has misplaced dots")
    if "." not in domain:
        return _err("Email domain has no '.' (expected e.g. company.com)")
    if len(s) > 254 or len(local) > 64 or not _EMAIL_RE.match(s):
        return _err("Email format is invalid")
    notes = ()
    suggestion = _DOMAIN_TYPOS.get(domain.lower())
    if suggestion:
        notes = (f"Email domain '{domain}' may be a typo — did you mean '{suggestion}'?",)
    return FieldResult(value=s.lower(), notes=notes)


# --------------------------------------------------------------------------- #
# Phone (Indian 10-digit mobile)
# --------------------------------------------------------------------------- #
def validate_phone(raw) -> FieldResult:
    if is_missing(raw):
        return _err("Phone is missing")
    s = clean_text(raw)
    notes = []
    if _SCI_RE.match(s):
        return _err(
            "Phone looks like Excel scientific notation (digits were lost) — "
            "re-export the column as text"
        )
    if _FLOAT_INT_RE.match(s):
        s = s.split(".")[0]
        notes.append("Removed trailing '.0' from Phone")
    if re.search(r"[^\d\s+\-().]", s):
        return _err("Phone contains letters or invalid characters")
    digits = re.sub(r"\D", "", s)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
        notes.append("Removed +91 country code from Phone")
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
        notes.append("Removed leading 0 from Phone")
    if len(digits) != 10:
        return _err(f"Phone must have 10 digits, found {len(digits)}")
    if digits[0] not in "6789":
        return _err("Phone must start with 6, 7, 8 or 9 (Indian mobile numbers)")
    if len(set(digits)) == 1:
        return _err("Phone is a repeated-digit placeholder")
    return FieldResult(value=digits, notes=tuple(notes))


# --------------------------------------------------------------------------- #
# Aadhaar: format + Verhoeff checksum + masking
# --------------------------------------------------------------------------- #
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(number: str) -> bool:
    """True if the digit string (check digit included) passes Verhoeff."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> int:
    """Check digit to append to ``number`` (used to build realistic test data)."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[(i + 1) % 8][int(ch)]]
    return _VERHOEFF_INV[c]


def validate_aadhaar(raw, verify_checksum: bool = True) -> FieldResult:
    """Validate an Aadhaar number. NOTE: ``value`` holds the raw digits — callers
    must mask it immediately and never persist/export it."""
    if is_missing(raw):
        return _err("Aadhaar is missing")
    s = clean_text(raw)
    notes = []
    if _SCI_RE.match(s):
        return _err(
            "Aadhaar looks like Excel scientific notation (digits were lost) — "
            "re-export the column as text"
        )
    if _FLOAT_INT_RE.match(s):
        s = s.split(".")[0]
        notes.append("Removed trailing '.0' from Aadhaar")
    if re.search(r"[^\d\s-]", s):
        return _err("Aadhaar must contain only digits (spaces or hyphens allowed)")
    digits = re.sub(r"[\s-]", "", s)
    if len(digits) != 12:
        return _err(f"Aadhaar must have 12 digits, found {len(digits)}")
    if digits[0] in "01":
        return _err("Aadhaar cannot start with 0 or 1")
    if len(set(digits)) == 1:
        return _err("Aadhaar is a repeated-digit placeholder")
    if verify_checksum and not verhoeff_valid(digits):
        return _err("Aadhaar fails the Verhoeff checksum (likely a typo)")
    return FieldResult(value=digits, notes=tuple(notes))


def mask_aadhaar(raw) -> str:
    """XXXX-XXXX-1234. Works on valid AND invalid input; '' stays ''."""
    s = clean_text(raw)
    if is_missing(s):
        return ""
    if _SCI_RE.match(s):
        return "XXXX-XXXX-XXXX"
    if _FLOAT_INT_RE.match(s):
        s = s.split(".")[0]
    digits = re.sub(r"\D", "", s)
    if len(digits) >= 4:
        return f"XXXX-XXXX-{digits[-4:]}"
    return "XXXX-XXXX-XXXX"


_AADHAAR_LIKE_RE = re.compile(r"^\d{4}[ -]?\d{4}[ -]?\d{4}$")


def mask_aadhaar_like_cell(value):
    """Defence in depth: mask any cell that is *entirely* a 12-digit number,
    e.g. inside columns we did not recognise."""
    if isinstance(value, str) and _AADHAAR_LIKE_RE.match(value.strip()):
        return mask_aadhaar(value)
    return value


# --------------------------------------------------------------------------- #
# Date of joining
# --------------------------------------------------------------------------- #
_FULL_MONTHS = (
    "january february march april may june july august "
    "september october november december"
).split()
_MONTH_LOOKUP = {}
for _i, _name in enumerate(_FULL_MONTHS, 1):
    _MONTH_LOOKUP[_name] = _i
    _MONTH_LOOKUP[_name[:3]] = _i
_MONTH_LOOKUP["sept"] = 9

_ISO_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")
_NUM_RE = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})")
_DMY_TXT_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]*([A-Za-z]{3,9})\.?[\s\-/.,]*(\d{4}|\d{2})"
)
_MDY_TXT_RE = re.compile(
    r"([A-Za-z]{3,9})\.?[\s\-/.]*(\d{1,2})(?:st|nd|rd|th)?[\s,\-/.]+(\d{4})"
)


def _expand_year(ys: str, today: date, notes: list) -> int:
    if len(ys) == 4:
        return int(ys)
    yy = int(ys)
    year = 2000 + yy if 2000 + yy <= today.year + 1 else 1900 + yy
    notes.append(f"Two-digit year '{ys}' read as {year}")
    return year


def validate_date(raw, *, today: Optional[date] = None, max_future_days: int = 90) -> FieldResult:
    """Parse many human date formats into ISO YYYY-MM-DD.

    Convention: numeric dates are DD/MM/YYYY (India). If the second number is
    > 12 the date can only be MM/DD and is read that way (with a note).
    """
    today = today or date.today()
    if is_missing(raw):
        return _err("Date of Joining is missing")
    s = clean_text(raw)
    notes: list = []
    y = m = d = None

    if (mt := _ISO_RE.fullmatch(s)):
        y, m, d = (int(g) for g in mt.groups())
    elif (mt := _NUM_RE.fullmatch(s)):
        a, b = int(mt.group(1)), int(mt.group(2))
        y = _expand_year(mt.group(3), today, notes)
        if b > 12 and a <= 12:
            m, d = a, b
            notes.append(f"Read as MM/DD/YYYY because {b} cannot be a month")
        else:
            d, m = a, b
            if a <= 12 and b <= 12 and a != b:
                notes.append("Ambiguous date read as DD/MM/YYYY (Indian convention) — please confirm")
    elif (mt := _DMY_TXT_RE.fullmatch(s)):
        d = int(mt.group(1))
        m = _MONTH_LOOKUP.get(mt.group(2).lower())
        y = _expand_year(mt.group(3), today, notes)
        if m is None:
            return _err(f"Date of Joining has an unrecognised month name '{mt.group(2)}'")
    elif (mt := _MDY_TXT_RE.fullmatch(s)):
        m = _MONTH_LOOKUP.get(mt.group(1).lower())
        d = int(mt.group(2))
        y = int(mt.group(3))
        if m is None:
            return _err(f"Date of Joining has an unrecognised month name '{mt.group(1)}'")
    elif re.fullmatch(r"\d{5}", s) and 20000 <= int(s) <= 70000:
        converted = date(1899, 12, 30) + timedelta(days=int(s))
        y, m, d = converted.year, converted.month, converted.day
        notes.append("Converted Excel serial date number")
    else:
        return _err(
            f"Date of Joining '{s}' is not in a recognised format "
            "(e.g. 2024-01-31 or 31/01/2024)"
        )

    try:
        dt = date(y, m, d)
    except ValueError:
        return _err(f"Date of Joining '{s}' is not a real calendar date")
    if dt < MIN_JOINING_DATE:
        return _err(f"Date of Joining {dt.isoformat()} is before {MIN_JOINING_DATE.year}")
    if dt > today + timedelta(days=max_future_days):
        return _err(
            f"Date of Joining {dt.isoformat()} is more than {max_future_days} days in the future"
        )
    if dt > today:
        notes.append("Joining date is in the future (upcoming joiner)")
    return FieldResult(value=dt.isoformat(), notes=tuple(notes))


# --------------------------------------------------------------------------- #
# Department
# --------------------------------------------------------------------------- #
DEFAULT_DEPARTMENTS = (
    "Engineering",
    "Human Resources",
    "Finance",
    "Sales",
    "Marketing",
    "Operations",
    "IT",
    "Legal",
    "Customer Support",
    "Product",
    "Design",
    "Administration",
)
_SYNONYM_GROUPS = (
    ("human resources", "hr", "human resource", "people ops", "people operations"),
    ("engineering", "eng", "engg", "dev", "development"),
    ("information technology", "it", "i t"),
    ("finance", "fin", "accounts", "accounting", "finance and accounts"),
    ("operations", "ops"),
    ("marketing", "mktg"),
    ("customer support", "support", "customer service"),
    ("administration", "admin"),
)


def _dept_key(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[_\-/.]", " ", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def validate_department(
    raw, allowed: Sequence[str] = DEFAULT_DEPARTMENTS, reject_unknown: bool = True
) -> FieldResult:
    if is_missing(raw):
        return _err("Department is missing")
    s = clean_text(raw)
    key = _dept_key(s)
    lookup = {_dept_key(a): a for a in allowed}

    def hit(canonical: str, how: str = "") -> FieldResult:
        notes = (f"Department '{s}' standardised to '{canonical}'{how}",) if canonical != s else ()
        return FieldResult(value=canonical, notes=notes)

    if key in lookup:
        return hit(lookup[key])
    for group in _SYNONYM_GROUPS:
        if key in group:
            for member in group:
                if member in lookup:
                    return hit(lookup[member])
    close = get_close_matches(key, list(lookup), n=1, cutoff=0.85)
    if close:
        return hit(lookup[close[0]], " (spelling)")
    if reject_unknown:
        return _err(f"Unknown department '{s}' (allowed: {', '.join(allowed)})")
    return FieldResult(value=s, notes=(f"Department '{s}' is not in the allowed list",))
