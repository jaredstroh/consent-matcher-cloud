"""
AWS Lambda: consent matcher that runs on a schedule (EventBridge Scheduler).

Reads fake_patients.csv + fake_consents.csv from S3, flags consent problems,
and writes consent_flags_<date>.csv back to the same bucket.

Uses only Python's built-in csv module + boto3 (both included in Lambda),
so there's nothing extra to package.

ALL DATA IS SYNTHETIC - never point this at real patient data without approval.
"""
import csv
import io
import os
from datetime import date

import boto3

BUCKET = os.environ.get("BUCKET", "jared-fake-data")
PATIENTS_FILE = "fake_patients.csv"
CONSENTS_FILE = "fake_consents.csv"
EXPIRING_SOON_DAYS = 30

s3 = boto3.client("s3")


def read_csv(key):
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(body)))


def parse_date(s):
    return date.fromisoformat(s) if s else None


def lambda_handler(event, context):
    today = date.today()
    patients = read_csv(PATIENTS_FILE)
    consents = read_csv(CONSENTS_FILE)
    print(f"Read {len(patients)} patients and {len(consents)} consents from {BUCKET}")

    consents_by_cin = {c["cin_on_form"]: c for c in consents}
    patient_cins = {p["cin"] for p in patients}
    flags = []

    for p in patients:
        issues = []
        c = consents_by_cin.get(p["cin"])
        full_name = f"{p['first_name']} {p['last_name']}".upper()
        if c is None:
            issues.append("No 5055 on file (or CIN on form doesn't match)")
        else:
            withdrawn = parse_date(c["withdrawn_date"])
            if c["status"] == "Withdrawn":
                issues.append(f"Consent withdrawn {c['withdrawn_date']}")
            if withdrawn and withdrawn > today:
                issues.append(f"Withdrawal date is in the future ({c['withdrawn_date']}) - data error")
            if not c["signed_date"]:
                issues.append("Missing signature date")
            exp = parse_date(c["expires_date"])
            if exp:
                if exp < today:
                    issues.append(f"Expired {c['expires_date']}")
                elif (exp - today).days <= EXPIRING_SOON_DAYS:
                    issues.append(f"Expires in {(exp - today).days} days")
            if c["name_on_form"].upper() != full_name:
                issues.append(f"Name mismatch: chart '{full_name}' vs form '{c['name_on_form']}'")
        if issues:
            flags.append({"cin": p["cin"], "patient": f"{p['first_name']} {p['last_name']}",
                          "mco": p["mco"], "care_manager": p["care_manager"],
                          "issues": "; ".join(issues)})

    for c in consents:
        if c["cin_on_form"] not in patient_cins:
            flags.append({"cin": c["cin_on_form"], "patient": c["name_on_form"], "mco": "",
                          "care_manager": "", "issues": "Consent CIN matches no patient - check for typo"})

    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=["cin", "patient", "mco", "care_manager", "issues"])
    writer.writeheader()
    writer.writerows(flags)

    results_key = f"consent_flags_{today.isoformat()}.csv"
    s3.put_object(Bucket=BUCKET, Key=results_key, Body=out.getvalue().encode("utf-8"),
                  ContentType="text/csv")

    summary = {"flagged": len(flags), "file": results_key}
    print(f"Consent matcher finished: {summary}")
    return summary
