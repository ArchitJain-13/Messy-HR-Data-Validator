import re
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import generate_sample
from pipeline import (
    CSVParseError, ValidationConfig, detect_mapping, masked_preview, parse_csv, to_csv_bytes, validate,
)
from validators import verhoeff_check_digit

TODAY = date(2026, 12, 4)
CFG = ValidationConfig(today=TODAY)
TWELVE_DIGITS = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")


def run(csv_text: str, cfg: ValidationConfig = CFG):
    p = parse_csv(csv_text.encode("utf-8"))
    return p, validate(p, detect_mapping(list(p.df.columns)), cfg)


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("s") / "sample.csv"
    generate_sample.write(path)
    p = parse_csv(path.read_bytes())
    return p, validate(p, detect_mapping(list(p.df.columns)), CFG)


def test_committed_sample_matches_generator(tmp_path):
    fresh = tmp_path / "x.csv"
    generate_sample.write(fresh)
    committed = Path(__file__).parent.parent / "data" / "sample_messy_hr.csv"
    assert committed.read_bytes() == fresh.read_bytes(), "run `python generate_sample.py`"


def test_sample_header_fully_auto_mapped(sample):
    p, _ = sample
    assert all(v is not None for v in detect_mapping(list(p.df.columns)).values())


def test_sample_every_row_matches_its_expected_outcome(sample):
    """Sample file = executable spec: validator verdict must equal each row's `ok` flag."""
    _, res = sample
    clean_rows = set(res.clean_view["source_row"])
    error_rows = set(res.errors["source_row"])
    assert not clean_rows & error_rows
    for line_no, r in enumerate(generate_sample.ROWS, start=2):  # header is row 1
        if r["ok"] is None:
            assert line_no not in clean_rows | error_rows
        elif r["ok"]:
            why = res.errors[res.errors.source_row == line_no].reasons.tolist()
            assert line_no in clean_rows, (r["cells"], why)
        else:
            assert line_no in error_rows, r["cells"]


def test_sample_summary_numbers(sample):
    _, res = sample
    s = res.summary
    assert s.blank_rows_dropped == 1
    assert s.total == s.clean + s.invalid == len(generate_sample.ROWS) - 1
    assert s.duplicate_rows == 4
    assert s.field_errors["Duplicate Employee ID"] == 4
    assert s.field_errors["Malformed row"] == 2
    assert s.rows_with_fixes > 10
    assert s.dept_breakdown.sum().sum() == s.total


def test_sample_reasons_are_specific(sample):
    _, res = sample
    reasons = " || ".join(res.errors["reasons"])
    for frag in ("more than one '@'", "found 9", "scientific notation", "Verhoeff", "real calendar date",
                 "Unknown department", "Duplicate Employee ID", "Malformed row", "Name is missing"):
        assert frag in reasons, frag


def test_no_raw_aadhaar_anywhere_in_exports(sample):
    _, res = sample
    for df in (res.clean_export, res.errors, res.clean_view):
        blob = to_csv_bytes(df).decode("utf-8")
        assert not TWELVE_DIGITS.search(blob), "raw 12-digit number leaked into export"
    assert res.clean_export["aadhaar_masked"].str.fullmatch(r"XXXX-XXXX-\d{4}").all()
    assert "aadhaar" not in res.clean_export.columns


def test_masked_preview_hides_every_aadhaar(sample):
    p, _ = sample
    prev = masked_preview(p.df, detect_mapping(list(p.df.columns)))
    assert not TWELVE_DIGITS.search(prev.to_csv())


