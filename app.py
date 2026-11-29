import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from auth import require_password, logout_button
import data_processing as dp

st.set_page_config(page_title="Testing Center Report", layout="wide")

# ---- Access control: must pass before anything else renders ----
require_password()
logout_button()

st.title("Alternative Testing Center — Exam Time & Scheduling Report")
st.caption(
    "Upload a new export any time — every chart and number below recomputes "
    "automatically from whatever file you give it."
)

# ----------------------------------------------------------------------
# File uploads
# ----------------------------------------------------------------------
col1, col2 = st.columns(2)
with col1:
    exam_files = st.file_uploader(
        "AIM Exam Times (.xlsx — one sheet per semester)",
        type=["xlsx"],
        accept_multiple_files=True,
        key="exam_files",
        help="Every semester sheet in the workbook is combined automatically. "
             "You can also select several workbooks at once.",
    )
with col2:
    reg_file = st.file_uploader(
        "AIM User Data (.xlsx — list of registered users)",
        type=["xlsx"],
        key="reg_file",
    )

if not exam_files and not reg_file:
    st.info("Upload at least one of the two files above to see the report.")
    st.stop()


@st.cache_data(show_spinner="Reading exam times export...")
def _load_exam(files_bytes: tuple):
    import io
    return dp.load_exam_workbook([io.BytesIO(b) for b in files_bytes])


@st.cache_data(show_spinner="Reading registration export...")
def _load_reg(file_bytes: bytes) -> pd.DataFrame:
    import io
    return dp.load_registration_workbook(io.BytesIO(file_bytes))


exam_df_raw = None
reg_df = None

if exam_files:
    try:
        exam_df_raw, skipped_sheets = _load_exam(tuple(f.getvalue() for f in exam_files))
        n_sem = exam_df_raw["Source Semester"].nunique()
        st.success(
            f"Loaded {len(exam_df_raw):,} exam rows from {n_sem} semester sheet(s): "
            + ", ".join(sorted(exam_df_raw["Source Semester"].astype(str).unique()))
        )
        if skipped_sheets:
            st.warning(
                "Skipped sheet(s) that don't look like exam data: " + ", ".join(skipped_sheets)
            )
    except ValueError as e:
        st.error(str(e))
        exam_df_raw = None

if reg_file is not None:
    try:
        reg_df = _load_reg(reg_file.getvalue())
    except ValueError as e:
        st.error(str(e))
        reg_df = None

PALETTE = ["#C1691B", "#2F6F63", "#6E5A9C", "#A64B3C", "#3E6E8E", "#7A8B4A"]


def bar_h(df: pd.DataFrame, x: str, y: str, color: str = PALETTE[0], title: str = "", suffix: str = ""):
    fig = px.bar(df, x=x, y=y, orientation="h", color_discrete_sequence=[color], title=title)
    fig.update_layout(yaxis=dict(autorange="reversed"), height=max(220, 28 * len(df)), margin=dict(l=10, r=10, t=40, b=10))
    fig.update_traces(hovertemplate=f"%{{y}}<br>%{{x}}{suffix}<extra></extra>")
    return fig


def donut(labels, values, colors=None, title=""):
    fig = go.Figure(data=[go.Pie(labels=labels, values=values, hole=0.55, marker=dict(colors=colors or PALETTE))])
    fig.update_layout(title=title, height=320, margin=dict(l=10, r=10, t=40, b=10))
    return fig


def grouped_bar_h(df: pd.DataFrame, y: str, value_cols: list[str], colors=None, title: str = "", suffix: str = ""):
    fig = go.Figure()
    for i, col in enumerate(value_cols):
        fig.add_trace(go.Bar(
            y=df[y], x=df[col], name=col, orientation="h",
            marker_color=(colors or PALETTE)[i % len(colors or PALETTE)],
            hovertemplate=f"%{{y}}<br>{col}: %{{x}}{suffix}<extra></extra>",
        ))
    fig.update_layout(
        barmode="group", title=title, yaxis=dict(autorange="reversed"),
        height=max(260, 34 * len(df)), margin=dict(l=10, r=10, t=40, b=10),
    )
    return fig


