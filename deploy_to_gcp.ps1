# Deploy the consent matcher to Google Cloud and schedule it nightly at 2am Eastern.
# ALL DATA IS SYNTHETIC. Do not use real patient data.
#
# This ONE file creates the function code for you. Run it (don't paste it):
#     .\deploy_to_gcp.ps1
#
# Prereqs: gcloud logged in (you already did gcloud init), billing enabled on the project.

# "Continue" because gcloud prints normal progress messages on the error stream;
# real failures are still caught by Check() using gcloud's exit code.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

# ---- Settings ---------------------------------------------------------------
$PROJECT  = "jared-fake-data-2026"
$REGION   = "us-east1"
$BUCKET   = "jared-fake-data-2026"
$FUNC     = "consent-matcher"
$RUNNER   = "matcher-runner"          # identity the function runs as
$INVOKER  = "matcher-scheduler"       # identity Cloud Scheduler uses to call it
$JOB      = "consent-matcher-nightly"
$CRON     = "0 2 * * *"               # 2:00 AM every day
$TIMEZONE = "America/New_York"

function Check($step) {
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $step. Fix the error above and re-run." }
    Write-Host "OK: $step" -ForegroundColor Green
}

$RUNNER_SA  = "$RUNNER@$PROJECT.iam.gserviceaccount.com"
$INVOKER_SA = "$INVOKER@$PROJECT.iam.gserviceaccount.com"

# ---- 0. Write the function code into its own folder -------------------------
New-Item -ItemType Directory -Force gcp-function | Out-Null
@'
"""
Cloud Run function: consent matcher, triggered nightly by Cloud Scheduler.
Reads fake_patients.csv + fake_consents.csv from Cloud Storage, flags consent
problems, writes consent_flags_<date>.csv back to the same bucket.
ALL DATA IS SYNTHETIC - never point this at real patient data without approval.
"""
import csv
import io
import os
from datetime import date

import functions_framework
from google.cloud import storage

BUCKET = os.environ.get("BUCKET", "jared-fake-data-2026")
EXPIRING_SOON_DAYS = 30


def parse_date(s):
    return date.fromisoformat(s) if s else None


@functions_framework.http
def run_matcher(request):
    bucket = storage.Client().bucket(BUCKET)

    def read_csv(name):
        text = bucket.blob(name).download_as_bytes().decode("utf-8")
        return list(csv.DictReader(io.StringIO(text)))

    today = date.today()
    patients = read_csv("fake_patients.csv")
    consents = read_csv("fake_consents.csv")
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

    results_file = f"consent_flags_{today.isoformat()}.csv"
    bucket.blob(results_file).upload_from_string(out.getvalue(), content_type="text/csv")

    summary = {"flagged": len(flags), "file": results_file}
    print(f"Consent matcher finished: {summary}")
    return summary
'@ | Set-Content -Encoding ascii gcp-function\main.py
Set-Content -Encoding ascii gcp-function\requirements.txt "functions-framework`ngoogle-cloud-storage"
Write-Host "OK: Wrote function code to gcp-function\" -ForegroundColor Green

gcloud config set project $PROJECT --quiet;                                  Check "Project set"

# ---- 1. Turn on the services we need (takes a minute the first time) --------
gcloud services enable cloudfunctions.googleapis.com run.googleapis.com cloudbuild.googleapis.com `
    artifactregistry.googleapis.com cloudscheduler.googleapis.com logging.googleapis.com;   Check "APIs enabled"

# Let Cloud Build build the function (needed on newer projects)
$NUM = gcloud projects describe $PROJECT --format="value(projectNumber)";    Check "Project number"
gcloud projects add-iam-policy-binding $PROJECT `
    --member="serviceAccount:$NUM-compute@developer.gserviceaccount.com" `
    --role="roles/cloudbuild.builds.builder" --condition=None --quiet | Out-Null;  Check "Build permission"

# ---- 2. Identity the function runs as: read/write ONLY this bucket ----------
gcloud iam service-accounts create $RUNNER --display-name="Consent matcher runner" 2>$null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" `
    --member="serviceAccount:$RUNNER_SA" --role="roles/storage.objectAdmin" | Out-Null;  Check "Bucket permission"

Write-Host "Waiting 20s for permissions to settle..."; Start-Sleep -Seconds 20

# ---- 3. Deploy the function (private - not callable from the internet) ------
gcloud functions deploy $FUNC --gen2 --region=$REGION --runtime=python313 `
    --source=gcp-function --entry-point=run_matcher --trigger-http `
    --no-allow-unauthenticated --service-account=$RUNNER_SA `
    --set-env-vars="BUCKET=$BUCKET" --memory=256Mi --timeout=60s --quiet;      Check "Function deployed"

$URL = gcloud functions describe $FUNC --gen2 --region=$REGION --format="value(serviceConfig.uri)";  Check "Got function URL"

# ---- 4. Identity Cloud Scheduler uses, allowed to call ONLY this function ---
gcloud iam service-accounts create $INVOKER --display-name="Consent matcher scheduler" 2>$null
gcloud functions add-invoker-policy-binding $FUNC --region=$REGION `
    --member="serviceAccount:$INVOKER_SA" | Out-Null;                            Check "Invoke permission"

# ---- 5. Nightly schedule ----------------------------------------------------
gcloud scheduler jobs create http $JOB --location=$REGION `
    --schedule="$CRON" --time-zone="$TIMEZONE" --uri="$URL" --http-method=POST `
    --oidc-service-account-email=$INVOKER_SA --oidc-token-audience="$URL" | Out-Null;  Check "Nightly schedule"

# ---- 6. Test it right now ---------------------------------------------------
gcloud scheduler jobs run $JOB --location=$REGION;                           Check "Test run started"
Write-Host "Waiting 30s for the test run to finish..."; Start-Sleep -Seconds 30
Write-Host ""
Write-Host "Files in your bucket now:" -ForegroundColor Cyan
gcloud storage ls "gs://$BUCKET"

Write-Host ""
Write-Host "Done. '$FUNC' runs every night at 2:00 AM Eastern." -ForegroundColor Cyan
Write-Host "If you don't see a consent_flags file above, wait a minute and run:  gcloud storage ls gs://$BUCKET" -ForegroundColor Yellow