def test_clean_export_schema(sample):
    _, res = sample
    assert list(res.clean_export.columns) == [
        "employee_id", "name", "email", "phone", "aadhaar_masked", "date_of_joining", "department"]
    assert res.clean_export["date_of_joining"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()
    assert res.clean_export["phone"].str.fullmatch(r"[6-9]\d{9}").all()


# ------------------------- robustness / edge cases ------------------------ #
def a(n=1):
    p = f"{20_000_000_000 + n * 7919:011d}"
    return p + str(verhoeff_check_digit(p))


def test_empty_and_headeronly_files():
    for blob in (b"", b"   \n\n", b"\xef\xbb\xbf"):
        with pytest.raises(CSVParseError):
            parse_csv(blob)
    with pytest.raises(CSVParseError):
        parse_csv(b"a,b,c\n")


def test_missing_required_column_flags_rows_without_crashing():
    _, res = run("Emp ID,Full Name\nE1,Ann Lee\nE2,Bob Ray\n")
    assert res.summary.clean == 0 and res.summary.invalid == 2
    assert "Required column 'Email' not found" in res.errors.iloc[0]["reasons"]


def test_optional_fields_may_be_absent_or_empty():
    cfg = ValidationConfig(today=TODAY, required_fields=("employee_id", "name", "email"))
    _, res = run("id,name,email,phone\nE1,Ann Lee,ann@x.com,\nE2,Bob Ray,bob@x.com,12345\n", cfg)
    assert res.summary.clean == 1 and res.summary.invalid == 1  # bad optional value still rejected
    assert "Phone" in res.errors.iloc[0]["failed_fields"]


def test_unexpected_columns_dropped_by_default_and_masked_when_included():
    text = ("Emp ID,Name,Email,Mobile,Aadhaar,DOJ,Dept,Emergency UID,Salary\n"
            f"E1,Ann Lee,ann@x.com,9876543210,{a()},2022-01-01,Sales,{a(2)},500\n")
    _, res = run(text)
    assert "extra_Emergency UID" not in res.clean_export.columns
    _, res2 = run(text, ValidationConfig(today=TODAY, include_extra_columns=True))
    assert res2.clean_export["extra_Emergency UID"].iloc[0].startswith("XXXX-XXXX-")
    assert res2.clean_export["extra_Salary"].iloc[0] == "500"


def test_semicolon_tab_pipe_bom_and_cp1252():
    base = ("Emp ID{d}Name{d}Email{d}Mobile{d}Aadhaar{d}DOJ{d}Dept\n"
            "E1{d}José Núñez{d}j@x.com{d}9876543210{d}" + a() + "{d}2022-01-01{d}Sales\n")
    for d in (";", "\t", "|"):
        p = parse_csv(("\ufeff" + base.format(d=d)).encode("utf-8"))
        assert p.delimiter == d and len(p.df.columns) == 7
    p = parse_csv(base.format(d=",").encode("cp1252"))
    assert p.encoding == "Windows-1252" and p.df.iloc[0, 1] == "José Núñez"


def test_header_quirks_duplicate_blank_and_alias_detection():
    p = parse_csv(b"Name,Name,,Email\nA,B,C,d@x.com\n")
    assert list(p.df.columns) == ["Name", "Name (2)", "unnamed_3", "Email"]
    m = detect_mapping(["ID", "Employee Name", "E-mail ID", "Mobile No.", "Aadhar", "D.O.J", "Department"])
    assert m == {"employee_id": "ID", "name": "Employee Name", "email": "E-mail ID", "phone": "Mobile No.",
                 "aadhaar": "Aadhar", "date_of_joining": "D.O.J", "department": "Department"}


def test_duplicates_are_case_insensitive_and_list_other_rows():
    rows = "\n".join(f"{i},Ann {c},a{c}@x.com,9876543210,{a(k)},2022-01-01,Sales"
                     for k, (i, c) in enumerate([("E1", "A"), ("e1", "B"), ("E2", "C")], 1))
    _, res = run("Emp ID,Name,Email,Mobile,Aadhaar,DOJ,Dept\n" + rows + "\n")
    assert res.summary.duplicate_rows == 2 and res.summary.clean == 1
    assert "row(s) 3" in res.errors.iloc[0]["reasons"] and "row(s) 2" in res.errors.iloc[1]["reasons"]


def test_formula_injection_neutralised_but_phones_untouched():
    df = pd.DataFrame({"x": ["=SUM(A1)", "@cmd", "+cmd|calc", "-2+3", "+91 98765 43210", "-5", "ok"]})
    out = to_csv_bytes(df).decode("utf-8-sig").splitlines()[1:]
    assert out[0].startswith("'=") and out[1].startswith("'@") and out[2].startswith("'+")
    assert "'-2+3" in out[3]
    assert out[4] == "+91 98765 43210" and out[5] == "-5" and out[6] == "ok"


def test_ragged_rows_flagged_not_shifted():
    cfg = ValidationConfig(today=TODAY, required_fields=("employee_id", "name", "email"))
    _, res = run("id,name,email\nE1,Ann Lee,a@x.com,EXTRA\nE2,Bob\n", cfg)
    assert res.summary.clean == 0
    assert res.errors["failed_fields"].str.contains("Malformed row").all()


def test_large_file_is_fast():
    import time
    body = "\n".join(f"E{i},Ann {i},a{i}@x.com,9876543210,{a(i % 500)},2022-01-01,Sales" for i in range(20000))
    t = time.time()
    _, res = run("Emp ID,Name,Email,Mobile,Aadhaar,DOJ,Dept\n" + body + "\n")
    assert res.summary.total == 20000 and time.time() - t < 20
