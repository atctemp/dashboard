"""
Data processing for the Testing Center reports.

This module re-implements, in plain pandas, the same aggregation logic that
was originally baked into the static HTML dashboard's precompute step. Because
this now runs live inside Streamlit, uploading a new month's export recomputes
everything automatically -- there's no separate "precompute" step to re-run.
"""

from __future__ import annotations

import pandas as pd
import numpy as np


# ----------------------------------------------------------------------
# Exam-times workbook (one sheet per semester; sheet name becomes "Source Semester")
# ----------------------------------------------------------------------

MULTIPLIER_COLS = {
    "SVC - Extra Time 1.50x": "1.5x",
    "SVC - Extra Time 2.00x": "2.0x",
    "SVC - Extra Time 2.5x": "2.5x",
    "SVC - Extra 2.0x ESSAY/SHORT ANSWER: Alternative Testing": "2.0x (essay)",
}

LEAD_BUCKETS = [
    (-1, 0, "Same day"),
    (0, 3, "1-3 days"),
    (3, 7, "4-7 days"),
    (7, 14, "1-2 weeks"),
    (14, 30, "2-4 weeks"),
    (30, 10_000, "1 month+"),
]

REG_BUCKETS = [
    (-1, 0, "Same day"),
    (0, 7, "1-7 days"),
    (7, 30, "1-4 weeks"),
    (30, 90, "1-3 months"),
    (90, 180, "3-6 months"),
    (180, 365, "6-12 months"),
    (365, 100_000, "1 year+"),
]

REQUIRED_EXAM_COLS = [
    "Exam Date", "Total Length", "Actual Total Length", "Requested On",
    "Exam Status", "NoShow", "Late", "Rescheduled",
    "Primary Disability", "Primary Major",
]


def bucketize(series: pd.Series, bins) -> list[dict]:
    out = []
    for lo, hi, label in bins:
        cnt = int(((series > lo) & (series <= hi)).sum())
        out.append({"label": label, "count": cnt})
    return out


def _read_exam_sheets(file) -> tuple[list[pd.DataFrame], list[str]]:
    """Reads every sheet of one workbook (one sheet per semester). Each sheet's
    name becomes its 'Source Semester'. Sheets that don't have the expected
    exam columns (e.g. a notes/summary tab) are skipped and reported."""
    xl = pd.ExcelFile(file)
    frames, skipped = [], []
    for sheet in xl.sheet_names:
        part = xl.parse(sheet)
        part.columns = [str(c).strip() for c in part.columns]
        if any(c not in part.columns for c in REQUIRED_EXAM_COLS):
            skipped.append(sheet)
            continue
        part = part.copy()
        if "Source Semester" not in part.columns:
            part["Source Semester"] = str(sheet).strip()
        frames.append(part)
    return frames, skipped


def load_exam_workbook(files) -> tuple[pd.DataFrame, list[str]]:
    """Load the exam-times export: one workbook with a sheet per semester
    (or several such workbooks). All semester sheets are stacked into a
    single table. Returns (dataframe, names_of_skipped_sheets)."""
    if not isinstance(files, (list, tuple)):
        files = [files]

    frames, skipped = [], []
    for f in files:
        try:
            fr, sk = _read_exam_sheets(f)
        except Exception as e:
            raise ValueError(f"Couldn't read this file as an Excel workbook: {e}")
        frames.extend(fr)
        skipped.extend(sk)

    if not frames:
        raise ValueError(
            "None of the sheets in this file look like the exam-times export. "
            "Each semester sheet needs columns such as: "
            + ", ".join(REQUIRED_EXAM_COLS)
            + ". Make sure you're not uploading the registration/documentation file here."
        )

    df = pd.concat(frames, ignore_index=True)

    df["Exam Date"] = pd.to_datetime(df["Exam Date"], errors="coerce")
    df["Requested On"] = pd.to_datetime(df["Requested On"], errors="coerce")
    df["Major Category"] = df["Primary Major"].astype(str).str.split(" - ").str[0]
    df["days_before"] = (df["Exam Date"] - df["Requested On"]).dt.days

    def multiplier_label(row):
        for col, label in MULTIPLIER_COLS.items():
            if col in df.columns and row.get(col) == "Yes":
                return label
        return "1x"  # no extra-time flag checked -> standard time

    df["Multiplier"] = df.apply(multiplier_label, axis=1)
    return df, skipped


def clean_exam_df(df: pd.DataFrame) -> pd.DataFrame:
    """Drop exams with a cancellation or denied reason -- used for every
    section except lead time, where we want to see *when* the request was
    made regardless of what happened to the exam afterward."""
    has_reason = pd.Series(False, index=df.index)
    for col in ("Cancellation Reason", "Denied Reason"):
        if col in df.columns:
            has_reason = has_reason | df[col].notna()
    return df[~has_reason].copy()


def valid_for_utilization(df: pd.DataFrame) -> pd.DataFrame:
    return df[
        (df["Exam Status"] == "Active")
        & (df["NoShow"] == "No")
        & (df["Actual Total Length"] > 0)
    ].copy()