# ========================================================================
# SECTION A -- Overview
# ========================================================================
if exam_df_raw is not None:
    exam_df = dp.clean_exam_df(exam_df_raw)
    valid = dp.valid_for_utilization(exam_df)
    overall = dp.overall_exam_stats(exam_df, valid, exam_df_raw)

    st.header("A. Overview")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Exams on file", f"{overall['n_exams']:,}")
    c2.metric("Avg. time utilization", f"{overall['avg_util_pct']}%")
    c3.metric("Exams marked late", f"{overall['late_pct']}%")
    c4.metric("Exams rescheduled", f"{overall['rescheduled_pct']}%")

    colA, colB = st.columns(2)
    with colA:
        mult_counts = exam_df["Multiplier"].value_counts().reset_index()
        mult_counts.columns = ["Multiplier", "Count"]
        st.plotly_chart(
            donut(mult_counts["Multiplier"], mult_counts["Count"],
                  title="Extended-time multiplier (no flag checked = 1x, standard time)"),
            use_container_width=True,
        )
    with colB:
        sem_counts = exam_df["Source Semester"].value_counts().reset_index()
        sem_counts.columns = ["Semester", "Count"]
        st.plotly_chart(bar_h(sem_counts, "Count", "Semester", color=PALETTE[4], title="Exams by semester"),
                         use_container_width=True)

    st.divider()

    # ====================================================================
    # SECTION B -- Time allocated vs. time actually used
    # ====================================================================
    st.header("B. Time allocated vs. time actually used")
    st.caption(
        "Allocated time already includes any approved extended-time multiplier. "
        "Utilization is the average, across exams, of each exam's own actual÷allocated ratio "
        "(capped at 300%) — not the ratio of the two group averages. That's why a group can "
        "show over 100%: see the walkthrough below if the number looks surprising."
    )

    group_mode_b = st.radio("Group by", ["Major", "Disability"], horizontal=True, key="mode_b")
    keycol_b = "Major Category" if group_mode_b == "Major" else "Primary Disability"
    unit_b = st.radio("Show as", ["Avg. minutes", "% of allocated used"], horizontal=True, key="unit_b")

    top_n_b = st.slider("How many to show", 5, 25, 10, key="slider_b")
    top_keys_b = exam_df[keycol_b].value_counts().head(top_n_b).index.tolist()

    rows_b = [dict(name=k, **dp.exam_group_agg(exam_df, valid, keycol_b, k)) for k in top_keys_b]
    df_b = pd.DataFrame(rows_b)

    if unit_b == "Avg. minutes":
        plot_df = df_b.rename(columns={"avg_allocated": "Avg. allocated (min)", "avg_actual": "Avg. actually used (min)"})
        st.plotly_chart(
            grouped_bar_h(plot_df, "name", ["Avg. allocated (min)", "Avg. actually used (min)"],
                          colors=["#C1691B", "#2F6F63"], title="All groups — default view", suffix=" min"),
            use_container_width=True,
        )
    else:
        plot_df = df_b.rename(columns={"avg_util_pct": "% of allocated used"})
        st.plotly_chart(
            grouped_bar_h(plot_df, "name", ["% of allocated used"],
                          colors=["#2F6F63"], title="All groups — default view", suffix="%"),
            use_container_width=True,
        )

    st.subheader("Drill into one group")
    drill_choice_b = st.selectbox(
        f"Drill into one {group_mode_b.lower()}, broken down by {'disability' if group_mode_b=='Major' else 'major'}",
        ["All combined (overall)"] + top_keys_b,
        key="drill_b",
    )
    other_col_b = "Primary Disability" if group_mode_b == "Major" else "Major Category"

    if drill_choice_b == "All combined (overall)":
        inner_df = exam_df
        inner_valid = valid
        label_b = "All exams overall"
        parent_n = overall["n_exams"]
        mp = exam_df["Multiplier"].value_counts(normalize=True).mul(100).round(1).to_dict()
    else:
        inner_df = exam_df[exam_df[keycol_b] == drill_choice_b]
        inner_valid = valid[valid[keycol_b] == drill_choice_b]
        label_b = drill_choice_b
        parent_agg = dp.exam_group_agg(exam_df, valid, keycol_b, drill_choice_b)
        parent_n = parent_agg["n"]
        mp = parent_agg["multiplier_pct"]

    inner_keys = inner_df[other_col_b].value_counts().head(15).index.tolist()
    rows_b2 = [dict(name=k, **dp.exam_group_agg(inner_df, inner_valid, other_col_b, k)) for k in inner_keys]
    df_b2 = pd.DataFrame(rows_b2)

    badge_cols = st.columns(5)
    badge_cols[0].metric(f"Exams in {label_b}", f"{parent_n:,}")
    badge_cols[1].metric("1x (standard)", f"{mp.get('1x', 0)}%")
    badge_cols[2].metric("1.5x", f"{mp.get('1.5x', 0)}%")
    badge_cols[3].metric("2.0x", f"{mp.get('2.0x', 0)}%")
    badge_cols[4].metric("2.5x", f"{mp.get('2.5x', 0)}%")

    if not df_b2.empty:
        if unit_b == "Avg. minutes":
            plot_df2 = df_b2.rename(columns={"avg_allocated": "Avg. allocated (min)", "avg_actual": "Avg. actually used (min)"})
            st.plotly_chart(
                grouped_bar_h(plot_df2, "name", ["Avg. allocated (min)", "Avg. actually used (min)"],
                              colors=["#C1691B", "#2F6F63"], title=f"Breakdown within {label_b}", suffix=" min"),
                use_container_width=True,
            )
        else:
            plot_df2 = df_b2.rename(columns={"avg_util_pct": "% of allocated used"})
            st.plotly_chart(
                grouped_bar_h(plot_df2, "name", ["% of allocated used"],
                              colors=["#2F6F63"], title=f"Breakdown within {label_b}", suffix="%"),
                use_container_width=True,
            )

    st.divider()

    # ====================================================================
    # SECTION C -- Lead time (uses the UNFILTERED dataset on purpose)
    # ====================================================================
    st.header("C. How far ahead exams were requested")
    st.caption(
        "This section includes cancelled and denied exams too — the request timing reflects "
        "when the student planned ahead, regardless of what happened to the appointment afterward."
    )

    group_mode_c = st.radio("Group by", ["Major", "Disability"], horizontal=True, key="mode_c")
    keycol_c = "Major Category" if group_mode_c == "Major" else "Primary Disability"
    top_n_c = st.slider("How many to show", 5, 25, 10, key="slider_c")
    top_keys_c = exam_df_raw[keycol_c].value_counts().head(top_n_c).index.tolist()

    rows_c = [dict(name=k, **dp.lead_group_agg(exam_df_raw, keycol_c, k)) for k in top_keys_c]
    df_c = pd.DataFrame(rows_c)
    st.plotly_chart(
        bar_h(df_c.rename(columns={"avg_lead_days": "Avg. lead time (days)"}),
              "Avg. lead time (days)", "name", color="#3E6E8E",
              title="Average days requested ahead of the exam", suffix=" days"),
        use_container_width=True,
    )

    drill_choice_c = st.selectbox(
        f"See the lead-time spread for one {group_mode_c.lower()}",
        ["All combined (overall)"] + top_keys_c,
        key="drill_c",
    )
    if drill_choice_c == "All combined (overall)":
        buckets_c = dp.bucketize(exam_df_raw["days_before"], dp.LEAD_BUCKETS)
        sub_label_c = f"All exams combined — n={len(exam_df_raw):,}"
    else:
        agg_c = dp.lead_group_agg(exam_df_raw, keycol_c, drill_choice_c)
        buckets_c = agg_c["buckets"]
        sub_label_c = f"{drill_choice_c} — n={agg_c['n']:,}"

    st.caption(sub_label_c)
    hist_c = pd.DataFrame(buckets_c)
    st.plotly_chart(bar_h(hist_c, "count", "label", color="#6E5A9C", title="Lead-time distribution"),
                     use_container_width=True)

    st.divider()

    # ====================================================================
    # SECTION D -- Late & rescheduled
    # ====================================================================
    st.header("D. Late & rescheduled exams")
    st.caption(
        "\"Late\" means the exam was submitted or started after its scheduled window. "
        "\"Rescheduled\" means the appointment moved from its original date. An exam can be "
        "both, either, or neither."
    )

    dcol1, dcol2, dcol3 = st.columns(3)
    with dcol1:
        st.plotly_chart(
            donut(["On time", "Late"],
                  [overall["n_exams"] * (1 - overall["late_pct"] / 100), overall["n_exams"] * overall["late_pct"] / 100],
                  colors=["#2F6F63", "#A64B3C"], title=f"Late: {overall['late_pct']}%"),
            use_container_width=True,
        )
    with dcol2:
        st.plotly_chart(
            donut(["As scheduled", "Rescheduled"],
                  [overall["n_exams"] * (1 - overall["rescheduled_pct"] / 100), overall["n_exams"] * overall["rescheduled_pct"] / 100],
                  colors=["#2F6F63", "#C1691B"], title=f"Rescheduled: {overall['rescheduled_pct']}%"),
            use_container_width=True,
        )
    with dcol3:
        st.plotly_chart(
            donut(["Attended", "No-show"],
                  [overall["n_exams"] * (1 - overall["noshow_pct"] / 100), overall["n_exams"] * overall["noshow_pct"] / 100],
                  colors=["#2F6F63", "#6E5A9C"], title=f"No-show: {overall['noshow_pct']}%"),
            use_container_width=True,
        )

    group_mode_d = st.radio("Group by", ["Major", "Disability"], horizontal=True, key="mode_d")
    keycol_d = "Major Category" if group_mode_d == "Major" else "Primary Disability"
    top_keys_d = exam_df[keycol_d].value_counts().head(15).index.tolist()
    rows_d = [dict(name=k, **dp.exam_group_agg(exam_df, valid, keycol_d, k)) for k in top_keys_d]
    df_d = pd.DataFrame(rows_d).rename(columns={"late_pct": "Late %", "rescheduled_pct": "Rescheduled %"})
    st.plotly_chart(
        grouped_bar_h(df_d, "name", ["Late %", "Rescheduled %"], colors=["#A64B3C", "#C1691B"],
                      title="Late % vs. rescheduled %, by group", suffix="%"),
        use_container_width=True,
    )

    st.divider()
