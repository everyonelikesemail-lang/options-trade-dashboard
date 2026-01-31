# Options Trade Dashboard

Streamlit app that parses Robinhood “All Account Activity” CSV exports and builds an options-only performance dashboard.

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Deploy (Streamlit Community Cloud)
- Create a new public GitHub repo
- Upload the contents of this zip (everything inside `options-trade-dashboard/`)
- In Streamlit Cloud, create a new app pointing at:
  - Branch: `main`
  - Main file: `app.py`

## Privacy
- Uploaded CSV contents are not printed to logs.
