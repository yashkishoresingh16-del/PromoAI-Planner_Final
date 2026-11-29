"""A guided business interface for the PromoAI MILP planner."""
import json
from pathlib import Path
from subprocess import TimeoutExpired

import altair as alt
import pandas as pd
import streamlit as st

from app import solve
from planner_insights import (BUILD, DEFAULTS, FINANCIALS, calendar_frame, calendar_checks,
                              forecast_errors, parse_settings, signature)

ROOT = Path(__file__).resolve().parent
BLUE, GRAY, RED = "#284f9e", "#9aaac0", "#ae453b"
REPORT = "https://app.notion.com/p/PromoAI-Planner-4172a116884c806faa0fe95cb9ca350d"
PAPER = "https://drive.google.com/file/d/1fDxBtWKFjm1WLZjmLd4z2Er-jiqicRmK/view?usp=drive_link"


@st.cache_data
def load_sample():
    data = json.loads((ROOT / "dist" / "demo.json").read_text())
    data["forecast_holdout"] = pd.read_csv(ROOT / "dist" / "forecast_holdout.csv").to_dict("records")
    data["run_info"] = {"source": "Saved synthetic example", "settings": DEFAULTS.copy(),
                        "build": "Original saved pilot", "created_at": "Not recorded for this saved example",
                        "history": history_summary(pd.read_csv(ROOT / "data" / "history.csv")),
                        "note": "Business settings are the documented pilot settings. This is a saved reference, not a new optimization run."}
    return data