else:
    st.info("Upload the Exam Times export to see Sections A–D.")

# ========================================================================
# SECTION E -- Time to complete registration
# ========================================================================
if reg_df is not None:
    reg_valid = dp.registration_valid(reg_df)
    n_excluded = len(reg_df) - len(reg_valid)

    st.header("E. Time to complete registration")
    st.caption(
        "Days between Documentation Date and Intake Date. Rows with a missing date, or where "
        "the intake date fell before the documentation date, are excluded from every chart and "
        "stat below."
    )

    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Avg. days to register", round(float(reg_valid["reg_days"].mean()), 1) if len(reg_valid) else "—")
    e2.metric("Median days to register", round(float(reg_valid["reg_days"].median()), 1) if len(reg_valid) else "—")
    e3.metric("Students included", f"{len(reg_valid):,}")
    e4.metric("Rows excluded (null/backwards dates)", f"{n_excluded:,}")

    hist_e = pd.DataFrame(dp.bucketize(reg_valid["reg_days"], dp.REG_BUCKETS))
    st.plotly_chart(bar_h(hist_e, "count", "label", color="#6E5A9C", title="How long registration typically takes"),
                     use_container_width=True)

    group_mode_e = st.radio("Group by", ["Disability", "Major"], horizontal=True, key="mode_e")
    keycol_e = "Primary Disability" if group_mode_e == "Disability" else "Major Category"
    top_n_e = st.slider("How many to show", 5, 25, 12, key="slider_e")
    top_keys_e = reg_valid[keycol_e].value_counts().head(top_n_e).index.tolist()

    rows_e = [dict(name=k, **dp.registration_group_agg(reg_valid, keycol_e, k)) for k in top_keys_e]
    df_e = pd.DataFrame(rows_e).rename(columns={"avg_days": "Avg. days to register"})
    st.plotly_chart(
        bar_h(df_e, "Avg. days to register", "name", color="#3E6E8E",
              title="All groups — default view", suffix=" days"),
        use_container_width=True,
    )

    drill_choice_e = st.selectbox(
        f"See the registration-time spread for one {group_mode_e.lower()}",
        ["All students combined (overall)"] + top_keys_e,
        key="drill_e",
    )
    if drill_choice_e == "All students combined (overall)":
        buckets_e = dp.bucketize(reg_valid["reg_days"], dp.REG_BUCKETS)
        sub_label_e = f"All students combined — n={len(reg_valid):,}"
    else:
        agg_e = dp.registration_group_agg(reg_valid, keycol_e, drill_choice_e)
        buckets_e = agg_e["buckets"]
        sub_label_e = f"{drill_choice_e} — n={agg_e['n']:,}"

    st.caption(sub_label_e)
    st.plotly_chart(
        bar_h(pd.DataFrame(buckets_e), "count", "label", color="#6E5A9C", title="Registration-time distribution"),
        use_container_width=True,
    )

    st.divider()
