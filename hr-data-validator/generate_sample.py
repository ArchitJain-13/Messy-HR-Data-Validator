"""Builds data/sample_messy_hr.csv — a self-created, realistic messy HR file.

Every row carries an ``ok`` flag (should it pass validation?). The test-suite
re-validates the generated file and asserts the app agrees with each flag, so
the sample doubles as an executable specification.

    python generate_sample.py
"""
from __future__ import annotations

import csv
from pathlib import Path

from validators import verhoeff_check_digit

HEADER = ["Emp ID", "Full Name", "Email Address", "Mobile No.", "Aadhaar No",
          "Joining Date", "Dept", "Office Location"]


def A(prefix11: str) -> str:
    """Valid 12-digit Aadhaar-format number (Verhoeff check digit appended)."""
    return prefix11 + str(verhoeff_check_digit(prefix11))


def uid(n: int) -> str:
    return A(f"{20_000_000_000 + n * 7919:011d}")


def spaced(a: str) -> str:
    return f"{a[:4]} {a[4:8]} {a[8:]}"


def dashed(a: str) -> str:
    return f"{a[:4]}-{a[4:8]}-{a[8:]}"


def row(ok, *cells):
    return {"ok": ok, "cells": list(cells)}


BLANK = {"ok": None, "cells": [""] * 8}  # entirely empty line -> dropped, not counted

