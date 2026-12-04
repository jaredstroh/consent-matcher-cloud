"""
Upload the fake CSVs to an AWS S3 bucket.
Creates the bucket (private, us-east-1) if it doesn't exist yet.
ALL DATA IS SYNTHETIC - never use this with real patient data.

Setup (once, in PowerShell):
    aws configure
    python -m pip install boto3

Run:
    python upload_to_s3.py
"""
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

BUCKET_NAME = "jared-fake-data"   # must be unique across ALL of AWS - change if taken
REGION = "us-east-1"
FILES = ["fake_patients.csv", "fake_consents.csv"]

HERE = Path(__file__).resolve().parent
s3 = boto3.client("s3", region_name=REGION)


def bucket_exists(name):
    try:
        s3.head_bucket(Bucket=name)
        return True
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code in ("404", "NoSuchBucket"):
            return False
        if code == "403":
            raise SystemExit(f"Bucket '{name}' exists but belongs to someone else. "
                             "Change BUCKET_NAME and try again.")
        raise


if not bucket_exists(BUCKET_NAME):
    print(f"Bucket '{BUCKET_NAME}' not found - creating it in {REGION}...")
    if REGION == "us-east-1":
        s3.create_bucket(Bucket=BUCKET_NAME)   # us-east-1 takes no location setting
    else:
        s3.create_bucket(Bucket=BUCKET_NAME,
                         CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_public_access_block(
        Bucket=BUCKET_NAME,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True,
            "BlockPublicPolicy": True, "RestrictPublicBuckets": True,
        },
    )
    print("Bucket created.")

for name in FILES:
    path = HERE / name
    if not path.exists():
        print(f"Skipped {name} - not found in {HERE}")
        continue
    s3.upload_file(str(path), BUCKET_NAME, name)
    print(f"Uploaded {name}")

print("\nFiles now in the bucket:")
for obj in s3.list_objects_v2(Bucket=BUCKET_NAME).get("Contents", []):
    print(f"  {obj['Key']}  ({obj['Size']:,} bytes)")