else:
    st.info("Upload the User Data / Documentation export to see Section E.")

# ========================================================================
# SECTION F -- Inferences
# ========================================================================
st.header("F. Inferences")
st.caption(
    "A mix of the narrative points this report has carried from the start, plus a few stats "
    "pulled live from whatever file is currently loaded (marked 'computed now')."
)

with st.expander("1. Utilization varies far more by department than the averages suggest", expanded=True):
    if exam_df_raw is not None:
        by_major = pd.DataFrame(
            [dict(name=k, **dp.exam_group_agg(exam_df, valid, "Major Category", k))
             for k in exam_df["Major Category"].value_counts().head(10).index]
        ).dropna(subset=["avg_util_pct"])
        if not by_major.empty:
            hi = by_major.loc[by_major["avg_util_pct"].idxmax()]
            lo = by_major.loc[by_major["avg_util_pct"].idxmin()]
            st.markdown(
                f"**Computed now:** among the top 10 majors by volume, **{hi['name']}** has the highest "
                f"utilization ({hi['avg_util_pct']}%) and **{lo['name']}** has the lowest ({lo['avg_util_pct']}%). "
                "A gap this size is likely a difference in exam format between departments, not a sign "
                "either group needs its time allotment adjusted."
            )
    else:
        st.write("Upload the exam-times export to compute this.")

