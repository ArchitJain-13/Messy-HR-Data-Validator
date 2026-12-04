from datetime import date

import pytest

from validators import (
    mask_aadhaar, mask_aadhaar_like_cell, validate_aadhaar, validate_date, validate_department,
    validate_email, validate_employee_id, validate_name, validate_phone, verhoeff_check_digit,
    verhoeff_valid,
)

TODAY = date(2026, 12, 4)


def make_aadhaar(prefix="23456789012"):
    return prefix + str(verhoeff_check_digit(prefix))


def test_verhoeff_known_vectors():
    assert verhoeff_check_digit("236") == 3          # textbook example
    assert verhoeff_valid("2363") and not verhoeff_valid("2364")
    assert verhoeff_check_digit("12345") == 1
    assert verhoeff_valid(make_aadhaar())


# ------------------------------- email ------------------------------------ #
@pytest.mark.parametrize("v", ["a@b.com", "first.last+tag@sub.example.co.in", "A@B.IN"])
def test_email_ok(v):
    assert validate_email(v).ok


@pytest.mark.parametrize("v,frag", [
    ("", "missing"), ("nan", "missing"), ("plain.text", "'@'"), ("a@@b.com", "more than one"),
    ("a@", "after"), ("@b.com", "before"), ("a b@c.com", "spaces"), ("a@b", "no '.'"),
    ("a..b@c.com", "dots"), (".a@c.com", "dots"), ("a@b.c", "invalid"), ("a@-b.com", "invalid"),
])
def test_email_bad(v, frag):
    r = validate_email(v)
    assert not r.ok and frag in r.error


def test_email_lowercased_and_typo_warning():
    r = validate_email("Bob@GMIAL.com")
    assert r.ok and r.value == "bob@gmial.com" and "gmail.com" in r.notes[0]


# ------------------------------- phone ------------------------------------ #
@pytest.mark.parametrize("v,expected", [
    ("9876543210", "9876543210"), ("+91 98765 43210", "9876543210"),
    ("91-9876543210", "9876543210"), ("09876543210", "9876543210"),
    ("098765-43210", "9876543210"), ("9876543210.0", "9876543210"),
])
def test_phone_ok(v, expected):
    r = validate_phone(v)
    assert r.ok and r.value == expected


@pytest.mark.parametrize("v,frag", [
    ("", "missing"), ("987654321", "found 9"), ("98765432101", "found 11"),
    ("5876543210", "start with"), ("98765abc10", "letters"), ("9.87654E+09", "scientific"),
    ("9999999999", "repeated"), ("+1 415 555 0132", "found 11"),
])
def test_phone_bad(v, frag):
    r = validate_phone(v)
    assert not r.ok and frag in r.error


# ------------------------------ aadhaar ----------------------------------- #
def test_aadhaar_valid_formats():
    a = make_aadhaar()
    for v in (a, f"{a[:4]} {a[4:8]} {a[8:]}", f"{a[:4]}-{a[4:8]}-{a[8:]}", a + ".0"):
        r = validate_aadhaar(v)
        assert r.ok and r.value == a


@pytest.mark.parametrize("v,frag", [
    ("", "missing"), ("12345", "found 5"), ("2345678901234", "found 13"),
    ("ABCD EFGH IJKL", "only digits"), ("012345678901", "start with"),
    ("222222222222", "repeated"), ("2.34568E+11", "scientific"),
])
def test_aadhaar_bad(v, frag):
    r = validate_aadhaar(v)
    assert not r.ok and frag in r.error


def test_aadhaar_checksum_toggle():
    a = make_aadhaar()
    bad = a[:-1] + str((int(a[-1]) + 1) % 10)
    assert not validate_aadhaar(bad).ok
    assert validate_aadhaar(bad, verify_checksum=False).ok


def test_aadhaar_errors_never_leak_digits():
    a = make_aadhaar()
    bad = a[:-1] + str((int(a[-1]) + 1) % 10)
    for v in (bad, a[:-1], a + "9"):
        assert a[:6] not in (validate_aadhaar(v).error or "")


@pytest.mark.parametrize("v,expected", [
    ("234567890123", "XXXX-XXXX-0123"), ("2345 6789 0123", "XXXX-XXXX-0123"),
    ("2345-6789-0123", "XXXX-XXXX-0123"), ("234567890123.0", "XXXX-XXXX-0123"),
    ("12345", "XXXX-XXXX-2345"), ("12", "XXXX-XXXX-XXXX"), ("abc", "XXXX-XXXX-XXXX"),
    ("2.34568E+11", "XXXX-XXXX-XXXX"), ("", ""), ("nan", ""),
])
def test_mask_aadhaar(v, expected):
    assert mask_aadhaar(v) == expected