def history_summary(frame):
    weeks = sorted(frame.week_start.unique())
    test_count = max(2, len(weeks) // 8)
    cutoff = weeks[-test_count]
    return {"rows": len(frame), "weeks": len(weeks), "train_weeks": len(weeks) - test_count,
            "test_weeks": test_count, "test_start": str(cutoff), "test_end": str(weeks[-1])}


def solver_label(status):
    raw = status.rsplit(": ", 1)[-1]
    return {"OPTIMAL": "Optimal — best score proven", "FEASIBLE (not proven optimal)": "Valid plan — best score not yet proven",
            "INFEASIBLE": "No plan can meet all rules", "NOT SOLVED": "No plan found within the search",
            "ABNORMAL": "Solver could not complete the run"}.get(raw, raw.capitalize())


def priority_caption():
    st.caption("These priorities multiply the four ₹ totals. They must total 100%. Equal priorities do not give equal influence when the financial totals have different sizes.")


def read_uploaded(files):
    if sum(f.size for f in files.values() if f is not None) > 8_000_000:
        raise ValueError("Your files total more than 8 MB. Reduce them to 8,000,000 bytes combined.")
    values = {}
    for key, f in files.items():
        try:
            values[key] = f.getvalue().decode("utf-8-sig") if f is not None else ""
        except UnicodeDecodeError:
            raise ValueError(f"Save the {key} file as UTF-8 CSV/JSON and upload it again.") from None
        if f is not None and not values[key].strip():
            raise ValueError(f"The {key} file is empty. Upload a file containing data.")
    return values


def planning_controls():
    with st.sidebar:
        st.header("Build a promotion plan")
        mode = st.radio("1 · Choose your data", ["Explore sample business", "Use my own data"], key="data_mode")
        files = dict(history=None, offers=None, locks=None)
        if mode == "Explore sample business":
            st.caption("Start here if you are new. The fictional business has 8 product groups, 3 manufacturers and 12 planning weeks.")
        else:
            st.info("Upload sales history and future offers together. Add fixed commitments when competitor discounts are eligible.")
            files["history"] = st.file_uploader("Weekly sales history · CSV", type="csv", max_upload_size=8,
                help="One observed row per product group and week. At least 12 historical weeks.", key="history_upload")
            files["offers"] = st.file_uploader("Eligible future offers · CSV", type="csv", max_upload_size=8,
                help="One row per available product, week and offer; include Base for every product-week.", key="offers_upload")
            files["locks"] = st.file_uploader("Fixed commitments · JSON", type="json", max_upload_size=8,
                help='Rows such as ["P069-Cola-600ml", 2, "10% Off"]. Week 1 is the earliest date in your offers file.', key="locks_upload")
            st.caption("8 MB combined application limit (8,000,000 bytes). The per-file widget limit is 8 MB.")
        st.divider()
        st.subheader("2 · Set promotion limits")
        st.caption("One slot = one product group on an offer for one week. Base means regular price and uses no slot. Limits include fixed competitor promotions.")
        primary = st.number_input("Main plan · maximum total slots", min_value=0, value=25, key="main_cap",
                                  help="Across all manufacturers and all planning weeks. This is a maximum, not a target to fill.")
        compare = st.checkbox("Compare two other limits", value=True, key="compare_caps")
        caps = [primary]
        if compare:
            caps += [st.number_input("Comparison plan · total slots", 0, value=16, key="second_cap"),
                     st.number_input("Stress-test plan · total slots", 0, value=8, key="third_cap")]
            st.caption("The sample's cap 8 deliberately demonstrates an impossible plan: 9 competitor promotions are already fixed.")
        with st.expander("Capacity & promotion timing"):
            owner_cap = st.number_input("Maximum PepsiCo slots · whole horizon", 0, value=16, key="own_cap")
            weekly = st.number_input("Maximum slots in any one week · all manufacturers", 0, value=3, key="weekly_cap")
            minimum = st.number_input("Shortest PepsiCo promotion block · weeks", 1, value=2, key="min_block")
            maximum = st.number_input("Longest PepsiCo promotion block · weeks", 1, value=3, key="max_block")
            spacing = st.number_input("Regular-price weeks between PepsiCo blocks", 0, value=1, key="gap")
            st.caption("Example: 2–3 weeks means a promotion must run for 2 or 3 consecutive weeks. The discount can change within a block. A one-week gap means at least one Base week before the next block.")
        with st.expander("Funding & minimum financial outcomes"):
            budget = st.number_input("Maximum PepsiCo promotion funding · ₹", min_value=0, value=50000, key="budget")
            p_floor = st.number_input("Minimum PepsiCo margin · %", 0, 100, 25, key="p_floor")
            r_floor = st.number_input("Minimum retailer margin · %", 0, 100, 23, key="r_floor")
            share = st.number_input("Minimum PepsiCo share of retail revenue · %", 0, 100, 45, key="share")
            st.caption("Margin % = margin ₹ ÷ revenue ₹, measured across the complete plan. Revenue share uses retailer sales of PepsiCo products. Funding is a spending ceiling, not a cost-minimization objective.")
        with st.expander("Financial priorities · optional"):
            st.write("What should the optimizer favour?")
            weights = [st.number_input(label, 0, 100, 25, key=key) for label, key in (
                ("PepsiCo revenue priority · %", "weight_pr"), ("PepsiCo margin priority · %", "weight_pm"),
                ("Retailer revenue priority · %", "weight_rr"), ("Retailer margin priority · %", "weight_rm"))]
            st.caption(f"Total priority: {sum(weights)}% · required: 100%")
            priority_caption()
        inputs = {"caps": " ".join(str(x) for x in caps), "pepsi-cap": str(owner_cap), "weekly-cap": str(weekly),
                  "budget": str(budget), "pepsi-floor": str(p_floor / 100), "retailer-floor": str(r_floor / 100),
                  "share-floor": str(share / 100), "min-duration": str(minimum), "max-duration": str(maximum),
                  "spacing": str(spacing), "weights": " ".join(str(w / 100) for w in weights)}
        issue = None
        try:
            inputs.update(read_uploaded(files))
            parse_settings(inputs)
            if mode == "Use my own data" and not (inputs["history"] and inputs["offers"]):
                raise ValueError("Upload both sales history and future offers before generating a custom plan.")
        except ValueError as error:
            issue = str(error)
        pending = signature(dict(inputs, mode=mode))
        run = st.button("3 · Generate promotion plans", type="primary", width="stretch")
        st.caption("Allow up to 60 seconds of solver search per scenario, plus forecasting and setup. The whole request has a 210-second limit.")
        if run:
            if issue:
                st.error(issue)
            else:
                try:
                    with st.status("Preparing your promotion plans…", expanded=True) as progress:
                        st.write("Checking inputs, training the demand forecast, and searching for valid calendars. Previous results remain available if the request fails.")
                        result = solve(inputs)
                        result["run_info"]["build"] = BUILD
                        st.session_state.planner_result = result
                        st.session_state.applied_signature = pending
                        progress.update(label="Plans ready — review the results below", state="complete", expanded=False)
                except (TimeoutError, TimeoutExpired):
                    st.error("The complete request exceeded 210 seconds. Try one scenario or fewer planning weeks. Your previous results are still displayed.")
                except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
                    st.error(f"Could not generate plans: {error} Your previous results are still displayed.")
        if st.button("Show saved example plans", width="stretch"):
            st.session_state.planner_result = load_sample()
            st.session_state.applied_signature = None
        st.divider()
        with st.expander("Sample files & column guide"):
            st.caption("Download these files to see the exact expected structure. Custom manufacturers use owned=1 for PepsiCo/focal manufacturer and owned=0 for competitors.")
            for name in ("history.csv", "offers.csv", "locks.json"):
                path = ROOT / "data" / name
                if path.exists():
                    st.download_button(f"Download {name}", path.read_bytes(), name, key=f"sample_{name}")
            st.caption("The full input guide is in the Help & data guide tab.")
        return pending


def metric_chart(comparison, field, money=False):
    return alt.Chart(comparison).mark_bar(cornerRadiusEnd=4, size=42, color=BLUE).encode(
        x=alt.X("Scenario:N", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{field}:Q", title=None, scale=alt.Scale(zero=True)),
        tooltip=["Scenario:N", alt.Tooltip(f"{field}:Q", format=",.2f" if money else ",.0f")]).properties(height=220)


def explain_status(scenario):
    status = scenario["status"]
    if "FEASIBLE" in status and "INFEASIBLE" not in status:
        st.info("This calendar meets the model's rules, but the solver has not proved that its score is the highest possible. A higher-scoring calendar may exist. This is not caused by a requirement to minimize funding.")
    elif "OPTIMAL" in status:
        st.success("The solver proved this plan has the best objective score for this scenario's inputs and rules, within numerical tolerances. Forecasts are estimates, so actual sales may differ.")
    metrics = scenario.get("metrics", {})
    if "Relative optimality gap" in metrics:
        st.caption(f"Solver search: {metrics['Solver seconds']:.1f} seconds · remaining relative bound gap: {metrics['Relative optimality gap']:.2%}. This is an optimization bound, not forecast error.")
    elif "calendar" in scenario:
        st.caption("This saved example does not include solver runtime, objective bound or optimality gap.")


def overview(data, calendars, committed, settings):
    scenarios = data["scenarios"]
    st.subheader("Compare the plans")
    st.write("Choose a plan by its financial outcomes and business limits. Spending less on promotions is a trade-off; it is not the model's main objective.")
    for col, (cap, scenario) in zip(st.columns(len(scenarios)), scenarios.items()):
        with col, st.container(border=True):
            st.markdown(f"### Limit {cap} slots")
            st.write(solver_label(scenario["status"]))
            frame = calendars.get(cap)
            if frame is None:
                if committed > int(cap):
                    st.warning(f"{committed} fixed competitor slots already exceed this limit.")
                    st.caption(f"Use at least {committed} total slots to clear this conflict; other rules can still make a plan infeasible.")
                else:
                    st.caption("No usable calendar. Review funding, minimum margins, capacity and fixed commitments. Other solver failures are not proof of infeasibility.")
                continue
            metrics = scenario["metrics"]
            a = frame.offer.ne("Base")
            own = int((a & frame.owner.eq("PepsiCo")).sum())
            st.metric("Objective score", f"{metrics['Weighted score']:,.0f}", help="Weighted sum of four financial ₹ totals; this is not profit or a percentage.")
            st.caption(f"{int(a.sum())} slots used: {own} PepsiCo + {int(a.sum()) - own} competitor")
            st.metric("Promotion funding", f"₹{metrics['Trade spend']:,.0f}")
            st.metric("Forecast units · all products", f"{metrics['Forecast volume']:,.0f}")
    usable = [(cap, scenario) for cap, scenario in scenarios.items() if cap in calendars]
    if not usable:
        st.info("No usable plan is available. Adjust conflicting rules and generate plans again. No financial recommendation is made for an unusable result.")
        return
    best_cap, best = max(usable, key=lambda item: item[1]["metrics"]["Weighted score"])
    st.info(f"Highest score found among these plans: limit {best_cap}, score {best['metrics']['Weighted score']:,.2f}. "
            + ("Its own optimum is not yet proven." if "FEASIBLE" in best["status"] else "Its scenario optimum is proven.")
            + " Review the calendar and financial outcomes before choosing it.")
    comparison = pd.DataFrame([{"Scenario": f"Limit {cap}", **s["metrics"]} for cap, s in usable])
    if len(usable) >= 2:
        high, low = usable[0], usable[-1]
        h, l = high[1]["metrics"], low[1]["metrics"]
        st.write(f"**Limit {low[0]} versus limit {high[0]}:** funding difference ₹{l['Trade spend'] - h['Trade spend']:+,.0f}; "
                 f"forecast-unit difference {l['Forecast volume'] - h['Forecast volume']:+,.0f}; "
                 f"objective-score difference {l['Weighted score'] - h['Weighted score']:+,.2f}.")
    cols = st.columns(2)
    for col, field, title in ((cols[0], "Weighted score", "Financial objective · higher is preferred"),
                              (cols[1], "Trade spend", "Promotion funding · must stay within budget")):
        with col:
            st.markdown(f"**{title}**")
            st.altair_chart(metric_chart(comparison, field, True), width="stretch")
    st.markdown("#### Financial comparison")
    st.dataframe(comparison.set_index("Scenario")[list(FINANCIALS)].rename(columns=FINANCIALS).round(2), width="stretch")
    st.caption("Forecast units cover all selected product-weeks, including regular-price Base sales and competitors. Objective score is a weighted financial measure; it is not total profit or incremental sales.")
    st.markdown("#### Where promotion slots are used")
    rows = []
    for cap in scenarios:
        if cap in calendars:
            active = calendars[cap].query("offer != 'Base'")
            rows += [{"Scenario": f"Limit {cap}", "Owner": owner, "Slots": int(active.owner.eq(owner).sum()), "Order": i}
                     for i, owner in enumerate(("Competitors", "PepsiCo"))]
        elif committed:
            rows.append({"Scenario": f"Limit {cap}", "Owner": "Fixed competitors · no valid plan", "Slots": committed, "Order": 0})
    if rows:
        labels = [f"Limit {cap}" for cap in scenarios]
        bars = alt.Chart(pd.DataFrame(rows)).mark_bar(size=24).encode(
            y=alt.Y("Scenario:N", sort=labels, title=None), x=alt.X("Slots:Q", title="Product-weeks on promotion"),
            color=alt.Color("Owner:N", scale=alt.Scale(domain=["Competitors", "PepsiCo", "Fixed competitors · no valid plan"], range=[GRAY, BLUE, RED])),
            order="Order:Q", tooltip=["Scenario", "Owner", "Slots"])
        limits = alt.Chart(pd.DataFrame({"Scenario": labels, "Limit": [int(c) for c in scenarios]})).mark_tick(color="#142342", thickness=3, size=30).encode(y=alt.Y("Scenario:N", sort=labels), x="Limit:Q")
        st.altair_chart((bars + limits).properties(height=max(100, 45 * len(labels))), width="stretch")
        st.caption("Ticks mark the total limits. A red bar shows fixed commitments only; it is not a usable promotion calendar.")


def calendar_view(data, calendars, committed):
    scenarios = data["scenarios"]
    st.subheader("Your weekly promotion action plan")
    usable = list(calendars)
    default = max(usable, key=lambda c: scenarios[c]["metrics"]["Weighted score"]) if usable else next(iter(scenarios))
    cap = st.selectbox("Plan to review", list(scenarios), index=list(scenarios).index(default), format_func=lambda x: f"Total limit: {x} promotion slots")
    scenario = scenarios[cap]
    st.write(solver_label(scenario["status"]))
    if cap not in calendars:
        st.warning(f"{committed} fixed competitor promotions exceed the limit of {cap}." if committed > int(cap)
                   else "No usable calendar was returned. Review the scenario status and business limits, then generate plans again.")
        return
    explain_status(scenario)
    frame = calendars[cap]
    owner = st.radio("Whose products do you want to see?", ["PepsiCo", "All", "Competitors"], horizontal=True)
    view = frame if owner == "All" else frame[frame.owner.eq(owner)]
    if view.empty:
        st.info("No product groups match this selection.")
        return
    st.caption("Base = sell at regular price. A coloured offer cell means a promotion. A dot marks an assignment that was already committed.")
    groups = sorted(view.group.unique())
    names = sorted(frame.offer.unique(), key=lambda x: (x != "Base", x))
    palette = {"Base": "#e3e9f1", "10% Off": "#85aef2", "20% Off": BLUE}
    colors = [palette.get(n, ["#137d74", "#a55b21", "#8154a0"][i % 3]) for i, n in enumerate(names)]
    chart = alt.Chart(view).mark_rect(stroke="white", strokeWidth=1).encode(
        x=alt.X("week:O", title="Planning week", sort="ascending", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("group:N", title=None, sort=groups, axis=alt.Axis(labelLimit=240)),
        color=alt.Color("offer:N", title="Weekly offer", scale=alt.Scale(domain=names, range=colors)),
        tooltip=[alt.Tooltip("group:N", title="Product group"), alt.Tooltip("week_start:N", title="Week starting"), "offer:N",
                 alt.Tooltip("forecast_units:Q", title="Expected units", format=",.1f"), "owner:N", "commitment:N"])
    fixed = alt.Chart(view[view.commitment.eq("Fixed commitment") & view.offer.ne("Base")]).mark_point(filled=True, size=35, color="#142342").encode(x=alt.X("week:O", sort="ascending"), y=alt.Y("group:N", sort=groups))
    st.altair_chart((chart + fixed).properties(height=min(700, max(150, len(groups) * 38))), width="stretch")
    st.markdown("#### What to implement each week")
    st.caption("This list shows promotions only for the owner filter above. The full calendar also includes regular-price weeks.")
    week = st.selectbox("Week", ["All weeks", *sorted(view.week.unique())], format_func=lambda w: "All weeks" if w == "All weeks" else f"Week {w} · {view.loc[view.week.eq(w), 'week_start'].iloc[0]}")
    actions = view[view.offer.ne("Base")]
    if week != "All weeks":
        actions = actions[actions.week.eq(week)]
    actions = actions.sort_values(["week", "group"])
    labels = {"group": "Product group", "week": "Week", "week_start": "Week starting", "offer": "Offer to run",
              "forecast_units": "Expected units", "owner": "Owner", "commitment": "Decision status"}
    if actions.empty:
        st.info("No promotions in this selection. Follow the Base (regular-price) calendar.")
    else:
        st.dataframe(actions[["week_start", "week", "group", "offer", "forecast_units", "commitment"]].rename(columns=labels).round({"Expected units": 1}), hide_index=True, width="stretch")
    st.download_button("Download this filtered promotion action list · CSV", actions.rename(columns=labels).to_csv(index=False), f"promotion_actions_{owner.lower()}_cap_{cap}.csv", "text/csv")
    st.download_button("Download full calendar · all products and weeks", frame.to_csv(index=False), f"calendar_cap_{cap}.csv", "text/csv")
    with st.expander("Inspect all calendar rows in this view"):
        st.dataframe(view.rename(columns=labels).round({"Expected units": 1}), hide_index=True, width="stretch")
    st.markdown("#### Before executing the plan")
    st.write("1. Confirm the product groups, offer terms and week-start dates with the retailer.\n2. Confirm stock availability and funding using your business processes.\n3. Obtain the required business approval, share the calendar, and monitor actual sales against the forecast.")
    st.caption("This app recommends a calendar. It does not check inventory, approve spending or activate offers in store systems.")


def validation_view(data, calendars, locks, settings):
    st.subheader("Check forecast reliability and business rules")
    st.write("Forecast checks measure prediction error. Calendar checks measure whether the proposed plan obeys the business rules. These answer different questions.")
    f = pd.DataFrame(data.get("forecast_holdout", []))
    if not f.empty:
        f[["units", "forecast_units", "baseline_units"]] = f[["units", "forecast_units", "baseline_units"]].apply(pd.to_numeric)
        wape, mape = forecast_errors(f, "forecast_units")
        baseline, _ = forecast_errors(f, "baseline_units")
        cols = st.columns(3)
        cols[0].metric("LightGBM WAPE · lower is better", f"{wape:.2f}%" if wape is not None else "Undefined")
        cols[1].metric("Simple baseline WAPE", f"{baseline:.2f}%" if baseline is not None else "Undefined")
        cols[2].metric("LightGBM MAPE · positive actuals", f"{mape:.2f}%" if mape is not None else "Undefined")
        st.caption("WAPE = total absolute error ÷ total actual units. MAPE averages percentage errors only where actual sales are positive. Neither is an accuracy percentage or a guarantee of future sales. The baseline uses each product group's training-only median.")
        h = data.get("run_info", {}).get("history", {})
        if h:
            st.info(f"Time-based evaluation: {h['train_weeks']} earlier weeks for training; {h['test_weeks']} later weeks for validation ({h['test_start']} to {h['test_end']}).")
        rows = []
        for offer, subset in [("All offers", f), *f.groupby("offer")]:
            a, b = forecast_errors(subset, "forecast_units")
            c, _ = forecast_errors(subset, "baseline_units")
            rows.append({"Offer": offer, "Rows": len(subset), "LightGBM WAPE (%)": a, "MAPE (%)": b, "Baseline WAPE (%)": c})
        with st.expander("Forecast error by offer"):
            st.dataframe(pd.DataFrame(rows).round(2), hide_index=True, width="stretch")
        if "week_start" in f:
            series = f.groupby("week_start")[["units", "forecast_units", "baseline_units"]].sum().reset_index()
            series = series.rename(columns={"units": "Actual sales", "forecast_units": "LightGBM forecast", "baseline_units": "Simple baseline"}).melt("week_start", var_name="Series", value_name="Units")
            st.altair_chart(alt.Chart(series).mark_line(point=True).encode(x=alt.X("week_start:T", title="Validation week"), y="Units:Q", color="Series:N", tooltip=["week_start:T", "Series:N", alt.Tooltip("Units:Q", format=",.1f")]).properties(height=260), width="stretch")
        st.download_button("Download validation data · actual, forecast and baseline", f.to_csv(index=False), "forecast_holdout.csv", "text/csv")
    st.markdown("#### Independent calendar checks")
    st.caption("These checks recalculate the displayed calendar's business rules. They do not mean that every test case in the Notion test plan has been executed. Demand interpolation is checked by the solver formulation, not independently reconstructed here.")
    for cap, frame in calendars.items():
        checks = calendar_checks(frame, data["offers"], locks, settings, cap, data["scenarios"][cap]["metrics"])
        passed = checks.Result.eq("Pass").all()
        with st.expander(f"Limit {cap} · {'all displayed checks pass' if passed else 'needs attention'}"):
            st.dataframe(checks, hide_index=True, width="stretch")
            st.download_button(f"Download checks for limit {cap}", checks.to_csv(index=False), f"checks_cap_{cap}.csv", "text/csv")
    if not calendars:
        st.info("A usable calendar is needed before its business rules can be checked.")


def run_details(data, settings):
    info = data.get("run_info", {})
    with st.expander("Applied settings & run record"):
        st.write(f"**Results source:** {info.get('source', 'Not recorded')}")
        st.write(f"**Run time (UTC):** {info.get('created_at', 'Not recorded')}")
        st.caption(info.get("note", ""))
        st.table(pd.DataFrame([
            ("Total slot limits", ", ".join(str(x) for x in settings["caps"])),
            ("PepsiCo / weekly slot limits", f"{settings['pepsi-cap']:g} / {settings['weekly-cap']:g}"),
            ("PepsiCo block length / Base gap", f"{settings['min-duration']:g}–{settings['max-duration']:g} weeks / {settings['spacing']:g} weeks"),
            ("Promotion funding limit", f"₹{settings['budget']:,.0f}"),
            ("Minimum PepsiCo / retailer margins", f"{settings['pepsi-floor']:.0%} / {settings['retailer-floor']:.0%}"),
            ("Minimum PepsiCo retail-revenue share", f"{settings['share-floor']:.0%}"),
            ("Priorities: PepsiCo revenue, margin; retailer revenue, margin", " / ".join(f"{w:.0%}" for w in settings["weights"]))
        ], columns=["Business setting", "Value used for these results"]))
        st.caption(f"Interface build: {BUILD}. New runs record an input fingerprint and solver diagnostics. The saved original example has no recorded historical runtime or deployment revision.")
        st.download_button("Download results and applied settings · JSON", json.dumps(data, indent=2, default=str), "promoai_run_record.json", "application/json")


def help_view():
    st.subheader("Start here — no optimization background needed")
    st.write("**Your decision:** Which product groups should PepsiCo promote, which offer should each receive, and in which week?")
    st.write("**First visit:** Choose Explore sample business. Open Decision summary to compare the saved plans, then Promotion calendar to see the weekly actions. Change business rules in the sidebar and select Generate promotion plans to calculate a new plan.")
    st.table(pd.DataFrame([
        ("Product promotion group (PPG)", "Products managed under one promotion decision. The sample labels include manufacturer, product and pack size."),
        ("Base", "Regular-price sales; no promotion slot is used."),
        ("Slot", "One product group on promotion for one week. Two groups for three weeks use six slots."),
        ("Fixed commitment", "An agreed weekly assignment the optimizer must keep, including any committed Base weeks."),
        ("Forecast units", "Expected sales under the selected calendar. Fractional units are valid expectations, not an instruction to sell part of a pack."),
        ("Promotion funding / trade spend", "PepsiCo's modeled contribution to promotion costs. It is limited by the funding budget."),
        ("Objective score", "A weighted sum of manufacturer and retailer revenue and margin. Higher is preferred within the same settings. It is not profit."),
        ("Valid but unproven", "All model rules are met, but a higher-scoring solution may exist."),
        ("Infeasible", "No calendar satisfies all the supplied rules together; at least one conflict must be resolved.")
    ], columns=["Term", "In everyday language"]))
    st.markdown("#### How a plan is built")
    st.write("**History and eligible offers → LightGBM demand estimates → Google OR-Tools / SCIP calendar optimization → business review and implementation.**")
    st.write("The optimizer compares complete calendars, including how other same-segment product discounts affect demand. It maximizes the weighted financial score while respecting limits. Funding and sales units are not separate minimization/maximization objectives.")
    with st.expander("Technical example · why forecast demand can change"):
        st.write("Suppose a Cola offer has fixed forecasts of 1,000 units at 5% average peer discount and 900 units at 10%. At 7.5%, the MILP interpolates between neighbouring points.")
        st.latex(r"0.5(1000)+0.5(900)=950\ \text{expected units}")
        st.write("LightGBM supplies five fixed pressure points per eligible offer before solving. SCIP selects offers and adjacent-interval weights. All totals use unrounded expected units.")
    st.markdown("#### Prepare your own business data")
    st.caption("Use UTF-8 CSVs with the exact sample column names. The manufacturer marked owned=1 is labelled PepsiCo in this case prototype. Keep its identity consistent across your upload.")
    requirements = [
        ("history.csv", "week_start, group, segment, offer, units, discount, peer_discount, shelf_price, holiday", "One observed offer per product-week; at least 12 historical weeks. Include training examples for each future product–offer combination."),
        ("offers.csv", "week_start, group, segment, offer, owned, discount, shelf_price, holiday, pepsi_unit_revenue, pepsi_unit_margin, retail_unit_revenue, retail_unit_margin, trade_spend_per_unit", "One eligible option per product–week–offer. Include Base for every product-week. Future dates must be consecutive weekly dates after history."),
        ("locks.json", '[["group", week_number, "offer"], ...]', "Use planning week numbers starting at 1. Fix a competitor assignment wherever a discounted competitor option is eligible. Identical duplicates are counted once; conflicting assignments are rejected.")]
    for name, columns, rule in requirements:
        with st.expander(name):
            st.code(columns, language=None)
            st.write(rule)
            path = ROOT / "data" / name
            if path.exists():
                st.download_button(f"Get {name} template", path.read_bytes(), name, key=f"guide_{name}")
                if name.endswith("csv"):
                    st.dataframe(pd.read_csv(path).head(3), hide_index=True, width="stretch")
                else:
                    st.json(json.loads(path.read_text())[:3])
    st.caption("Dates: YYYY-MM-DD. Discounts: fractions such as 0.10. holiday and owned: 0 or 1. Money: ₹ per unit, using consistent business definitions. Competitor PepsiCo revenue, margin and funding must be zero. Negative sales, missing fields and invalid eligibility are rejected.")
    st.markdown("#### Scope and limitations")
    st.write("This is a decision-support prototype using synthetic pilot data. LightGBM extends the proposal's supplied forecasts. PricingAI, stock planning, business approvals and in-store execution are outside scope. Real-data forecast accuracy and business uplift have not been established.")
    st.markdown(f"[Read the project report]({REPORT}) · [Read the case paper]({PAPER}) · [Source code](https://github.com/yashkishoresingh16-del/PromoAI-Planner_Final)")


def main():
    st.set_page_config(page_title="PromoAI · Promotion planning", page_icon="📊", layout="wide")
    st.markdown("""<style>
.block-container {padding-top:2.4rem; padding-bottom:3rem; max-width:1450px;}
[data-testid="stSidebar"] .block-container {padding-top:1.5rem;}
h1 {letter-spacing:-.025em;} h2,h3 {letter-spacing:-.01em;}
[data-testid="stMetricValue"] {font-size:1.65rem;}
[data-testid="stVerticalBlock"] {gap:1rem;}
</style>""", unsafe_allow_html=True)
    if "planner_result" not in st.session_state:
        try:
            st.session_state.planner_result = load_sample()
            st.session_state.applied_signature = None
        except (OSError, ValueError, KeyError) as error:
            st.error("The saved example files could not be loaded. Restore dist/demo.json, dist/forecast_holdout.csv and data/history.csv in the repository, then reload the app.")
            st.stop()
    pending = planning_controls()
    data = st.session_state.planner_result
    settings = parse_settings(data.get("run_info", {}).get("settings", DEFAULTS))
    owned = {row["group"] for row in data["catalog"] if str(row["owned"]) == "1"}
    locks = {(g, int(w), o) for g, w, o in data["locks"]}
    committed = sum(g not in owned and o != "Base" for g, _, o in locks)
    data["scenarios"] = dict(sorted(data["scenarios"].items(), key=lambda item: int(item[0]), reverse=True))
    calendars = {cap: calendar_frame(s, owned, locks) for cap, s in data["scenarios"].items() if "calendar" in s}
    st.title("PromoAI Promotion Planner")
    st.write("Decide **what to promote, which offer to use, and when to run it**—then review the cost, expected sales and financial outcomes.")
    source = data.get("run_info", {}).get("source", "Unknown source")
    st.caption(f"{source} · One retailer · {len(data['catalog'])} product groups · {len({o['week_start'] for o in data['offers']})} planning weeks")
    if st.session_state.applied_signature is None:
        st.info("You are viewing saved synthetic example plans. Sidebar edits do not change these results until you select Generate promotion plans. New to the app? Open Help & data guide.")
    elif pending != st.session_state.applied_signature:
        st.warning("Settings or files have changed. The results below still belong to the previous run. Select Generate promotion plans to apply your changes, or inspect Applied settings & run record.")
    st.caption("1 · Set data and business rules in the sidebar     →     2 · Generate plans     →     3 · Compare outcomes and download the weekly action list")
    run_details(data, settings)
    summary, calendar, validation, help_tab = st.tabs(["Decision summary", "Promotion calendar", "Forecast & rule checks", "Help & data guide"])
    with summary:
        overview(data, calendars, committed, settings)
    with calendar:
        calendar_view(data, calendars, committed)
    with validation:
        validation_view(data, calendars, locks, settings)
    with help_tab:
        help_view()
    st.caption(f"PromoAI · Group 09 · IIM Amritsar · Build {BUILD}")


if __name__ == "__main__":
    main()
