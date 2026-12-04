"""
Upload the fake CSVs to a Google Cloud Storage bucket.
Creates the bucket (private, us-east1) if it doesn't exist yet.
ALL DATA IS SYNTHETIC - never use this with real patient data.

Setup (once, in PowerShell):
    gcloud auth application-default login
    python -m pip install google-cloud-storage

Run:
    python upload_to_gcs.py
"""
from pathlib import Path

from google.cloud import storage

PROJECT_ID = "jared-fake-data-2026"
BUCKET_NAME = "jared-fake-data-2026"   # change if this name is taken
LOCATION = "us-east1"
FILES = ["fake_patients.csv", "fake_consents.csv"]

# Look for the CSVs in the same folder as this script, wherever you run it from
HERE = Path(__file__).resolve().parent

client = storage.Client(project=PROJECT_ID)
bucket = client.bucket(BUCKET_NAME)

if not bucket.exists():
    print(f"Bucket '{BUCKET_NAME}' not found - creating it in {LOCATION}...")
    bucket.iam_configuration.uniform_bucket_level_access_enabled = True
    bucket.iam_configuration.public_access_prevention = "enforced"  # keep it private
    bucket = client.create_bucket(bucket, location=LOCATION)
    print("Bucket created.")

for name in FILES:
    path = HERE / name
    if not path.exists():
        print(f"Skipped {name} - not found in {HERE}")
        continue
    bucket.blob(name).upload_from_filename(str(path))
    print(f"Uploaded {name}")

print("\nFiles now in the bucket:")
for blob in client.list_blobs(BUCKET_NAME):
    print(f"  {blob.name}  ({blob.size:,} bytes)")