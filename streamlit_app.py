"""PromoAI dashboard for comparing retail promotion calendars."""
import json
from pathlib import Path
from subprocess import TimeoutExpired

import altair as alt
import pandas as pd
import streamlit as st

from app import solve

ROOT = Path(__file__).resolve().parent
BLUE, GRAY, RED = "#284f9e", "#9aaac0", "#ae453b"
FINANCIALS = {
    "PepsiCo revenue": "PepsiCo revenue (₹)",
    "PepsiCo margin": "PepsiCo margin (₹)",
    "Retailer revenue": "Retailer revenue (₹)",
    "Retailer margin": "Retailer margin (₹)",
    "Trade spend": "Trade spend (₹)",
    "Forecast volume": "Forecast sales (units)",
    "Weighted score": "Weighted score",
}


@st.cache_data
def load_sample():
    data = json.loads((ROOT / "dist" / "demo.json").read_text())
    data["forecast_holdout"] = pd.read_csv(ROOT / "dist" / "forecast_holdout.csv").to_dict("records")
    return data


def solver_label(status):
    return {
        "OPTIMAL": "Optimal",
        "FEASIBLE (not proven optimal)": "Feasible · optimality unproven",
        "INFEASIBLE": "Infeasible",
    }.get(status.rsplit(": ", 1)[-1], status.rsplit(": ", 1)[-1].capitalize())


def planning_controls():
    with st.sidebar:
        st.header("Plan a scenario")
        st.caption("One slot = one product group on promotion for one week.")
        with st.form("planning"):
            caps = st.text_input("Total slot caps", "25 16 8", help="Enter up to three whole numbers separated by spaces.")
            with st.expander("Upload planning data"):
                st.caption("Leave these blank to use the synthetic pilot.")
                history = st.file_uploader("Weekly sales history", type="csv")
                offers = st.file_uploader("Future eligible offers", type="csv")
                locks = st.file_uploader("Competitor commitments", type="json")
            with st.expander("Advanced settings"):
                owner_cap = st.number_input("PepsiCo slot cap", 0, value=16)
                weekly = st.number_input("Weekly slot cap", 0, value=3)
                budget = st.number_input("Funding limit (₹)", 0, value=50000)
                p_floor = st.number_input("PepsiCo margin floor (%)", 0, 100, 25)
                r_floor = st.number_input("Retailer margin floor (%)", 0, 100, 23)
                share = st.number_input("PepsiCo retail revenue share floor (%)", 0, 100, 45)
                minimum = st.number_input("Minimum block weeks", 1, value=2)
                maximum = st.number_input("Maximum block weeks", 1, value=3)
                spacing = st.number_input("Base weeks between blocks", 0, value=1)
                weights = st.text_input("Financial weights", "0.25 0.25 0.25 0.25",
                                        help="PepsiCo revenue, PepsiCo margin, retailer revenue, retailer margin. Sum to 1.")
            run = st.form_submit_button("Run scenarios", type="primary")
        if run:
            files = {"history": history, "offers": offers, "locks": locks}
            try:
                if sum(f.size for f in files.values() if f is not None) > 8_000_000:
                    raise ValueError("The combined upload limit is 8 MB.")
                inputs = {key: f.getvalue().decode("utf-8-sig") if f else "" for key, f in files.items()}
                if any(f is not None and not inputs[key].strip() for key, f in files.items()):
                    raise ValueError("Uploaded files must contain data.")
                inputs.update(caps=caps, budget=str(budget), weights=weights, **{
                    "pepsi-cap": str(owner_cap), "weekly-cap": str(weekly),
                    "pepsi-floor": str(p_floor / 100), "retailer-floor": str(r_floor / 100),
                    "share-floor": str(share / 100), "min-duration": str(minimum),
                    "max-duration": str(maximum), "spacing": str(spacing),
                })
                with st.spinner("Training LightGBM and solving the calendars…"):
                    result = solve(inputs)
                st.session_state.planner_result = result
                st.session_state.planner_source = "Custom inputs · live run" if history else "Synthetic pilot · live run"
            except (TimeoutError, TimeoutExpired):
                st.error("The run exceeded its time limit. Try fewer scenarios or weeks. The previous results are still displayed.")
            except (ValueError, KeyError, TypeError, RuntimeError) as error:
                st.error(f"{error} The previous results are still displayed.")
        if st.button("Restore pilot results"):
            st.session_state.planner_result = load_sample()
            st.session_state.planner_source = "Synthetic pilot · saved results"
            st.rerun()
        with st.expander("Download sample inputs"):
            for name in ("history.csv", "offers.csv", "locks.json"):
                st.download_button(name, (ROOT / "data" / name).read_bytes(), name)