def exam_group_agg(frame: pd.DataFrame, valid_frame: pd.DataFrame, keycol: str, key) -> dict:
    sub = frame[frame[keycol] == key]
    subv = valid_frame[valid_frame[keycol] == key]
    n = len(sub)
    if len(subv) > 0:
        avg_alloc = round(float(subv["Total Length"].mean()), 1)
        avg_actual = round(float(subv["Actual Total Length"].mean()), 1)
        ratio = (subv["Actual Total Length"] / subv["Total Length"]).clip(upper=3)
        avg_util_pct = round(float(ratio.mean() * 100), 1)
    else:
        avg_alloc = avg_actual = avg_util_pct = None

    mc = sub["Multiplier"].value_counts()
    mult_pct = {
        lbl: round(float(mc.get(lbl, 0) / n * 100), 1) if n else 0.0
        for lbl in ["1x", "1.5x", "2.0x", "2.5x", "2.0x (essay)"]
    }
    return {
        "n": int(n),
        "avg_allocated": avg_alloc,
        "avg_actual": avg_actual,
        "avg_util_pct": avg_util_pct,
        "multiplier_pct": mult_pct,
        "late_pct": round(float((sub["Late"] == "Yes").mean() * 100), 1) if n else 0.0,
        "rescheduled_pct": round(float((sub["Rescheduled"] == "Yes").mean() * 100), 1) if n else 0.0,
        "noshow_pct": round(float((sub["NoShow"] == "Yes").mean() * 100), 1) if n else 0.0,
    }


def lead_group_agg(frame: pd.DataFrame, keycol: str, key) -> dict:
    sub = frame[frame[keycol] == key]
    n = len(sub)
    return {
        "n": int(n),
        "avg_lead_days": round(float(sub["days_before"].mean()), 1) if n else 0.0,
        "median_lead_days": round(float(sub["days_before"].median()), 1) if n else 0.0,
        "buckets": bucketize(sub["days_before"], LEAD_BUCKETS),
    }


def overall_exam_stats(df_clean: pd.DataFrame, valid: pd.DataFrame, df_raw_for_lead: pd.DataFrame) -> dict:
    n = len(df_clean)
    return {
        "n_exams": n,
        "avg_allocated": round(float(valid["Total Length"].mean()), 1) if len(valid) else None,
        "avg_actual": round(float(valid["Actual Total Length"].mean()), 1) if len(valid) else None,
        "avg_util_pct": round(
            float((valid["Actual Total Length"] / valid["Total Length"]).clip(upper=3).mean() * 100), 1
        ) if len(valid) else None,
        "late_pct": round(float((df_clean["Late"] == "Yes").mean() * 100), 1) if n else 0.0,
        "rescheduled_pct": round(float((df_clean["Rescheduled"] == "Yes").mean() * 100), 1) if n else 0.0,
        "noshow_pct": round(float((df_clean["NoShow"] == "Yes").mean() * 100), 1) if n else 0.0,
        "avg_lead_days": round(float(df_raw_for_lead["days_before"].mean()), 1),
        "median_lead_days": round(float(df_raw_for_lead["days_before"].median()), 1),
        "n_exams_for_lead": int(len(df_raw_for_lead)),
    }


# ----------------------------------------------------------------------
# Registration workbook ("AIM_User_Data_Docs_Aug2026.xlsx", sheet "List Users")
# ----------------------------------------------------------------------

REQUIRED_REG_COLS = ["Documentation Date", "Intake Date", "Primary Disability", "Primary Major"]


def load_registration_workbook(file) -> pd.DataFrame:
    try:
        xl = pd.ExcelFile(file)
        sheet = "List Users" if "List Users" in xl.sheet_names else xl.sheet_names[0]
        df = xl.parse(sheet)
        df.columns = [str(c).strip() for c in df.columns]
    except Exception as e:
        raise ValueError(f"Couldn't read this file as an Excel workbook: {e}")
    missing = [c for c in REQUIRED_REG_COLS if c not in df.columns]
    if missing:
        raise ValueError(
            "This file doesn't look like the usual registration/documentation export. "
            f"Missing columns: {', '.join(missing)}"
        )
    df["Major Category"] = df["Primary Major"].astype(str).str.split(" - ").str[0]
    df["Documentation Date"] = pd.to_datetime(df["Documentation Date"], errors="coerce")
    df["Intake Date"] = pd.to_datetime(df["Intake Date"], errors="coerce")
    df["reg_days"] = (df["Intake Date"] - df["Documentation Date"]).dt.days
    return df


def registration_valid(df: pd.DataFrame) -> pd.DataFrame:
    """Only rows with both dates present and intake on/after documentation."""
    return df[df["reg_days"].notna() & (df["reg_days"] >= 0)].copy()


def registration_group_agg(valid: pd.DataFrame, keycol: str, key) -> dict:
    sub = valid[valid[keycol] == key]
    n = len(sub)
    return {
        "n": int(n),
        "avg_days": round(float(sub["reg_days"].mean()), 1) if n else None,
        "median_days": round(float(sub["reg_days"].median()), 1) if n else None,
        "buckets": bucketize(sub["reg_days"], REG_BUCKETS) if n else [],
    }