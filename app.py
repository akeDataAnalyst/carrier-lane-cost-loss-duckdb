from pathlib import Path
import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Carrier, Lane & Cost-Loss Control Tower",
    layout="wide",
)

PROC_DIR = Path("data/processed")


@st.cache_data
def load_marts() -> dict[str, pd.DataFrame]:
    return {
        "qa": pd.read_parquet(PROC_DIR / "qa_summary.parquet"),
        "dow": pd.read_parquet(PROC_DIR / "kpi_dow_summary.parquet"),
        "scorecard": pd.read_parquet(PROC_DIR / "carrier_lane_scorecard.parquet"),
        "realloc": pd.read_parquet(PROC_DIR / "reallocation_what_if.parquet"),
    }


def main() -> None:
    st.title("Carrier, Lane & Cost-Loss Control Tower")
    st.caption("DuckDB SQL marts • GCC synthetic network • Leakage, dwell, and reallocation analysis")

    required = [
        "qa_summary.parquet",
        "kpi_dow_summary.parquet",
        "carrier_lane_scorecard.parquet",
        "reallocation_what_if.parquet",
    ]
    missing = [f for f in required if not (PROC_DIR / f).exists()]
    if missing:
        st.error(f"Missing processed marts: {', '.join(missing)}. Run `python -m src.run_analytics`.")
        return

    marts = load_marts()
    qa = marts["qa"].iloc[0]
    dow = marts["dow"].copy()
    scorecard = marts["scorecard"].copy()
    realloc = marts["realloc"].copy()

    # Top QA & Network KPI row
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Missing Hub Scans", f"{qa['missing_hub_scan_pct']:.2f}%")
    c2.metric("Duplicate Scans", f"{int(qa['duplicate_scan_groups'])}")
    c3.metric("Out-of-Order Scans", f"{int(qa['out_of_order_scans'])}")
    c4.metric("Network OTD %", f"{scorecard['otd_pct'].mean():.2f}%")
    c5.metric("Total Claims / Loss", f"${scorecard['loss_cost'].sum():,.0f}")

    tab_qa, tab_score, tab_sim = st.tabs(
        ["DOW Dwell & OTD", "Carrier-Lane Scorecard", "Reallocation What-If"]
    )

    with tab_qa:
        col_l, col_r = st.columns(2)
        with col_l:
            fig_otd = px.bar(
                dow,
                x="dow_name",
                y="otd_pct",
                title="On-Time Delivery % by Day of Week",
                labels={"dow_name": "Day", "otd_pct": "OTD %"},
            )
            st.plotly_chart(fig_otd, use_container_width=True)
        with col_r:
            dwell_long = dow.melt(
                id_vars=["dow_name"],
                value_vars=["dwell_p50_min", "dwell_p90_min"],
                var_name="percentile",
                value_name="minutes",
            )
            fig_dwell = px.line(
                dwell_long,
                x="dow_name",
                y="minutes",
                color="percentile",
                markers=True,
                title="Hub Dwell Percentiles (p50 vs p90)",
            )
            st.plotly_chart(fig_dwell, use_container_width=True)
        st.dataframe(dow, use_container_width=True, hide_index=True)

    with tab_score:
        lanes = sorted(scorecard["lane_id"].unique())
        carriers = sorted(scorecard["carrier_id"].unique())
        f1, f2 = st.columns(2)
        sel_lanes = f1.multiselect("Filter Lanes", lanes, default=lanes)
        sel_carriers = f2.multiselect("Filter Carriers", carriers, default=carriers)

        filtered = scorecard[
            scorecard["lane_id"].isin(sel_lanes) & scorecard["carrier_id"].isin(sel_carriers)
        ].sort_values(["lane_id", "lane_rank"])

        fig_sc = px.bar(
            filtered,
            x="lane_id",
            y="composite_score",
            color="carrier_name",
            barmode="group",
            title="Composite Carrier-Lane Score",
        )
        st.plotly_chart(fig_sc, use_container_width=True)

        cols = [
            "lane_id",
            "carrier_id",
            "carrier_name",
            "lane_rank",
            "shipments",
            "otd_pct",
            "avg_load_factor",
            "cost_per_kg",
            "missing_scan_pct",
            "loss_pct_of_spend",
            "composite_score",
        ]
        st.dataframe(filtered[cols], use_container_width=True, hide_index=True)

    with tab_sim:
        shift_pct = st.slider("Volume Reallocation Share (%)", min_value=0, max_value=50, value=30, step=5)
        scale = shift_pct / 30.0  # baseline mart was computed at 30%
        sim = realloc.copy()
        for col in ["shifted_shipments", "freight_savings", "loss_savings", "total_est_savings"]:
            if col in sim.columns:
                sim[col] = (sim[col] * scale).round(2)

        s1, s2, s3 = st.columns(3)
        s1.metric("Est. Freight Savings", f"${sim['freight_savings'].sum():,.2f}")
        s2.metric("Est. Loss Savings", f"${sim['loss_savings'].sum():,.2f}")
        s3.metric("Total Est. Savings", f"${sim['total_est_savings'].sum():,.2f}")

        st.dataframe(sim, use_container_width=True, hide_index=True)

    st.divider()
    st.caption("**Developed by Aklilu Abera | Supply Chain Data Analyst**")


if __name__ == "__main__":
    main()
