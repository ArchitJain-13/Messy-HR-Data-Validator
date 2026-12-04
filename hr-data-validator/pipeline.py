"""CSV loading, column mapping, row-level validation and export helpers.

Pure pandas/stdlib — no Streamlit — so the whole pipeline is testable headless.
Raw Aadhaar numbers are masked the moment they are validated and are never
stored in any output structure.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from validators import (
    DEFAULT_DEPARTMENTS,
    FieldResult,
    clean_text,
    id_key,
    is_missing,
    mask_aadhaar,
    mask_aadhaar_like_cell,
    validate_aadhaar,
    validate_date,
    validate_department,
    validate_email,
    validate_employee_id,
    validate_name,
    validate_phone,
)

# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
CANONICAL_FIELDS = (
    "employee_id",
    "name",
    "email",
    "phone",
    "aadhaar",
    "date_of_joining",
    "department",
)
FIELD_LABELS = {
    "employee_id": "Employee ID",
    "name": "Name",
    "email": "Email",
    "phone": "Phone",
    "aadhaar": "Aadhaar",
    "date_of_joining": "Date of Joining",
    "department": "Department",
}
PSEUDO_LABELS = {"duplicate_id": "Duplicate Employee ID", "row_structure": "Malformed row"}
OUTPUT_NAMES = {f: f for f in CANONICAL_FIELDS}
OUTPUT_NAMES["aadhaar"] = "aadhaar_masked"  # raw Aadhaar never leaves the app

# Header aliases, compared after lower-casing and stripping non-alphanumerics.
COLUMN_ALIASES = {
    "employee_id": ["employeeid", "empid", "employeecode", "empcode", "employeeno", "empno",
                    "staffid", "id", "eid"],
    "name": ["name", "fullname", "employeename", "empname", "staffname"],
    "email": ["email", "emailid", "emailaddress", "mail", "workemail", "officialemail"],
    "phone": ["phone", "phoneno", "phonenumber", "mobile", "mobileno", "mobilenumber",
              "contact", "contactno", "contactnumber", "cell"],
    "aadhaar": ["aadhaar", "aadhar", "aadhaarno", "aadharno", "aadhaarnumber", "aadharnumber",
                "aadhaarid", "uid", "uidai"],
    "date_of_joining": ["dateofjoining", "doj", "joiningdate", "joindate", "dateofjoin",
                        "startdate", "dateofhire", "hiredate"],
    "department": ["department", "dept", "departmentname", "deptname", "division", "team"],
}


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
class CSVParseError(ValueError):
    """Raised with a user-friendly message when a file cannot be used at all."""


@dataclass
class ParsedCSV:
    df: pd.DataFrame
    row_numbers: List[int]  # record number in the file (header = 1) for each df row
    malformed: Dict[int, str]  # df position -> message
    encoding: str
    delimiter: str
    blank_rows_dropped: int


_DELIMS = [",", ";", "\t", "|"]


def _decode(data: bytes) -> Tuple[str, str]:
    for enc, label in (("utf-8-sig", "UTF-8"), ("cp1252", "Windows-1252")):
        try:
            return data.decode(enc), label
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "Latin-1"


def _unique_headers(raw: Sequence[str]) -> List[str]:
    seen: Counter = Counter()
    out = []
    for j, h in enumerate(raw):
        name = clean_text(h) or f"unnamed_{j + 1}"
        seen[name] += 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out


def parse_csv(data: bytes) -> ParsedCSV:
    """Read ANY csv-ish file as strings. Never guesses types, never drops rows silently."""
    if not data or not data.strip():
        raise CSVParseError("The file is empty.")
    text, encoding = _decode(data)
    text = text.replace("\x00", "")
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max(_DELIMS, key=lambda d: first_line.count(d))
    if first_line.count(delimiter) == 0:
        delimiter = ","
    try:
        records = list(
            csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, skipinitialspace=True)
        )
    except csv.Error as exc:
        raise CSVParseError(f"Could not read this file as CSV: {exc}") from exc

    header_idx = next(
        (i for i, r in enumerate(records) if any(clean_text(c) for c in r)), None
    )
    if header_idx is None:
        raise CSVParseError("The file has no content.")
    headers = _unique_headers(records[header_idx])
    ncols = len(headers)

    rows: List[List[str]] = []
    row_numbers: List[int] = []
    malformed: Dict[int, str] = {}
    blanks = 0
    for i in range(header_idx + 1, len(records)):
        rec = records[i]
        if not any(clean_text(c) for c in rec):
            blanks += 1
            continue
        if len(rec) != ncols:
            note = "extra values ignored — unquoted comma?" if len(rec) > ncols else "values missing"
            malformed[len(rows)] = f"Malformed row: {len(rec)} fields but header has {ncols} ({note})"
            rec = (list(rec) + [""] * ncols)[:ncols]
        rows.append(list(rec))
        row_numbers.append(i + 1)
    if not rows:
        raise CSVParseError("The file has a header row but no data rows.")
    df = pd.DataFrame(rows, columns=headers, dtype=str)
    return ParsedCSV(df, row_numbers, malformed, encoding, delimiter, blanks)


# --------------------------------------------------------------------------- #
# Column mapping
# --------------------------------------------------------------------------- #
def _header_key(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", h.lower())


def detect_mapping(headers: Sequence[str]) -> Dict[str, Optional[str]]:
    """Map canonical fields -> actual header (or None). Each header used once."""
    keyed = {h: _header_key(h) for h in headers}
    used: set = set()
    mapping: Dict[str, Optional[str]] = {}
    for fkey in CANONICAL_FIELDS:
        chosen = None
        for alias in COLUMN_ALIASES[fkey]:  # alias order = priority
            chosen = next((h for h, k in keyed.items() if k == alias and h not in used), None)
            if chosen:
                break
        mapping[fkey] = chosen
        if chosen:
            used.add(chosen)
    return mapping


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ValidationConfig:
    required_fields: tuple = CANONICAL_FIELDS
    allowed_departments: tuple = DEFAULT_DEPARTMENTS
    reject_unknown_departments: bool = True
    verify_aadhaar_checksum: bool = True
    max_future_days: int = 90
    include_extra_columns: bool = False
    today: Optional[date] = None


@dataclass
class Summary:
    total: int
    clean: int
    invalid: int
    rows_with_fixes: int
    duplicate_rows: int
    blank_rows_dropped: int
    field_errors: Dict[str, int]
    dept_breakdown: pd.DataFrame
    extra_columns: List[str]

    @property
    def clean_pct(self) -> float:
        return 100.0 * self.clean / self.total if self.total else 0.0


@dataclass
class ValidationResult:
    clean_view: pd.DataFrame  # clean rows + source_row + auto_fixes (UI)
    errors: pd.DataFrame  # error report (export as-is)
    summary: Summary

    @property
    def clean_export(self) -> pd.DataFrame:
        return self.clean_view.drop(columns=["source_row", "auto_fixes"])


def _run_field(fkey: str, raw, cfg: ValidationConfig, today: date) -> FieldResult:
    if fkey == "employee_id":
        return validate_employee_id(raw)
    if fkey == "name":
        return validate_name(raw)
    if fkey == "email":
        return validate_email(raw)
    if fkey == "phone":
        return validate_phone(raw)
    if fkey == "aadhaar":
        return validate_aadhaar(raw, cfg.verify_aadhaar_checksum)
    if fkey == "date_of_joining":
        return validate_date(raw, today=today, max_future_days=cfg.max_future_days)
    return validate_department(
        raw, cfg.allowed_departments or DEFAULT_DEPARTMENTS, cfg.reject_unknown_departments
    )


def validate(
    parsed: ParsedCSV, mapping: Dict[str, Optional[str]], config: ValidationConfig
) -> ValidationResult:
    today = config.today or date.today()
    df = parsed.df
    required = set(config.required_fields)
    mapped_cols = {c for c in mapping.values() if c}
    extra_cols = [c for c in df.columns if c not in mapped_cols]

    recs: List[dict] = []
    for pos, row in enumerate(df.to_dict("records")):
        issues: List[Tuple[str, str]] = []
        notes: List[str] = []
        out: Dict[str, str] = {}
        orig: Dict[str, str] = {}
        dept_label = "(Missing)"
        valid_id_key: Optional[str] = None

        for fkey in CANONICAL_FIELDS:
            col = mapping.get(fkey)
            out[fkey] = ""
            orig[fkey] = ""
            if col is None:
                if fkey in required:
                    issues.append((fkey, f"Required column '{FIELD_LABELS[fkey]}' not found in file"))
                continue
            raw = row.get(col, "")
            orig[fkey] = mask_aadhaar(raw) if fkey == "aadhaar" else clean_text(raw)
            if is_missing(raw) and fkey not in required:
                continue
            res = _run_field(fkey, raw, config, today)
            notes.extend(res.notes)
            if res.ok:
                out[fkey] = mask_aadhaar(res.value) if fkey == "aadhaar" else res.value
                if fkey == "employee_id":
                    valid_id_key = id_key(res.value)
                if fkey == "department":
                    dept_label = res.value
            else:
                issues.append((fkey, res.error))
                if fkey == "department" and not is_missing(raw):
                    dept_label = "(Unrecognized)"

        if pos in parsed.malformed:
            issues.append(("row_structure", parsed.malformed[pos]))

        extras = {}
        if config.include_extra_columns:
            extras = {
                f"extra_{c}": mask_aadhaar_like_cell(clean_text(row.get(c, ""))) for c in extra_cols
            }
        recs.append(
            dict(
                source_row=parsed.row_numbers[pos],
                out=out,
                orig=orig,
                issues=issues,
                notes=notes,
                dept_label=dept_label,
                id_key=valid_id_key,
                extras=extras,
            )
        )

    # Duplicate IDs: flag EVERY row that shares an ID (we cannot know which is right).
    groups: Dict[str, List[int]] = defaultdict(list)
    for idx, r in enumerate(recs):
        if r["id_key"]:
            groups[r["id_key"]].append(idx)
    for idxs in groups.values():
        if len(idxs) > 1:
            for idx in idxs:
                others = [recs[j]["source_row"] for j in idxs if j != idx]
                shown = ", ".join(map(str, others[:5])) + (" …" if len(others) > 5 else "")
                recs[idx]["issues"].append(
                    ("duplicate_id", f"Duplicate Employee ID — also on row(s) {shown}")
                )

    return _build_result(recs, config, parsed.blank_rows_dropped, extra_cols)


def _label(key: str) -> str:
    return FIELD_LABELS.get(key) or PSEUDO_LABELS[key]


def _build_result(
    recs: List[dict], config: ValidationConfig, blanks: int, extra_cols: List[str]
) -> ValidationResult:
    clean_rows, error_rows = [], []
    field_errors: Counter = Counter()
    dept_counts: Counter = Counter()
    duplicate_rows = rows_with_fixes = 0

    for r in recs:
        fixes = " | ".join(dict.fromkeys(r["notes"]))
        if fixes:
            rows_with_fixes += 1
        failed_keys = list(dict.fromkeys(k for k, _ in r["issues"]))
        dept_counts[(r["dept_label"], "Has errors" if failed_keys else "Clean")] += 1
        if failed_keys:
            for k in failed_keys:
                field_errors[_label(k)] += 1
            duplicate_rows += "duplicate_id" in failed_keys
            o = r["orig"]
            error_rows.append(
                {
                    "source_row": r["source_row"],
                    "employee_id": o["employee_id"],
                    "name": o["name"],
                    "failed_fields": ", ".join(_label(k) for k in failed_keys),
                    "error_count": len(r["issues"]),
                    "reasons": " | ".join(msg for _, msg in r["issues"]),
                    "email": o["email"],
                    "phone": o["phone"],
                    "aadhaar_masked": o["aadhaar"],
                    "date_of_joining": o["date_of_joining"],
                    "department": o["department"],
                    **r["extras"],
                }
            )
        else:
            clean_rows.append(
                {
                    "source_row": r["source_row"],
                    **{OUTPUT_NAMES[f]: r["out"][f] for f in CANONICAL_FIELDS},
                    **r["extras"],
                    "auto_fixes": fixes,
                }
            )

    extra_names = [f"extra_{c}" for c in extra_cols] if config.include_extra_columns else []
    clean_cols = (
        ["source_row"] + [OUTPUT_NAMES[f] for f in CANONICAL_FIELDS] + extra_names + ["auto_fixes"]
    )
    error_cols = [
        "source_row", "employee_id", "name", "failed_fields", "error_count", "reasons",
        "email", "phone", "aadhaar_masked", "date_of_joining", "department",
    ] + extra_names

    labels = sorted(
        {k[0] for k in dept_counts},
        key=lambda l: (-(dept_counts[(l, "Clean")] + dept_counts[(l, "Has errors")]), l),
    )
    dept_df = pd.DataFrame(
        {
            "Clean": [dept_counts[(l, "Clean")] for l in labels],
            "Has errors": [dept_counts[(l, "Has errors")] for l in labels],
        },
        index=pd.Index(labels, name="Department"),
    )
    summary = Summary(
        total=len(recs),
        clean=len(clean_rows),
        invalid=len(error_rows),
        rows_with_fixes=rows_with_fixes,
        duplicate_rows=duplicate_rows,
        blank_rows_dropped=blanks,
        field_errors=dict(field_errors.most_common()),
        dept_breakdown=dept_df,
        extra_columns=extra_cols,
    )
    return ValidationResult(
        clean_view=pd.DataFrame(clean_rows, columns=clean_cols),
        errors=pd.DataFrame(error_rows, columns=error_cols),
        summary=summary,
    )


# --------------------------------------------------------------------------- #
# Masked views & safe export
# --------------------------------------------------------------------------- #
def masked_preview(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> pd.DataFrame:
    """Raw upload for display: mapped Aadhaar column fully masked, and any other
    cell that is a bare 12-digit number is masked too."""
    out = df.copy()
    aadhaar_col = mapping.get("aadhaar")
    for col in out.columns:
        out[col] = out[col].map(mask_aadhaar if col == aadhaar_col else mask_aadhaar_like_cell)
    return out


def _neutralize(value):
    """Stop spreadsheet formula injection (=, @, +cmd, -cmd) in exported text."""
    if not isinstance(value, str) or not value:
        return value
    first = value[0]
    if first in "=@\t\r" or (first in "+-" and not re.fullmatch(r"[+\-]?[\d\s().\-]+", value)):
        return "'" + value
    return value


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with BOM so Excel renders non-ASCII names correctly."""
    safe = df.copy()
    for col in safe.columns:
        safe[col] = safe[col].map(_neutralize)
    return safe.to_csv(index=False).encode("utf-8-sig")