with st.expander("2. Some disabilities are allotted more time than they use — others use nearly all of it"):
    if exam_df_raw is not None:
        by_dis = pd.DataFrame(
            [dict(name=k, **dp.exam_group_agg(exam_df, valid, "Primary Disability", k))
             for k in exam_df["Primary Disability"].value_counts().head(10).index]
        ).dropna(subset=["avg_util_pct"])
        if not by_dis.empty:
            hi = by_dis.loc[by_dis["avg_util_pct"].idxmax()]
            lo = by_dis.loc[by_dis["avg_util_pct"].idxmin()]
            st.markdown(
                f"**Computed now:** among the top 10 disabilities by volume, **{hi['name']}** shows the "
                f"highest utilization ({hi['avg_util_pct']}%) and **{lo['name']}** the lowest ({lo['avg_util_pct']}%). "
                "Treat a low number as a hint to check exam-by-exam variation before changing any policy — "
                "a single average can't tell over-allotment apart from naturally reading-heavy exams."
            )
    else:
        st.write("Upload the exam-times export to compute this.")

with st.expander("3. Know which time multiplier most exams carry — plan for that group first"):
    if exam_df_raw is not None:
        mult_pct = exam_df["Multiplier"].value_counts(normalize=True).mul(100).round(1)
        top_mult = mult_pct.idxmax()
        st.markdown(
            f"**Computed now:** {mult_pct.get('1x', 0)}% of current exams are standard 1x time, "
            f"{mult_pct.get('1.5x', 0)}% carry 1.5x, {mult_pct.get('2.0x', 0)}% carry 2.0x, and "
            f"{mult_pct.get('2.5x', 0)}% carry 2.5x. The most common setting is **{top_mult}** "
            f"({mult_pct.max()}% of exams), so any decision \"for the average student\" is really a "
            "decision about that group — the smaller multiplier groups may need separate planning."
        )
    else:
        st.write("Upload the exam-times export to compute this.")

