"""Seeded synthetic dataset generator aligned with Bahmni appointment features."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

SERVICES = [
    "General Medicine",
    "Cardiology",
    "Orthopedics",
    "Pediatrics",
    "Dermatology",
    "Diagnostics",
    "Radiology",
    "Oncology",
]
SERVICE_TYPES = ["New Visit", "Follow-up", "Procedure", "Lab Review", "Tele-triage"]
LOCATIONS = ["Main OPD", "City Clinic", "Diagnostic Wing", "Rural Outreach"]
SPECIALITIES = {
    "General Medicine": "Internal Medicine",
    "Cardiology": "Cardiology",
    "Orthopedics": "Orthopedics",
    "Pediatrics": "Pediatrics",
    "Dermatology": "Dermatology",
    "Diagnostics": "Diagnostics",
    "Radiology": "Radiology",
    "Oncology": "Oncology",
}


@dataclass(frozen=True)
class DatasetBundle:
    """Chronologically ordered de-identified appointment samples."""

    train: list[dict[str, Any]]
    val: list[dict[str, Any]]
    test: list[dict[str, Any]]


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, x))))


def generate_synthetic_dataset(
    n_samples: int = 2400,
    seed: int = 42,
) -> DatasetBundle:
    """Generate chronological Bahmni-shaped samples covering common and rare cases.

    Rare cases (~10% of records) include extreme lead times (>60 days), Oncology/Radiology
    procedures, rural outreach clinics, or high prior no-show streaks with nonlinear effects.
    """
    rng = np.random.default_rng(seed)
    records: list[dict[str, Any]] = []

    for idx in range(n_samples):
        is_rare = bool(rng.random() < 0.12)
        if is_rare:
            service = str(rng.choice(["Oncology", "Radiology", "Diagnostics"]))
            service_type = str(rng.choice(["Procedure", "Tele-triage"]))
            location = str(rng.choice(["Rural Outreach", "Diagnostic Wing"]))
            lead_time_days = int(rng.integers(35, 180))
            prior_appointments = int(rng.integers(1, 18))
            prior_no_shows = int(rng.integers(0, min(prior_appointments, 8) + 1))
            age_years = int(rng.choice([int(rng.integers(1, 12)), int(rng.integers(72, 95))]))
            sms_opt_in = bool(rng.random() < 0.45)
        else:
            service = str(rng.choice(SERVICES[:5]))
            service_type = str(rng.choice(["New Visit", "Follow-up", "Lab Review"]))
            location = str(rng.choice(LOCATIONS[:2]))
            lead_time_days = int(rng.integers(0, 35))
            prior_appointments = int(rng.integers(1, 15))
            base_miss_rate = float(rng.beta(1.5, 5.0))
            prior_no_shows = int(rng.binomial(prior_appointments, base_miss_rate))
            age_years = int(rng.integers(18, 70))
            sms_opt_in = bool(rng.random() < 0.80)

        day_of_week = int(rng.integers(0, 6))
        appointment_hour = int(rng.integers(8, 18))
        prior_rate = prior_no_shows / max(1, prior_appointments)

        # True data-generating logit combines linear + nonlinear interactions
        logit = (
            -1.95
            + 0.022 * min(lead_time_days, 90)
            + 2.35 * prior_rate
            + (0.55 if not sms_opt_in else -0.25)
            + (0.45 if (lead_time_days > 21 and prior_no_shows >= 2) else 0.0)
            + (0.50 if (location == "Rural Outreach" and appointment_hour < 10) else 0.0)
            + (0.35 if (20 <= age_years <= 32 and lead_time_days > 14) else 0.0)
            + (-0.45 if service == "Oncology" and prior_no_shows == 0 else 0.0)
            + (0.30 if day_of_week == 0 else 0.0)
            + float(rng.normal(0.0, 0.35))
        )
        prob = _sigmoid(logit)
        label = int(rng.random() < prob)

        records.append(
            {
                "sample_id": f"SMP-{idx + 1:05d}",
                "appointment_id": f"APT-EVAL-{idx + 1:05d}",
                "pseudonymous_ref": f"PAT-ANON-{(idx % 750) + 1:04d}",
                "lead_time_days": lead_time_days,
                "prior_appointments": prior_appointments,
                "prior_no_shows": prior_no_shows,
                "age_years": age_years,
                "service_name": service,
                "service_type": service_type,
                "speciality": SPECIALITIES[service],
                "location_name": location,
                "day_of_week": day_of_week,
                "appointment_hour": appointment_hour,
                "sms_opt_in": sms_opt_in,
                "feature_age_hours": 0.5,
                "label": label,
                "case_group": "rare" if is_rare else "common",
            }
        )

    n_train = int(n_samples * 0.6)
    n_val = int(n_samples * 0.2)
    return DatasetBundle(
        train=records[:n_train],
        val=records[n_train : n_train + n_val],
        test=records[n_train + n_val :],
    )