def test_mask_like_cell():
    assert mask_aadhaar_like_cell("2345 6789 0123") == "XXXX-XXXX-0123"
    assert mask_aadhaar_like_cell("234567890123") == "XXXX-XXXX-0123"
    assert mask_aadhaar_like_cell("Call 234567890123 now") == "Call 234567890123 now"
    assert mask_aadhaar_like_cell("hello") == "hello"


# -------------------------------- date ------------------------------------ #
@pytest.mark.parametrize("v,iso", [
    ("2024-01-31", "2024-01-31"), ("31/01/2024", "2024-01-31"), ("31-01-2024", "2024-01-31"),
    ("31.01.2024", "2024-01-31"), ("2024/01/31", "2024-01-31"), ("18-Mar-2020", "2020-03-18"),
    ("18 March 2020", "2020-03-18"), ("March 3, 2023", "2023-03-03"), ("Sept 5 2022", "2022-09-05"),
    ("3rd Jan 2021", "2021-01-03"), ("12/25/2023", "2023-12-25"), ("15/08/22", "2022-08-15"),
    ("44927", "2023-01-01"), ("2024-02-29", "2024-02-29"), ("1/2/2023", "2023-02-01"),
])
def test_date_ok(v, iso):
    r = validate_date(v, today=TODAY)
    assert r.ok and r.value == iso, r.error


def test_date_notes():
    assert any("Ambiguous" in n for n in validate_date("03/04/2023", today=TODAY).notes)
    assert not validate_date("05/05/2023", today=TODAY).notes
    assert any("MM/DD" in n for n in validate_date("12/25/2023", today=TODAY).notes)
    assert any("upcoming" in n for n in validate_date("2026-12-20", today=TODAY).notes)


@pytest.mark.parametrize("v,frag", [
    ("", "missing"), ("31/02/2023", "real calendar"), ("2023-02-30", "real calendar"),
    ("2023-13-45", "real calendar"), ("2023-02-29", "real calendar"), ("next monday", "recognised format"),
    ("45/45/2023", "real calendar"), ("1975-01-01", "before 1980"), ("2030-01-15", "in the future"),
    ("12 Foo 2020", "month name"),
])
def test_date_bad(v, frag):
    r = validate_date(v, today=TODAY)
    assert not r.ok and frag in r.error


def test_date_future_window_configurable():
    assert validate_date("2027-06-01", today=TODAY, max_future_days=365).ok
    assert not validate_date("2027-06-01", today=TODAY, max_future_days=30).ok


# ------------------------------ department -------------------------------- #
@pytest.mark.parametrize("v,expected", [
    ("Engineering", "Engineering"), ("  sales ", "Sales"), ("HR", "Human Resources"),
    ("human-resources", "Human Resources"), ("enginering", "Engineering"),
    ("Finance & Accounts", "Finance"), ("I.T.", "IT"), ("admin", "Administration"),
])
def test_department_ok(v, expected):
    r = validate_department(v)
    assert r.ok and r.value == expected


def test_department_bad_and_lenient():
    assert "missing" in validate_department("").error
    assert "missing" in validate_department("N/A").error
    assert "Unknown department" in validate_department("Underwater Basket Weaving").error
    r = validate_department("Underwater Basket Weaving", reject_unknown=False)
    assert r.ok and r.notes


def test_department_custom_list_synonyms_both_ways():
    assert validate_department("Human Resources", allowed=["HR", "Tech"]).value == "HR"


# --------------------------- name / employee id --------------------------- #
@pytest.mark.parametrize("v", ["Aarav Mehta", "Rohan D'Souza", "Dr. A. P. J. Kalam", "मोहन लाल", "Anne-Marie"])
def test_name_ok(v):
    assert validate_name(v).ok


@pytest.mark.parametrize("v,frag", [("", "missing"), ("X", "between 2"), ("R@hul 123", "invalid characters"), ("..", "two letters")])
def test_name_bad(v, frag):
    r = validate_name(v)
    assert not r.ok and frag in r.error


def test_employee_id():
    assert validate_employee_id("E1001").ok
    assert validate_employee_id("1001.0").value == "1001"
    assert not validate_employee_id("").ok
    assert not validate_employee_id("E 10 01").ok