with st.expander("4. Late exams and reschedules tend to cluster in the same few groups"):
    if exam_df_raw is not None:
        by_dis_late = pd.DataFrame(
            [dict(name=k, **dp.exam_group_agg(exam_df, valid, "Primary Disability", k))
             for k in exam_df["Primary Disability"].value_counts().head(10).index]
        )
        worst = by_dis_late.loc[by_dis_late["late_pct"].idxmax()]
        best = by_dis_late.loc[by_dis_late["late_pct"].idxmin()]
        st.markdown(
            f"**Computed now:** among the top 10 disabilities, **{worst['name']}** has the highest late "
            f"rate ({worst['late_pct']}%) and **{best['name']}** the lowest ({best['late_pct']}%). "
            "Disability-level patterns here tend to be a stronger signal than department-level ones — "
            "consistent with symptom unpredictability (e.g. chronic conditions) rather than a scheduling-"
            "system problem. A flexible or same-day rebooking policy may help these groups more than "
            "tightening the standard scheduling window."
        )
    else:
        st.write("Upload the exam-times export to compute this.")

with st.expander("5. Lead time is fairly uniform across groups"):
    if exam_df_raw is not None:
        by_dis_lead = pd.DataFrame(
            [dict(name=k, **dp.lead_group_agg(exam_df_raw, "Primary Disability", k))
             for k in exam_df_raw["Primary Disability"].value_counts().head(10).index]
        )
        st.markdown(
            f"**Computed now:** across the top 10 disabilities, average lead time ranges from "
            f"{by_dis_lead['avg_lead_days'].min():.1f} to {by_dis_lead['avg_lead_days'].max():.1f} days — "
            "a fairly tight band. Combined with the late-exam pattern above, this suggests late arrivals "
            "are mostly a same-day/short-notice issue rather than students requesting accommodations too "
            "close to the exam date."
        )
    else:
        st.write("Upload the exam-times export to compute this.")

with st.expander("6. Registration time can differ sharply by disability and department"):
    if reg_df is not None:
        by_dis_reg = pd.DataFrame(
            [dict(name=k, **dp.registration_group_agg(reg_valid, "Primary Disability", k))
             for k in reg_valid["Primary Disability"].value_counts().head(10).index]
        ).dropna(subset=["median_days"])
        if not by_dis_reg.empty:
            hi = by_dis_reg.loc[by_dis_reg["median_days"].idxmax()]
            lo = by_dis_reg.loc[by_dis_reg["median_days"].idxmin()]
            st.markdown(
                f"**Computed now:** among the top 10 disabilities, **{hi['name']}** has the longest "
                f"median registration time ({hi['median_days']:.0f} days) and **{lo['name']}** the "
                f"shortest ({lo['median_days']:.0f} days). A gap this size most likely reflects "
                "documentation complexity (e.g. a full psychoeducational evaluation takes longer to "
                "obtain than a single provider letter) rather than the center's own processing speed — "
                "worth a quick sample check of a few records before assuming either explanation."
            )
    else:
        st.write("Upload the registration export to compute this.")

st.info(
    "**Caveats worth keeping in mind:** these are descriptive statistics of the students and exams "
    "on file, not a clinical or population-level study. Small groups (well under 100 records) will "
    "swing more from month to month than large ones — read percentages from small groups as "
    "suggestive, not solid. Treat every pattern above as a starting point for a conversation with "
    "the relevant department or disability specialist, not a finished conclusion."
)
