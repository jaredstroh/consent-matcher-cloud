"""
Azure Function: runs the consent matcher automatically on a timer.

Reads fake_patients.csv + fake_consents.csv from Blob Storage, flags consent
problems, and writes consent_flags_<date>.csv back to the same container.

ALL DATA IS SYNTHETIC - never point this at real patient data without approval.

Local run:  func start      (Azurite must be running)
Schedule:   set by MATCHER_SCHEDULE in local.settings.json (or app settings in Azure)
"""
import io
import logging
import os
from datetime import date

import azure.functions as func
import pandas as pd
from azure.storage.blob import BlobServiceClient

app = func.FunctionApp()

CONTAINER = "fake-data"
PATIENTS_FILE = "fake_patients.csv"
CONSENTS_FILE = "fake_consents.csv"
EXPIRING_SOON_DAYS = 30


# %MATCHER_SCHEDULE% is read from settings, so you can change the schedule
# without touching code (every minute for testing, nightly for real).
@app.timer_trigger(schedule="%MATCHER_SCHEDULE%", arg_name="timer",
                   run_on_startup=False, use_monitor=False)
def nightly_consent_check(timer: func.TimerRequest) -> None:
    if timer.past_due:
        logging.warning("Timer is running late.")
    summary = run_matcher(os.environ["DATA_CONNECTION_STRING"])
    logging.info("Consent matcher finished: %s", summary)


def run_matcher(connection_string: str) -> dict:
    container = (BlobServiceClient.from_connection_string(connection_string)
                 .get_container_client(CONTAINER))

    def read_csv(name):
        data = container.download_blob(name).readall()
        return pd.read_csv(io.BytesIO(data), dtype=str).fillna("")

    patients = read_csv(PATIENTS_FILE)
    consents = read_csv(CONSENTS_FILE)
    logging.info("Read %d patients and %d consents", len(patients), len(consents))

    today = pd.Timestamp(date.today())
    patients["full_name"] = (patients["first_name"] + " " + patients["last_name"]).str.upper()
    consents["name_on_form_u"] = consents["name_on_form"].str.upper()
    merged = patients.merge(consents, how="left", left_on="cin", right_on="cin_on_form")

    flags = []
    for _, r in merged.iterrows():
        issues = []
        if pd.isna(r["consent_id"]) or r["consent_id"] == "":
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
            flags.append({"cin": r["cin"], "patient": r["first_name"] + " " + r["last_name"],
                          "mco": r["mco"], "care_manager": r["care_manager"],
                          "issues": "; ".join(issues)})

    orphans = consents[~consents["cin_on_form"].isin(patients["cin"])]
    for _, r in orphans.iterrows():
        flags.append({"cin": r["cin_on_form"], "patient": r["name_on_form"], "mco": "",
                      "care_manager": "", "issues": "Consent CIN matches no patient - check for typo"})

    results = pd.DataFrame(flags)
    results_file = f"consent_flags_{date.today().isoformat()}.csv"
    buf = io.StringIO()
    results.to_csv(buf, index=False)
    container.upload_blob(results_file, buf.getvalue(), overwrite=True)

    return {"flagged": len(results), "file": results_file}
