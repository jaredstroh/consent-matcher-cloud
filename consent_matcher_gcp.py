"""
Consent matcher - reads patients + consents from a Google Cloud Storage bucket,
flags consent problems, and writes the results back to the same bucket.

ALL DATA IS SYNTHETIC - never point this at real patient data without approval.

Setup (once):
    gcloud auth application-default login
    python -m pip install google-cloud-storage pandas

Run:
    python consent_matcher_gcp.py
"""
import io
from datetime import date

import pandas as pd
from google.cloud import storage

# --- Where the data lives -------------------------------------------------
PROJECT_ID = "jared-fake-data-2026"
BUCKET = "jared-fake-data-2026"
PATIENTS_FILE = "fake_patients.csv"
CONSENTS_FILE = "fake_consents.csv"
RESULTS_FILE = f"consent_flags_{date.today().isoformat()}.csv"

EXPIRING_SOON_DAYS = 30

client = storage.Client(project=PROJECT_ID)
bucket = client.bucket(BUCKET)


# --- 1. READ from the cloud (this replaces pd.read_csv on a local path) ---
def read_csv_from_blob(name):
    data = bucket.blob(name).download_as_bytes()
    return pd.read_csv(io.BytesIO(data), dtype=str).fillna("")


patients = read_csv_from_blob(PATIENTS_FILE)
consents = read_csv_from_blob(CONSENTS_FILE)
print(f"Read {len(patients)} patients and {len(consents)} consents from bucket '{BUCKET}'")


# --- 2. MATCH (same logic you'd run on local files) -----------------------
today = pd.Timestamp(date.today())
patients["full_name"] = (patients["first_name"] + " " + patients["last_name"]).str.upper()
consents["name_on_form_u"] = consents["name_on_form"].str.upper()

merged = patients.merge(consents, how="left", left_on="cin", right_on="cin_on_form")

flags = []
for _, r in merged.iterrows():
    issues = []
    if r["consent_id"] == "" or pd.isna(r["consent_id"]):
        issues.append("No 5055 on file (or CIN on form doesn't match)")
    else:
        if r["status"] == "Withdrawn":
            issues.append(f"Consent withdrawn {r['withdrawn_date']}")
        if r["signed_date"] == "":
            issues.append("Missing signature date")
        if r["expires_date"]:
            exp = pd.Timestamp(r["expires_date"])
            if exp < today:
                issues.append(f"Expired {r['expires_date']}")
            elif (exp - today).days <= EXPIRING_SOON_DAYS:
                issues.append(f"Expires in {(exp - today).days} days")
        if r["name_on_form_u"] != r["full_name"]:
            issues.append(f"Name mismatch: chart '{r['full_name']}' vs form '{r['name_on_form']}'")
    if issues:
        flags.append({
            "cin": r["cin"],
            "patient": r["first_name"] + " " + r["last_name"],
            "mco": r["mco"],
            "care_manager": r["care_manager"],
            "issues": "; ".join(issues),
        })

# Consents whose CIN matches no patient (likely a CIN typo on the form)
orphans = consents[~consents["cin_on_form"].isin(patients["cin"])]
for _, r in orphans.iterrows():
    flags.append({
        "cin": r["cin_on_form"],
        "patient": r["name_on_form"],
        "mco": "",
        "care_manager": "",
        "issues": "Consent CIN matches no patient - check for typo",
    })

results = pd.DataFrame(flags)


# --- 3. WRITE results back to the cloud -----------------------------------
buf = io.StringIO()
results.to_csv(buf, index=False)
bucket.blob(RESULTS_FILE).upload_from_string(buf.getvalue(), content_type="text/csv")


# --- Summary --------------------------------------------------------------
print(f"\nFlagged {len(results)} items -> uploaded '{RESULTS_FILE}' to bucket '{BUCKET}'\n")
categories = {
    "No consent / CIN mismatch": "No 5055",
    "Expired": "Expired",
    "Expiring within 30 days": "Expires in",
    "Withdrawn": "withdrawn",
    "Missing signature date": "Missing signature",
    "Name mismatch": "Name mismatch",
    "Orphan consent (CIN typo)": "matches no patient",
}
for label, needle in categories.items():
    n = results["issues"].str.contains(needle, case=False).sum() if len(results) else 0
    print(f"  {label:<28} {n:>5}")