# Consent Matcher — Cloud Practice Project

A learning project that flags problems with Health Home patient consents (DOH-5055) and runs automatically every night on Azure, AWS, and Google Cloud.

> **All data in this repo is synthetic.** Every patient, CIN, name, and consent was generated with [Faker](https://faker.readthedocs.io/). No real patient information is used anywhere.

## What it does

1. **Generates fake data:** 4,000 patients with CIN-style IDs and their 5055 consent records, deliberately seeded with common problems.
2. **Stores it in the cloud:** the same data uploaded to Azure Blob Storage, Google Cloud Storage, and AWS S3.
3. **Flags consent issues:** reads from cloud storage, checks every patient, and writes a flags report back:
   - No consent on file
   - Expired, or expiring within 30 days
   - Withdrawn
   - Withdrawal date in the future (data-entry error)
   - Missing signature date
   - Name mismatch between chart and form
   - Consent CIN that matches no patient (likely a typo)
4. **Runs on a schedule, on all three clouds:** a serverless job runs the matcher every night at 2:00 AM Eastern with no manual steps.

| | Azure | AWS | Google Cloud |
|---|---|---|---|
| Storage | Blob Storage | S3 | Cloud Storage |
| Runs the code | Azure Functions | Lambda | Cloud Run functions |
| Nightly trigger | Timer trigger | EventBridge Scheduler | Cloud Scheduler |
| Access | Storage connection string | IAM role scoped to one bucket | Service account scoped to one bucket |

## Files

| File | Purpose |
|---|---|
| `make_fake_patients.py` | Generates `fake_patients.csv` and `fake_consents.csv` |
| `upload_to_azurite.py` / `upload_to_gcs.py` / `upload_to_s3.py` | Upload the fake data to each cloud |
| `consent_matcher_azure.py` / `_gcp.py` / `_aws.py` | The matcher, run manually against each cloud's storage |
| `consent-matcher-func/` | Azure Function version (timer trigger) |
| `deploy_to_azure.ps1` | Creates Azure resources and deploys the function |
| `lambda_function.py` | AWS Lambda version (no dependencies beyond boto3) |
| `deploy_to_aws.ps1` | Creates IAM roles, the Lambda, and the nightly schedule |
| `deploy_to_gcp.ps1` | Writes and deploys the Cloud Run function and the nightly schedule |

## Run it locally

```
pip install faker pandas azure-storage-blob
python make_fake_patients.py
```

Start [Azurite](https://learn.microsoft.com/azure/storage/common/storage-use-azurite) (local Azure Storage emulator), then:

```
python upload_to_azurite.py
python consent_matcher_azure.py
```

To run the scheduled Azure version locally (requires Azure Functions Core Tools):

```
cd consent-matcher-func
pip install -r requirements.txt
func start
```

## Deploy to the cloud

Each deploy script is idempotent-ish and prints a green `OK` per step. Requires the matching CLI (`az`, `aws`, or `gcloud`) to be logged in.

```
.\deploy_to_azure.ps1
.\deploy_to_aws.ps1
.\deploy_to_gcp.ps1
```

## Built with

Python, pandas, Faker, Azure Functions, Azure Blob Storage, AWS Lambda, Amazon EventBridge Scheduler, Amazon S3, Google Cloud Run functions, Cloud Scheduler, Google Cloud Storage, PowerShell, Git.

## Notes

This is a practice project. Using a pipeline like this with real patient data would require organizational approval, a signed Business Associate Agreement (BAA) with the cloud provider, and compliance review.
