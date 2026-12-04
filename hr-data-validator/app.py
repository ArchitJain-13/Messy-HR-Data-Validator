"""Streamlit UI — Messy HR Data Validator & Health Dashboard.

Run:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from pipeline import (
    CANONICAL_FIELDS,
    FIELD_LABELS,
    CSVParseError,
    ValidationConfig,
    detect_mapping,
    masked_preview,
    parse_csv,
    to_csv_bytes,
    validate,
)
from validators import DEFAULT_DEPARTMENTS

SAMPLE_PATH = Path(__file__).parent / "data" / "sample_messy_hr.csv"
NOT_IN_FILE = "— not in file —"

st.set_page_config(page_title="HR Data Validator", page_icon="🧹", layout="wide")


def show_df(df: pd.DataFrame) -> None:
    """st.dataframe across Streamlit versions (width API changed in 1.4x/1.5x)."""
    try:
        st.dataframe(df, width="stretch", hide_index=True)
    except Exception:  # older Streamlit
        st.dataframe(df, use_container_width=True, hide_index=True)


@st.cache_data(show_spinner=False)
def cached_parse(data: bytes):
    return parse_csv(data)


@st.cache_data(show_spinner="Validating…")
def cached_validate(_parsed, sig: str, mapping_items: tuple, config: ValidationConfig):
    return validate(_parsed, dict(mapping_items), config)


# --------------------------------------------------------------------------- #
# Sidebar: validation settings
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("Validation settings")
    required = st.multiselect(
        "Required fields",
        options=list(CANONICAL_FIELDS),
        default=list(CANONICAL_FIELDS),
        format_func=FIELD_LABELS.get,
        help="Optional fields may be empty or absent — but if a value is present it must still be valid.",
    )
    dept_text = st.text_area(
        "Allowed departments (one per line)", "\n".join(DEFAULT_DEPARTMENTS), height=230
    )
    reject_unknown = st.checkbox("Reject departments not in the list", value=True)
    verify_checksum = st.checkbox(
        "Verify Aadhaar checksum (Verhoeff)",
        value=True,
        help="Real Aadhaar numbers carry a check digit. Turn off if your data contains "
        "random 12-digit test numbers.",
    )
    max_future = st.number_input(
        "Allow joining dates up to N days ahead", min_value=0, max_value=3650, value=90, step=1,
        help="Onboarding sheets legitimately contain upcoming joiners.",
    )
    include_extras = st.checkbox(
        "Include unrecognised columns in exports",
        value=False,
        help="Off by default so unexpected sensitive columns are not passed on. "
        "Any bare 12-digit number in them is masked either way.",
    )

allowed = tuple(dict.fromkeys(l.strip() for l in dept_text.splitlines() if l.strip()))
if not allowed:
    st.sidebar.warning("Department list is empty — using the default list.")
    allowed = DEFAULT_DEPARTMENTS

config = ValidationConfig(
    required_fields=tuple(required),
    allowed_departments=allowed,
    reject_unknown_departments=reject_unknown,
    verify_aadhaar_checksum=verify_checksum,
    max_future_days=int(max_future),
    include_extra_columns=include_extras,
    today=date.today(),
)

# --------------------------------------------------------------------------- #
# Header + input
# --------------------------------------------------------------------------- #
st.title("🧹 Messy HR Data Validator")
st.caption(
    "Upload an onboarding CSV. Every rule is deterministic code with a plain-English reason per row. "
    "Aadhaar numbers are masked everywhere — in this UI and in both exports."
)

col_up, col_sample = st.columns([3, 2])
with col_up:
    uploaded = st.file_uploader("Upload CSV", type=["csv", "tsv", "txt"])
with col_sample:
    st.write("")
    st.write("")
    if st.button("Load Sample Messy CSV", type="primary"):
        st.session_state["use_sample"] = True
    if SAMPLE_PATH.exists():
        st.download_button(
            "Download the sample file", SAMPLE_PATH.read_bytes(), "sample_messy_hr.csv", "text/csv"
        )

if uploaded is not None:
    st.session_state["use_sample"] = False
    data, file_name = uploaded.getvalue(), uploaded.name
elif st.session_state.get("use_sample") and SAMPLE_PATH.exists():
    data, file_name = SAMPLE_PATH.read_bytes(), "sample_messy_hr.csv"
    st.info("Showing the built-in sample (messy on purpose). Upload your own file to replace it.")
else:
    st.info("Upload a CSV, or click **Load Sample Messy CSV** to see the validator in action.")
    st.stop()

try:
    parsed = cached_parse(data)
except CSVParseError as exc:
    st.error(f"❌ {exc}")
    st.stop()

sig = hashlib.md5(data).hexdigest()[:10]
delim_name = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}[parsed.delimiter]
st.caption(
    f"**{file_name}** · {len(parsed.df)} data rows · {len(parsed.df.columns)} columns · "
    f"{parsed.encoding}, {delim_name}-separated"
)
if parsed.blank_rows_dropped:
    st.caption(f"Ignored {parsed.blank_rows_dropped} completely blank row(s).")

# --------------------------------------------------------------------------- #
# Column mapping (auto-detected, user-overridable)
# --------------------------------------------------------------------------- #
detected = detect_mapping(list(parsed.df.columns))
req_missing = [f for f in CANONICAL_FIELDS if detected[f] is None and f in required]
with st.expander("Column mapping (auto-detected — adjust if needed)", expanded=bool(req_missing)):
    options = [NOT_IN_FILE] + list(parsed.df.columns)
    mapping = {}
    cols = st.columns(4)
    for i, fkey in enumerate(CANONICAL_FIELDS):
        default = options.index(detected[fkey]) if detected[fkey] else 0
        choice = cols[i % 4].selectbox(
            FIELD_LABELS[fkey], options, index=default, key=f"map_{fkey}_{sig}"
        )
        mapping[fkey] = None if choice == NOT_IN_FILE else choice

dupes = [c for c in set(mapping.values()) if c and list(mapping.values()).count(c) > 1]
if dupes:
    st.error(f"The same column is mapped to more than one field: {', '.join(dupes)}")
    st.stop()

missing_req = [FIELD_LABELS[f] for f in CANONICAL_FIELDS if mapping[f] is None and f in required]
missing_opt = [FIELD_LABELS[f] for f in CANONICAL_FIELDS if mapping[f] is None and f not in required]
if missing_req:
    st.warning(
        f"Required column(s) not found: **{', '.join(missing_req)}**. Every row is flagged until the "
        "column is mapped above or the field is made optional in the sidebar."
    )
if missing_opt:
    st.info(f"Optional column(s) not found and skipped: {', '.join(missing_opt)}")

result = cached_validate(parsed, sig, tuple(mapping.items()), config)
s = result.summary
if s.extra_columns:
    st.caption(
        f"Unrecognised column(s): {', '.join(s.extra_columns)} — "
        + ("included in exports." if include_extras else "left out of exports.")
    )

# --------------------------------------------------------------------------- #
# Health dashboard
# --------------------------------------------------------------------------- #
st.subheader("Data health")
m = st.columns(6)
m[0].metric("Total rows", s.total)
m[1].metric("Clean", s.clean)
m[2].metric("With errors", s.invalid)
m[3].metric("Clean rate", f"{s.clean_pct:.0f}%")
m[4].metric("Duplicate-ID rows", s.duplicate_rows)
m[5].metric("Auto-fixed rows", s.rows_with_fixes, help="Valid rows where we normalised a value or raised a warning.")

stem = Path(file_name).stem
d1, d2, _ = st.columns([1, 1, 2])
d1.download_button(
    f"⬇ Clean Records CSV ({s.clean})",
    to_csv_bytes(result.clean_export),
    f"{stem}_clean_records.csv",
    "text/csv",
    disabled=s.clean == 0,
)
d2.download_button(
    f"⬇ Error Report CSV ({s.invalid})",
    to_csv_bytes(result.errors),
    f"{stem}_error_report.csv",
    "text/csv",
    disabled=s.invalid == 0,
)

c_left, c_right = st.columns(2)
with c_left:
    st.markdown("**Department breakdown**")
    st.bar_chart(s.dept_breakdown, color=["#2E9E5B", "#D64545"])
with c_right:
    st.markdown("**Rows failing, by field**")
    if s.field_errors:
        st.bar_chart(pd.Series(s.field_errors, name="Rows failing"))
    else:
        st.success("No validation errors 🎉")

# --------------------------------------------------------------------------- #
# Detail tabs
# --------------------------------------------------------------------------- #
tab_err, tab_clean, tab_raw = st.tabs(
    [f"❌ Error report ({s.invalid})", f"✅ Clean records ({s.clean})", "🔒 Raw upload (masked)"]
)
with tab_err:
    if result.errors.empty:
        st.success("No rows with errors.")
    else:
        pick = st.multiselect("Filter by failing field", list(s.field_errors))
        view = result.errors
        if pick:
            view = view[view["failed_fields"].apply(lambda v: any(p in v.split(", ") for p in pick))]
        show_df(view)
with tab_clean:
    if result.clean_view.empty:
        st.warning("No clean rows.")
    else:
        st.caption("`auto_fixes` is shown here for audit only; it is not part of the exported CSV.")
        show_df(result.clean_view)
with tab_raw:
    st.caption("First 500 rows exactly as uploaded, except Aadhaar values are masked.")
    show_df(masked_preview(parsed.df.head(500), mapping))

with st.expander("How validation works"):
    st.markdown(
        """
- **Name** 2–100 chars, letters in any script plus `. ' -`.
- **Email** one `@`, valid domain with a dot, no spaces / double dots; lower-cased. Likely domain typos (`gmial.com`) raise a warning.
- **Phone** Indian mobile: strips spaces/dashes, `+91`/`91`/leading `0`; must be 10 digits starting 6–9, not a repeated digit; Excel scientific notation is rejected.
- **Aadhaar** 12 digits (spaces/hyphens allowed), not starting 0/1, not repeated digits, Verhoeff checksum. Always shown as `XXXX-XXXX-1234`.
- **Date of Joining** ISO, `DD/MM/YYYY` (India), `18-Mar-2020`, `March 3, 2023`, Excel serials…; must be a real date, ≥ 1980 and not more than N days ahead. Ambiguous dates are accepted with a warning.
- **Department** matched to the allowed list via aliases (`HR`) and spelling tolerance (`enginering`); unknown → rejected.
- **Employee ID** required; **every** row sharing an ID (case-insensitive) is flagged because we cannot tell which one is right.
- Ragged rows (too many / too few fields) are flagged instead of silently shifted or dropped.
        """
    )
