# Deploy PromoAI to Streamlit Community Cloud

Extract this package. Put the contents of the extracted folder in the root of a
GitHub repository, preserving the data/ and dist/ folders. The entry point is
streamlit_app.py. app.py supplies the live solver interface.

At https://share.streamlit.io choose Create app and deploy from your GitHub
repository. Choose its main branch and streamlit_app.py as the file path.
Under Advanced settings select Python 3.12. No app secrets are required.
After deployment, open the URL in an incognito window to check viewer access.

For a local test on Windows:
    py -m pip install -r requirements.txt
    py -m streamlit run streamlit_app.py

## Update an existing deployment

Keep the existing GitHub repository, branch, and Streamlit entry point. Replace
streamlit_app.py, app.py, requirements.txt, and dist/demo.json with the versions
from this package. Add dist/forecast_holdout.csv and .streamlit/config.toml,
preserving those paths. Commit the changes to the deployed branch, then reload
the existing Streamlit URL once the deployment updates.

The app opens with saved synthetic pilot results. To rerun the included sample,
leave the upload fields blank and select Run scenarios in the sidebar. Use
Restore pilot results to return to the saved scenarios. The saved cap-25 result
is feasible with optimality unproven. Cap 16 is optimal and cap 8 is infeasible.

For a public classroom deployment, use synthetic data. Control repository
and app access before uploading confidential business information.

## Guided interface release (29 November 2026)

Use `streamlit_app.py` as the entry point. Keep `planner_insights.py` alongside `app.py` and `PromoAI_Model.py`; all three modules are required. Install the updated requirements (Streamlit 1.55 or later). The eight-MB uploader setting is per widget; the wrapper additionally enforces an 8,000,000-byte combined limit.

The initial sample results remain the original saved references. Generate a new plan to obtain fresh solver diagnostics and a downloadable run record. All four tabs, sample/custom data selection and the filtered action-list export are provided by the guided Streamlit interface. `test_planner.py` and `VALIDATION.md` contain the executed regression checks and their limits.
