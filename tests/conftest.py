"""Pytest fixtures providing isolated config, repository, worker, and app instances."""

from __future__ import annotations

from pathlib import Path

import pytest

from bahmni_assistant.adapters.rules_baseline import RulesOnlyBaseline
from bahmni_assistant.config import AppConfig, load_app_config
from bahmni_assistant.web.app import BahmniApplication


@pytest.fixture()
def test_config(tmp_path: Path) -> AppConfig:
    cfg = load_app_config()
    cfg.database_path = str(tmp_path / "test_bahmni.db")
    cfg.audit_log_path = str(tmp_path / "test_audit.jsonl")
    cfg.provider = "rules_only"
    cfg.timeout_seconds = 0.25
    cfg.target_latency_ms = 200
    return cfg


@pytest.fixture()
def app(test_config: AppConfig) -> BahmniApplication:
    application = BahmniApplication(config=test_config)
    application.worker.swap_provider(RulesOnlyBaseline())
    return application


@pytest.fixture()
def valid_feature_payload() -> dict[str, object]:
    return {
        "appointment_id": "APT-TEST-001",
        "pseudonymous_ref": "ANON-0101",
        "lead_time_days": 14,
        "prior_appointments": 5,
        "prior_no_shows": 1,
        "age_years": 42,
        "service_name": "Cardiology",
        "service_type": "Follow-up",
        "speciality": "Cardiology",
        "location_name": "Main OPD",
        "day_of_week": 2,
        "appointment_hour": 10,
        "sms_opt_in": True,
        "feature_age_hours": 1.0,
        "notes": "Routine cardiology check",
    }