def calendar_frame(scenario, owned, locks):
    frame = pd.DataFrame(scenario["calendar"]).astype({"week": int, "forecast_units": float})
    frame["owner"] = frame.group.map(lambda group: "PepsiCo" if group in owned else "Competitors")
    frame["commitment"] = ["Locked" if (g, w, o) in locks else "Open"
                           for g, w, o in zip(frame.group, frame.week, frame.offer)]
    return frame


def metric_chart(comparison, field, money):
    series = comparison[["Scenario", field]].rename(columns={field: "Value"})
    return alt.Chart(series).mark_bar(cornerRadiusEnd=5, size=42, color=BLUE).encode(
        x=alt.X("Scenario:N", title=None, sort=list(series.Scenario), axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Value:Q", title=None, scale=alt.Scale(zero=True)),
        tooltip=["Scenario:N", alt.Tooltip("Value:Q", title=field, format=",.2f" if money else ",.0f")],
    ).properties(height=210)


def show_overview(scenarios, calendars, committed):
    st.subheader("Compare promotion limits")
    for column, (cap, scenario) in zip(st.columns(len(scenarios)), scenarios.items()):
        with column:
            with st.container(border=True):
                st.markdown(f"### Cap {int(cap):,}")
                st.write(solver_label(scenario["status"]))
                frame = calendars.get(cap)
                if frame is not None:
                    active = frame[frame.offer.ne("Base")]
                    pepsi = int(active.owner.eq("PepsiCo").sum())
                    st.caption(f"{pepsi} PepsiCo + {len(active) - pepsi} competitor slots")
                    st.metric("Trade spend", f"₹{scenario['metrics']['Trade spend']:,.0f}")
                elif committed > int(cap):
                    st.caption(f"{committed} committed competitor slots exceed this cap.")
                else:
                    st.caption("No calendar is available for this scenario.")
    feasible = [(cap, s["metrics"]) for cap, s in scenarios.items() if cap in calendars]
    if len(feasible) >= 2:
        (high, left), (low, right) = feasible[0], feasible[-1]
        spend = right["Trade spend"] - left["Trade spend"]
        units = right["Forecast volume"] - left["Forecast volume"]
        st.info(f"Cap {low} compared with cap {high} uses ₹{abs(spend):,.0f} "
                f"{'more' if spend > 0 else 'less' if spend < 0 else 'difference in'} trade funding and forecasts "
                f"{abs(units):,.0f} {'more' if units > 0 else 'fewer' if units < 0 else 'difference in'} units."
                if spend and units else
                f"Cap {low} minus cap {high} · funding ₹{spend:+,.0f} · forecast units {units:+,.0f}.")
    st.markdown("#### Promotion slots by owner")
    rows = []
    for cap, scenario in scenarios.items():
        frame = calendars.get(cap)
        if frame is None:
            if committed:
                rows.append((f"Cap {cap}", "Locked competitors only", committed, 0))
        else:
            active = frame[frame.offer.ne("Base")]
            rows.extend((f"Cap {cap}", name, int(active.owner.eq(name).sum()), order)
                        for order, name in enumerate(("Competitors", "PepsiCo")))
    labels = [f"Cap {cap}" for cap in scenarios]
    limits = pd.DataFrame({"Scenario": labels, "Cap": [int(cap) for cap in scenarios]})
    axis = alt.Y("Scenario:N", sort=labels, title=None)
    bars = alt.Chart(pd.DataFrame(rows, columns=["Scenario", "Owner", "Slots", "Order"])).mark_bar(size=24).encode(
        y=axis, x=alt.X("Slots:Q", title="Promotion slots"),
        color=alt.Color("Owner:N", scale=alt.Scale(domain=["Competitors", "PepsiCo", "Locked competitors only"],
                                                 range=[GRAY, BLUE, RED]), legend=alt.Legend(title=None)),
        order="Order:Q", tooltip=["Scenario", "Owner", "Slots"],
    )
    markers = alt.Chart(limits).mark_tick(color="#142342", thickness=3, size=29).encode(
        y=axis, x="Cap:Q", tooltip=["Scenario", "Cap"],
    )
    st.altair_chart((bars + markers).properties(height=max(90, 41 * len(labels))), width="stretch")
    st.caption("Dark ticks mark the limits. Where a scenario has no calendar, the chart shows only the locked competitor slots.")
    if feasible:
        st.markdown("#### Sales and funding")
        comparison = pd.DataFrame([{"Scenario": f"Cap {cap}", **m} for cap, m in feasible])
        cols = st.columns(2)
        for col, key in zip(cols, ("Trade spend", "Forecast volume")):
            with col:
                st.markdown(f"**{FINANCIALS[key]}**")
                st.altair_chart(metric_chart(comparison, key, key == "Trade spend"), width="stretch")
        with st.expander("Full financial comparison"):
            st.dataframe(comparison.set_index("Scenario")[list(FINANCIALS)].rename(columns=FINANCIALS).round(2))


def show_calendar(scenarios, calendars, committed):
    st.subheader("See which offers run each week")
    cap = st.selectbox("Scenario", list(scenarios), format_func=lambda value: f"Cap {value}")
    st.caption(solver_label(scenarios[cap]["status"]))
    if cap not in calendars:
        if committed > int(cap):
            st.warning(f"The {committed} locked competitor slots alone exceed the cap of {cap}.")
        else:
            st.info("The solver returned no calendar for this scenario. Review the status and scenario settings.")
        return
    frame = calendars[cap]
    owner = st.radio("Product groups", ("All", "PepsiCo", "Competitors"), horizontal=True)
    view = frame if owner == "All" else frame[frame.owner.eq(owner)]
    if view.empty:
        st.info("There are no product groups for this selection.")
        return
    groups = view.sort_values(["owner", "group"], ascending=[False, True]).group.drop_duplicates().tolist()
    offers = sorted(frame.offer.unique(), key=lambda x: (x != "Base", x))
    colors = {"Base": "#e3e9f1", "10% Off": "#85aef2", "20% Off": BLUE}
    palette = [colors.get(name, ["#137d74", "#a55b21", "#8154a0"][i % 3]) for i, name in enumerate(offers)]
    chart = alt.Chart(view).mark_rect(stroke="white", strokeWidth=1).encode(
        x=alt.X("week:O", title="Planning week", sort="ascending", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("group:N", title=None, sort=groups, axis=alt.Axis(labelLimit=230)),
        color=alt.Color("offer:N", title="Offer", scale=alt.Scale(domain=offers, range=palette)),
        tooltip=[alt.Tooltip(key, title=label, **options) for key, label, options in [
            ("group:N", "Product group", {}), ("week:O", "Week", {}), ("week_start:N", "Week starting", {}),
            ("offer:N", "Offer", {}), ("forecast_units:Q", "Forecast units", {"format": ",.1f"}),
            ("owner:N", "Owner", {}), ("commitment:N", "Commitment", {}),
        ]],
    )
    locked = alt.Chart(view[view.commitment.eq("Locked") & view.offer.ne("Base")]).mark_point(
        filled=True, color="#101e34", size=30,
    ).encode(x=alt.X("week:O", sort="ascending"), y=alt.Y("group:N", sort=groups))
    st.altair_chart((chart + locked).properties(height=min(650, max(115, 33 * len(groups)))), width="stretch")
    st.caption("Each cell is one group-week. A dot marks a locked promotion. Hover over a cell for the offer, demand forecast, and lock status.")
    st.download_button("Download full scenario calendar", frame.to_csv(index=False), f"calendar_cap_{cap}.csv", "text/csv")
    with st.expander("Inspect calendar rows"):
        st.dataframe(view.rename(columns={"group": "Product group", "week": "Week", "offer": "Offer",
                                         "forecast_units": "Forecast units", "week_start": "Week starting",
                                         "owner": "Owner", "commitment": "Commitment"}), hide_index=True)


def show_forecast(data, calendars, owned, locks):
    st.subheader("How close were the forecasts?")
    holdout = pd.DataFrame(data.get("forecast_holdout", []))
    if not holdout.empty:
        fields = ["units", "forecast_units", "baseline_units"]
        holdout[fields] = holdout[fields].apply(pd.to_numeric)
        rows = []
        for offer, subset in [("All offers", holdout), *holdout.groupby("offer")]:
            actual = subset.units.sum()
            errors = [(subset.units - subset[field]).abs().sum() / actual * 100 if actual else None
                      for field in fields[1:]]
            rows.append((offer, len(subset), *errors))
        metrics = pd.DataFrame(rows, columns=["Offer", "Holdout rows", "LightGBM WAPE (%)", "Baseline WAPE (%)"])
        st.dataframe(metrics, hide_index=True, column_config={
            col: st.column_config.NumberColumn(format="%.2f") for col in metrics.columns[-2:]
        })
        st.caption("WAPE divides total absolute error by total actual units. Lower is better. The baseline uses the training median for each product group. WAPE is undefined when total actual units are zero.")
        st.download_button("Download forecast holdout", holdout.to_csv(index=False), "forecast_holdout.csv", "text/csv")
    else:
        st.info("This result has no holdout records.")
    st.markdown("#### Calendar checks")
    weeks = sorted({o["week_start"] for o in data["offers"]})
    week_number = {day: index for index, day in enumerate(weeks, 1)}
    eligible = {(o["group"], week_number[o["week_start"]], o["offer"]) for o in data["offers"]}
    audits = []
    for cap, frame in calendars.items():
        assigned = set(zip(frame.group, frame.week, frame.offer))
        active = frame[frame.offer.ne("Base")]
        audits.append({
            "Scenario": f"Cap {cap}", "Calendar rows": len(frame),
            "One per group and week": len(frame) == len(eligible_groups := {(g, w) for g, w, _ in eligible})
            and {(g, w) for g, w, _ in assigned} == eligible_groups,
            "Eligible offers only": assigned <= eligible, "All locks honored": locks <= assigned,
            "Within total cap": len(active) <= int(cap),
            "PepsiCo slots": int(active.group.isin(owned).sum()),
            "Peak weekly slots": int(active.groupby("week").size().max()) if not active.empty else 0,
        })
    if audits:
        st.dataframe(pd.DataFrame(audits), hide_index=True)
    else:
        st.info("Run a feasible scenario to see calendar checks.")
    with st.expander("Inspect eligible offers and commitments"):
        options = pd.DataFrame(data["offers"])
        group = st.selectbox("Product group", sorted(options.group.unique()))
        date = st.selectbox("Week starting", weeks)
        st.dataframe(options[options.group.eq(group) & options.week_start.eq(date)], hide_index=True)
        st.dataframe(pd.DataFrame(data["locks"], columns=["Group", "Planning week", "Offer"]), hide_index=True)


def show_workflow():
    st.subheader("From sales history to calendar")
    st.markdown("""
<div class="promo-flow" aria-label="Planning workflow">
  <div><strong>Planning inputs</strong><br>Weekly sales history and eligible offers</div>
  <span aria-hidden="true">↓</span>
  <div><strong>Demand forecast</strong><br>LightGBM estimates units under each offer</div>
  <span aria-hidden="true">↓</span>
  <div><strong>Calendar optimization</strong><br>SCIP applies retailer limits, commitments and funding rules</div>
  <span aria-hidden="true">↓</span>
  <div><strong>Planner review</strong><br>Compare calendars, sales and trade spend</div>
</div>
""", unsafe_allow_html=True)
    st.markdown("#### Worked example · Regular Cola")
    st.write("Suppose a 10% Cola offer is forecast to sell 1,000 units when peer discounts average 5%, and 900 units when they average 10%. At 7.5%, the optimizer interpolates halfway between the two forecasts.")
    st.latex(r"0.5(1000) + 0.5(900) = 950\ \text{units}")
    st.write("If the optimizer selects that offer, it counts one promotion slot and uses the 950 forecast units to calculate revenue, margin and trade funding.")
    st.markdown("[PepsiCo PromoAI case paper](https://doi.org/10.1287/inte.2025.0302)")


def main():
    st.set_page_config(page_title="PromoAI Promotion Planner", layout="wide")
    st.markdown("""
<style>
.block-container {padding-top: 2.8rem; max-width: 1400px;}
.promo-flow {display:grid; gap:.4rem; max-width:620px; margin: 1rem 0 1.8rem;}
.promo-flow div {border:1px solid #b8cae5; border-left:4px solid #284f9e;
  background:#eff5ff; color:#142342; padding:.75rem 1rem; border-radius:.45rem;}
.promo-flow span {color:#284f9e; padding-left:1.15rem; font-size:1.2rem; line-height:1;}
</style>
""", unsafe_allow_html=True)
    if "planner_result" not in st.session_state:
        st.session_state.planner_result = load_sample()
        st.session_state.planner_source = "Synthetic pilot · saved results"
    planning_controls()
    data = st.session_state.planner_result
    owned = {row["group"] for row in data["catalog"] if str(row["owned"]) == "1"}
    locks = {(g, int(w), o) for g, w, o in data["locks"]}
    committed = sum(g not in owned and o != "Base" for g, _, o in locks)
    scenarios = dict(sorted(data["scenarios"].items(), key=lambda item: int(item[0]), reverse=True))
    calendars = {cap: calendar_frame(s, owned, locks) for cap, s in scenarios.items() if "calendar" in s}
    st.title("PromoAI Promotion Planner")
    st.write("See which products to promote, when to run the offers, and what each plan means for sales and trade spend.")
    st.caption(st.session_state.planner_source)
    overview, calendar, forecast, workflow = st.tabs(
        ["Overview", "Promotion Calendar", "Forecast & Validation", "How It Works"])
    with overview:
        show_overview(scenarios, calendars, committed)
    with calendar:
        show_calendar(scenarios, calendars, committed)
    with forecast:
        show_forecast(data, calendars, owned, locks)
    with workflow:
        show_workflow()


main()