ROWS = [
    # ---------------- should PASS (some with auto-fixes) ----------------
    row(True, "E1001", "Aarav Mehta", "aarav.mehta@acme.in", "9876543210", spaced(uid(1)), "2022-04-18", "Engineering", "Indore"),
    row(True, "E1002", "Priya Nair", "priya.nair@acme.in", "+91 98765 43211", uid(2), "05/07/2021", "Human Resources", "Mumbai"),
    row(True, "E1003", "Rohan D'Souza", "rohan.dsouza@acme.in", "098765-43212", dashed(uid(3)), "18-Mar-2020", "Finance", "Pune"),
    row(True, "E1004", "Ananya Iyer", "Ananya.Iyer@ACME.IN", "8123456789", uid(4), "March 3, 2023", "Sales", "Delhi"),
    row(True, "E1005", "मोहन लाल", "mohan.lal@acme.in", "7012345678", uid(5), "2019-11-25", "Operations", "Indore"),
    row(True, "E1006", "Dr. A. P. J. Kalam", "apj.kalam@acme.in", "9400011122", uid(6), "25.01.2018", "Marketing", "Bengaluru"),
    row(True, "E1007", "Sara Khan", "sara.khan@acme.in", "6123456780", uid(7), "12/25/2023", "IT", "Hyderabad"),
    row(True, "E1008", "Vivek Rao", "vivek.rao@acme.in", "9988776655", uid(8), "2024-02-29", "Legal", "Pune"),
    row(True, "E1009", "Meera Joshi", "meera.joshi@acme.in", "9123456780", uid(9), "01 Jan 2021", "Customer Support", "Indore"),
    row(True, "E1010", "Kabir Singh", "kabir.singh@acme.in", "7777788888", uid(10), "2026-12-20", "Product", "Delhi"),
    row(True, "E1011", "Isha Gupta", "isha.gupta@acme.in", "8899001122", uid(11), "15/08/22", "Design", "Mumbai"),
    row(True, "E1012", "Nikhil Verma", "nikhil.verma@acme.in", "9012345678", uid(12), "44927", "Administration", "Indore"),
    row(True, "E1013", "Tanvi Shah", "tanvi.shah@acme.in", "9811122233", uid(13), "2021-09-01", "enginering", "Pune"),
    row(True, "E1014", "Rahul Bose", "rahul.bose@acme.in", "9822233344", uid(14), "2020-01-13", "HR", "Delhi"),
    row(True, "E1015", "Neha Pillai", "neha.pillai@acme.in", "9833344455", uid(15), "2022-06-06", "  sales ", "Mumbai"),
    row(True, "E1016", "Arjun Reddy", "arjun.reddy@acme.in", "9844455566", uid(16), "2019-03-11", "Finance & Accounts", "Hyderabad"),
    row(True, "E1017", "Ritu Das", "ritu.das@gmial.com", "9855566677", uid(17), "2023-08-21", "Marketing", "Indore"),  # domain-typo WARNING only
    row(True, "E1018", "Farhan Ali", "farhan.ali@acme.in", "9866677788", uid(18), "03/04/2023", "Operations", "Pune"),  # ambiguous date WARNING only
    BLANK,
    # ---------------- bad EMAIL ----------------
    row(False, "E1020", "Rahul Sharma", "rahul.sharma@@gmail.com", "9877711122", uid(20), "2022-02-14", "Engineering", "Indore"),
    row(False, "E1021", "Priya Menon", "priya.menon.acme.in", "9877711123", uid(21), "2022-02-15", "Finance", "Pune"),
    row(False, "E1022", "Amit Patel", "amit.patel@", "9877711124", uid(22), "2022-02-16", "Sales", "Delhi"),
    row(False, "E1023", "Sneha Kapoor", "sneha kapoor@gmail.com", "9877711125", uid(23), "2022-02-17", "IT", "Mumbai"),
    row(False, "E1024", "Vikram Rao", "vikram.rao@gmail", "9877711126", uid(24), "2022-02-18", "Legal", "Pune"),
    # ---------------- bad PHONE ----------------
    row(False, "E1030", "Deepa Nambiar", "deepa.n@acme.in", "987654321", uid(30), "2021-05-03", "Design", "Indore"),
    row(False, "E1031", "Sameer Joshi", "sameer.j@acme.in", "98765432101", uid(31), "2021-05-04", "Design", "Indore"),
    row(False, "E1032", "Lata Menon", "lata.m@acme.in", "5876543210", uid(32), "2021-05-05", "Design", "Indore"),
    row(False, "E1033", "Zoya Sheikh", "zoya.s@acme.in", "98765abc10", uid(33), "2021-05-06", "Design", "Indore"),
    row(False, "E1034", "Harsh Vora", "harsh.v@acme.in", "9.87654E+09", uid(34), "2021-05-07", "Design", "Indore"),
    row(False, "E1035", "Pooja Jain", "pooja.j@acme.in", "9999999999", uid(35), "2021-05-08", "Design", "Indore"),
    row(False, "E1036", "Chris Dsilva", "chris.d@acme.in", "+1 415 555 0132", uid(36), "2021-05-09", "Design", "Indore"),
    # ---------------- bad AADHAAR ----------------
    row(False, "E1040", "Manish Tiwari", "manish.t@acme.in", "9811100001", "23456789012", "2020-07-01", "Operations", "Pune"),
    row(False, "E1041", "Kiran Bedi", "kiran.b@acme.in", "9811100002", "2345678901234", "2020-07-02", "Operations", "Pune"),
    row(False, "E1042", "Uday Kiran", "uday.k@acme.in", "9811100003", "ABCD EFGH IJKL", "2020-07-03", "Operations", "Pune"),
    row(False, "E1043", "Jaya Prada", "jaya.p@acme.in", "9811100004", "012345678901", "2020-07-04", "Operations", "Pune"),
    row(False, "E1044", "Om Prakash", "om.p@acme.in", "9811100005", uid(44)[:-1] + str((int(uid(44)[-1]) + 1) % 10), "2020-07-05", "Operations", "Pune"),  # checksum typo
    row(False, "E1045", "Gita Rao", "gita.r@acme.in", "9811100006", "2.34568E+11", "2020-07-06", "Operations", "Pune"),
    row(False, "E1046", "Sunil Das", "sunil.d@acme.in", "9811100007", "", "2020-07-07", "Operations", "Pune"),
    row(False, "E1047", "Nisha Roy", "nisha.r@acme.in", "9811100008", "222222222222", "2020-07-08", "Operations", "Pune"),
    # ---------------- bad DATE ----------------
    row(False, "E1050", "Varun Dhawan", "varun.d@acme.in", "9822200001", uid(50), "31/02/2023", "Product", "Delhi"),
    row(False, "E1051", "Alia Bhatt", "alia.b@acme.in", "9822200002", uid(51), "2023-13-45", "Product", "Delhi"),
    row(False, "E1052", "Ranbir Kapoor", "ranbir.k@acme.in", "9822200003", uid(52), "next monday", "Product", "Delhi"),
    row(False, "E1053", "Kriti Sanon", "kriti.s@acme.in", "9822200004", uid(53), "", "Product", "Delhi"),
    row(False, "E1054", "Tiger Shroff", "tiger.s@acme.in", "9822200005", uid(54), "2030-01-15", "Product", "Delhi"),
    row(False, "E1055", "Anil Kapoor", "anil.k@acme.in", "9822200006", uid(55), "1975-01-01", "Product", "Delhi"),
    # ---------------- bad DEPARTMENT ----------------
    row(False, "E1060", "Rekha Sen", "rekha.s@acme.in", "9833300001", uid(60), "2021-11-11", "", "Indore"),
    row(False, "E1061", "Jaideep Ahlawat", "jaideep.a@acme.in", "9833300002", uid(61), "2021-11-12", "Underwater Basket Weaving", "Indore"),
    row(False, "E1062", "Shefali Shah", "shefali.s@acme.in", "9833300003", uid(62), "2021-11-13", "N/A", "Indore"),
    # ---------------- bad NAME ----------------
    row(False, "E1070", "R@hul 123", "rahul.x@acme.in", "9844400001", uid(70), "2022-03-03", "Sales", "Pune"),
    row(False, "E1071", "", "noname@acme.in", "9844400002", uid(71), "2022-03-04", "Sales", "Pune"),
    row(False, "E1072", "X", "x.single@acme.in", "9844400003", uid(72), "2022-03-05", "Sales", "Pune"),
    # ---------------- DUPLICATE / MISSING IDs ----------------
    row(False, "E1080", "Karan Malhotra", "karan.m@acme.in", "9855500001", uid(80), "2022-08-01", "Engineering", "Indore"),
    row(False, "E1080", "Divya Reddy", "divya.r@acme.in", "9855500002", uid(81), "2022-08-02", "Engineering", "Indore"),
    row(False, "E1081", "Anil Kumar", "anil.kumar@acme.in", "9855500003", uid(82), "2022-08-03", "Finance", "Delhi"),
    row(False, "e1081", "Anita Kumari", "anita.k@acme.in", "9855500004", uid(83), "2022-08-04", "Finance", "Delhi"),
    row(False, "", "Ghost Employee", "ghost@acme.in", "9855500005", uid(84), "2022-08-05", "Finance", "Delhi"),
    # ---------------- EVERYTHING broken ----------------
    row(False, "E1090", "", "not-an-email", "123", "1234", "yesterday", "", "Pune"),
    # ---------------- STRUCTURE ----------------
    row(False, "E1095", "Extra Comma", "extra.comma@acme.in", "9866600001", uid(95), "2022-09-01", "Sales", "Pune", "stray value"),  # 9 fields
    row(False, "E1096", "Short Row", "short.row@acme.in", "9866600002", uid(96)),  # 5 fields
]

# A block of ordinary clean rows so the dashboard is not 100% disasters.
_NAMES = ["Aditi Rao", "Bhavesh Patel", "Charu Mehra", "Dev Malik", "Esha Kulkarni",
          "Faisal Khan", "Gauri Naik", "Hemant Soni", "Indu Sharma", "Jatin Arora"]
_DEPTS = ["Engineering", "Sales", "Finance", "Operations", "Marketing"]
for i, nm in enumerate(_NAMES):
    ROWS.append(row(True, f"E11{i:02d}", nm, nm.lower().replace(" ", ".") + "@acme.in",
                    f"98{i}0000{i:03d}"[:10].ljust(10, "1"), uid(100 + i),
                    f"202{i % 5}-0{(i % 9) + 1}-1{i % 9}", _DEPTS[i % 5], "Indore"))


def write(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for r in ROWS:
            w.writerow(r["cells"])


if __name__ == "__main__":
    out = Path(__file__).parent / "data" / "sample_messy_hr.csv"
    out.parent.mkdir(exist_ok=True)
    write(out)
    print(f"Wrote {out} ({len(ROWS)} lines incl. 1 blank)")
