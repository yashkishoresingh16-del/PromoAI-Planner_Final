"""Read-only reporting and independent checks for the promotion planner."""
import hashlib
import json
import math

import pandas as pd

BUILD = "2026.11.29-guided-planner"
DEFAULTS = {"caps": "25 16 8", "pepsi-cap": "16", "weekly-cap": "3", "budget": "50000",
            "pepsi-floor": "0.25", "retailer-floor": "0.23", "share-floor": "0.45",
            "min-duration": "2", "max-duration": "3", "spacing": "1",
            "weights": "0.25 0.25 0.25 0.25"}
FINANCIALS = {"PepsiCo revenue": "PepsiCo revenue (₹)", "PepsiCo margin": "PepsiCo margin (₹)",
              "Retailer revenue": "Retailer revenue (₹)", "Retailer margin": "Retailer margin (₹)",
              "Trade spend": "Promotion funding (₹)", "Forecast volume": "Forecast units · all products",
              "Weighted score": "Objective score"}
MONEY_FIELDS = ["pepsi_unit_revenue", "pepsi_unit_margin", "retail_unit_revenue",
                "retail_unit_margin", "trade_spend_per_unit"]


def signature(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def parse_settings(inputs):
    """Validate controls before starting a training/solver subprocess."""
    values = {k: inputs.get(k, v) for k, v in DEFAULTS.items()}
    try:
        caps = [int(x) for x in str(values["caps"]).split()]
        weights = [float(x) for x in str(values["weights"]).split()]
        result = {k: float(v) for k, v in values.items() if k not in ("caps", "weights")}
    except (ValueError, TypeError):
        raise ValueError("Use whole numbers for promotion limits and numbers for business settings.") from None
    if not 1 <= len(caps) <= 3 or any(x < 0 for x in caps) or len(set(caps)) != len(caps):
        raise ValueError("Choose one to three different, nonnegative promotion limits.")
    if len(weights) != 4 or any(not math.isfinite(x) or x < 0 for x in weights) or not math.isclose(sum(weights), 1, abs_tol=1e-6):
        raise ValueError("The four financial priorities must add up to 100%.")
    if not all(math.isfinite(x) for x in result.values()):
        raise ValueError("Business settings must contain finite numbers.")
    for key in ("pepsi-cap", "weekly-cap", "min-duration", "max-duration", "spacing"):
        if result[key] != int(result[key]) or result[key] < 0:
            raise ValueError("Promotion counts, block lengths and Base gaps must be nonnegative whole numbers.")
    if not 1 <= result["min-duration"] <= result["max-duration"]:
        raise ValueError("The minimum promotion length must be at least 1 and no greater than the maximum.")
    if result["budget"] < 0 or any(not 0 <= result[k] <= 1 for k in ("pepsi-floor", "retailer-floor", "share-floor")):
        raise ValueError("Funding cannot be negative; margin and revenue-share percentages must be between 0 and 100.")
    return dict(result, caps=caps, weights=weights)


def calendar_frame(scenario, owned, locks):
    frame = pd.DataFrame(scenario["calendar"]).astype({"week": int, "forecast_units": float})
    frame["owner"] = frame.group.map(lambda g: "PepsiCo" if g in owned else "Competitors")
    frame["commitment"] = ["Fixed commitment" if (g, w, o) in locks else "Planner decision"
                           for g, w, o in zip(frame.group, frame.week, frame.offer)]
    return frame


def block_lengths(activity):
    blocks, gaps, last_end, i = [], [], None, 0
    while i < len(activity):
        if not activity[i]:
            i += 1
            continue
        start = i
        while i < len(activity) and activity[i]:
            i += 1
        blocks.append(i - start)
        if last_end is not None:
            gaps.append(start - last_end)
        last_end = i
    return blocks, gaps


def calendar_checks(frame, offers, locks, settings, cap, metrics):
    """Recount business constraints from the returned calendar, independent of SCIP."""
    options = pd.DataFrame(offers).copy()
    dates = sorted(options.week_start.unique())
    options["week"] = options.week_start.map({d: i + 1 for i, d in enumerate(dates)})
    options["owned"] = pd.to_numeric(options.owned)
    for key in MONEY_FIELDS:
        options[key] = pd.to_numeric(options[key])
    eligible = set(zip(options.group, options.week, options.offer))
    assigned = set(zip(frame.group, frame.week, frame.offer))
    required = {(g, w) for g, w, _ in eligible}
    active = frame.offer.ne("Base")
    own = frame.owner.eq("PepsiCo")
    rows = []

    def add(rule, actual, limit, passed):
        rows.append({"Business rule": rule, "Actual": str(actual), "Requirement": str(limit),
                     "Result": "Pass" if passed else "Needs attention"})

    add("Complete weekly calendar", len(frame), f"{len(required)} unique product-weeks",
        len(frame) == len(required) and not frame.duplicated(["group", "week"]).any()
        and set(zip(frame.group, frame.week)) == required)
    add("Eligible offers", len(assigned & eligible), "Every chosen offer must be eligible", assigned <= eligible)
    add("Fixed commitments", len(locks & assigned), f"Keep all {len(locks)} assignments", locks <= assigned)
    add("Total promotions", int(active.sum()), f"At most {cap}", active.sum() <= int(cap))
    add("PepsiCo promotions", int((active & own).sum()), f"At most {settings['pepsi-cap']:g}",
        (active & own).sum() <= settings["pepsi-cap"])
    peak = int(frame[active].groupby("week").size().max()) if active.any() else 0
    add("Promotions in any one week", peak, f"At most {settings['weekly-cap']:g}", peak <= settings["weekly-cap"])
    blocks, gaps = [], []
    for _, group in frame[own].sort_values("week").groupby("group"):
        b, g = block_lengths(group.offer.ne("Base").tolist())
        blocks.extend(b)
        gaps.extend(g)
    add("PepsiCo promotion lengths", ", ".join(str(x) for x in sorted(set(blocks))) + " weeks" if blocks else "No promotions",
        f"{settings['min-duration']:g}–{settings['max-duration']:g} weeks",
        all(settings["min-duration"] <= b <= settings["max-duration"] for b in blocks))
    add("Base weeks between PepsiCo blocks", min(gaps) if gaps else "No repeated blocks",
        f"At least {settings['spacing']:g}", all(g >= settings["spacing"] for g in gaps))
    # Do not manufacture financial passes if joins/eligibility fail.
    if assigned <= eligible and not frame.duplicated(["group", "week"]).any():
        merged = frame.merge(options, on=["group", "week", "offer"], validate="one_to_one", suffixes=("", "_input"))
        totals = [(merged.forecast_units * merged[k]).sum() for k in MONEY_FIELDS]
        pr, pm, rr, rm, spend = totals
        add("Promotion funding", f"₹{spend:,.2f}", f"At most ₹{settings['budget']:,.2f}", spend <= settings["budget"] + .01)
        for name, numerator, denominator, threshold in (
            ("PepsiCo margin", pm, pr, settings["pepsi-floor"]),
            ("Retailer margin", rm, rr, settings["retailer-floor"]),
            ("PepsiCo retail-revenue share", (merged.loc[merged.owned.eq(1), "forecast_units"]
             * merged.loc[merged.owned.eq(1), "retail_unit_revenue"]).sum(), rr, settings["share-floor"]),
        ):
            add(name, f"{numerator / denominator:.1%}" if denominator else "No revenue",
                f"At least {threshold:.1%}", numerator - threshold * denominator >= -.01)
        expected = [metrics[k] for k in list(FINANCIALS)[:5]]
        discrepancy = max(abs(a - b) for a, b in zip(totals, expected))
        add("Financial totals reconcile", f"₹{discrepancy:,.4f} maximum difference", "Within ₹0.01", discrepancy <= .01)
        score = sum(w * total for w, total in zip(settings["weights"], totals[:4]))
        add("Objective score reconciles", f"{score:,.2f}", "Matches the chosen financial priorities",
            abs(score - metrics["Weighted score"]) <= .01)
    return pd.DataFrame(rows)


def forecast_errors(frame, field):
    actual = frame.units.sum()
    wape = float((frame.units - frame[field]).abs().sum() / actual * 100) if actual else None
    positive = frame.units.gt(0)
    mape = float(((frame.loc[positive, "units"] - frame.loc[positive, field]).abs()
                  / frame.loc[positive, "units"]).mean() * 100) if positive.any() else None
    return wape, mape
