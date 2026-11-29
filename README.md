# PromoAI Promotion Planner

A guided Streamlit prototype for deciding which product promotion groups to promote, which eligible offers to use, and in which weeks. It supports a first-time sales user through definitions and weekly action lists, while retaining detailed financial priorities and rule checks for planners and managers.

[Live prototype](https://promoai-plannerfinal-4w8fcpgcwtkswaxm6x4axg.streamlit.app/) · [Project report](https://app.notion.com/p/PromoAI-Planner-4172a116884c806faa0fe95cb9ca350d) · [Case paper](https://drive.google.com/file/d/1fDxBtWKFjm1WLZjmLd4z2Er-jiqicRmK/view?usp=drive_link)

## Use the app

1. Choose **Explore sample business** or **Use my own data** in the sidebar.
2. Set the total promotion-slot limits and, if needed, expand the capacity, timing, funding and financial-priority controls.
3. Select **Generate promotion plans**. Allow up to 60 seconds of search per scenario, plus startup and forecasting; the request timeout is 210 seconds.
4. Read **Decision summary**, then open **Promotion calendar** for dates, offers and a downloadable action list.
5. Use **Forecast & rule checks** to inspect WAPE/MAPE, actual-versus-forecast sales and 14 independent calendar checks. Essential guidance appears beside the controls; sample files remain available in the sidebar.

The opening results are explicitly labelled **saved synthetic examples**. Sidebar edits do not apply until a new run is generated. After a new run, changing inputs produces a warning that the displayed results belong to the previous run. The run-record JSON export includes applied settings, data, results and, for new runs, time, input fingerprint and package versions. There is no persistent scenario database.

## Model and scope

LightGBM estimates demand at five peer-discount pressure points. A MILP uses adjacent-point interpolation and Google OR-Tools MPSolver with SCIP to maximize the weighted sum of PepsiCo revenue, PepsiCo margin, retailer revenue and retailer margin. Financial totals are in ₹ and are not normalized. Funding is a budget constraint; the model does not minimize trade spend or directly maximize sales units.

Rules include one eligible offer per group-week, fixed commitments, total/focal/weekly promotion caps, PepsiCo minimum and maximum promotion blocks, Base gaps, funding, aggregate margin floors and PepsiCo's retail-revenue-share floor. Timing rules apply to PepsiCo products. New usable runs export solver search seconds, objective bound and relative bound gap. The exact reason for solver termination is not exported. Optimality is interpreted under solver numerical tolerances.

The synthetic pilot uses 1 retailer, 8 PPGs, 3 manufacturers and 12 future weeks, with 1,248 history rows across 156 weeks. Of these, 137 earlier weeks train the model and 19 later weeks validate it. Manufacturer 103 represents PepsiCo; 69 and 2224 are competitors. The saved scenario limits are 25, 16 and 8; 9 competitor promotion slots are fixed. The original saved cap-25 plan is feasible but unproven; new runs can have a different status depending on the search. Real-data accuracy and business uplift are not established. Inventory, approval and store execution remain outside scope.

## Custom files

Upload UTF-8 `history.csv` and `offers.csv` together. Use `data/` for exact schemas. The app enforces **8,000,000 bytes combined** and **1–2,500 future offer rows**. Every product-week needs a Base option. Dates use YYYY-MM-DD; future weeks must be consecutive and follow history. At least 12 historical weeks and training support for every future product–offer pair are required.

`locks.json` uses `[["group", week_number, "offer"], ...]`, with planning weeks numbered from 1. Competitor assignments must be fixed wherever a discounted rival offer is eligible. Identical duplicate commitments are normalized; conflicting assignments are rejected. `owned=1` identifies the focal manufacturer labelled PepsiCo in this case prototype. Competitor PepsiCo revenue, margin and trade funding must be zero.

The full calendar export always includes all owners and all weeks. The filtered promotion-action export follows the selected owner and week and excludes Base weeks. Forecast units are expected sales, including Base and competitors; they are not incremental sales or observed outcomes. Confirm inventory, funding and business approval before implementation.

## Run locally

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

The legacy `python app.py` entry point remains available for the original local HTTP dashboard. The guided interface is `streamlit_app.py`.

## Validation

```sh
python -m unittest test_planner -v
```

See `VALIDATION.md` for the checks actually executed for the guided-interface release. These results do not imply execution of every TC-01–TC-30 test in the Notion test plan.
