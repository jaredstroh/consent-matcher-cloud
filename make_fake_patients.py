"""
Generate fake Medicaid patients with fake DOH-5055 consent records.
ALL DATA IS SYNTHETIC - no real patients.

Usage:
    pip install faker
    python make_fake_patients.py

Output: fake_patients.csv and fake_consents.csv in the current folder.
"""
import csv
import random
from datetime import date, timedelta

from faker import Faker

N_PATIENTS = 4000
CONSENT_VALID_DAYS = 365  # set this to whatever your org treats as the renewal window

fake = Faker("en_US")
Faker.seed(42)   # same output every run
random.seed(42)

MCOS = ["Healthfirst", "Fidelis", "MetroPlus", "UnitedHealthcare CP", "Anthem", "Molina"]
CARE_MANAGERS = [fake.name() for _ in range(12)]


def fake_cin(used):
    """NY Medicaid CIN-style ID: 2 letters, 5 digits, 1 letter (e.g. AB12345C)."""
    while True:
        cin = fake.bothify("??#####?", letters="ABCDEFGHJKLMNPRSTUVWXYZ")
        if cin not in used:
            used.add(cin)
            return cin


patients, consents = [], []
used_cins = set()
today = date.today()

for i in range(1, N_PATIENTS + 1):
    cin = fake_cin(used_cins)
    sex = random.choice(["M", "F"])
    first = fake.first_name_male() if sex == "M" else fake.first_name_female()
    last = fake.last_name()
    dob = fake.date_of_birth(minimum_age=18, maximum_age=85)

    patients.append({
        "patient_id": f"P{i:05d}",
        "cin": cin,
        "first_name": first,
        "last_name": last,
        "dob": dob.isoformat(),
        "sex": sex,
        "phone": fake.numerify("(###) ###-####"),
        "address": fake.street_address(),
        "city": "Bronx",
        "state": "NY",
        "zip": random.choice(["10451", "10452", "10453", "10454", "10455", "10456", "10457"]),
        "mco": random.choice(MCOS),
        "care_manager": random.choice(CARE_MANAGERS),
    })

    # --- consent scenarios: deliberately messy so your matcher has work to do ---
    roll = random.random()
    signed = fake.date_between("-15M", "today")  # last 15 months -> ~20% expired
    status, withdrawn = "Active", ""
    name_on_form, cin_on_form = f"{first} {last}", cin

    if roll < 0.08:            # 8% no consent on file at all
        continue
    elif roll < 0.13:          # 5% withdrawn (DOH-5058)
        status = "Withdrawn"
        withdrawn = (signed + timedelta(days=random.randint(30, 400))).isoformat()
    elif roll < 0.18:          # 5% name mismatch / typo on form
        name_on_form = f"{first[:-1]} {last}" if len(first) > 3 else f"{first} {last}x"
    elif roll < 0.21:          # 3% CIN typo on form
        cin_on_form = cin[:-1] + random.choice("ABCDEFGH")
    elif roll < 0.24:          # 3% missing signature date
        signed = None

    expires = (signed + timedelta(days=CONSENT_VALID_DAYS)).isoformat() if signed else ""
    if status == "Active" and signed and (signed + timedelta(days=CONSENT_VALID_DAYS)) < today:
        status = "Expired"

    consents.append({
        "consent_id": f"C{i:05d}",
        "cin_on_form": cin_on_form,
        "name_on_form": name_on_form,
        "dob_on_form": dob.isoformat(),
        "form": "DOH-5055",
        "signed_date": signed.isoformat() if signed else "",
        "expires_date": expires,
        "status": status,
        "withdrawn_date": withdrawn,
    })


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


write("fake_patients.csv", patients)
write("fake_consents.csv", consents)
print(f"Wrote {len(patients)} patients and {len(consents)} consent records.")