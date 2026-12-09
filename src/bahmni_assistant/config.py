"""Configuration and secret management for Bahmni Attendance Assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class PolicyConfig:
    """Deterministic business policy parameters loaded from YAML."""

    policy_id: str
    effective_at: str
    confidence_threshold: float
    confidence_boundary_rule: str
    low_max: float
    medium_max: float
    high_min: float
    require_review_for_high_risk: bool
    require_review_below_confidence: bool
    allow_auto_cancel: bool
    allow_auto_overbook: bool
    allow_booking_mutation: bool
    min_historical_visits_for_ai: int
    max_feature_age_hours: int
    allowed_recommendations: tuple[str, ...]


@dataclass
class AppConfig:
    """Runtime configuration with environment-variable overrides (no hardcoded secrets)."""

    app_name: str = "Bahmni Smart Appointment Attendance Assistant"
    environment: str = "prototype"
    ai_enabled: bool = True
    database_path: str = "data/bahmni_assistant.db"
    audit_log_path: str = "logs/ai_inference.jsonl"
    provider: str = "logistic_regression"
    model_artifact_dir: str = "models"
    timeout_seconds: float = 0.5
    target_latency_ms: int = 500
    random_seed: int = 42
    cb_failure_threshold: int = 3
    cb_reset_timeout_seconds: int = 30
    external_api_key_env: str = "BAHMNI_EXTERNAL_API_KEY"
    external_endpoint_env: str = "BAHMNI_EXTERNAL_ENDPOINT"
    require_pii_strip: bool = True
    policy: PolicyConfig = field(
        default_factory=lambda: PolicyConfig(
            policy_id="policy_v1.0.0",
            effective_at="2026-12-09T00:00:00Z",
            confidence_threshold=0.75,
            confidence_boundary_rule="gte_accept_lt_review",
            low_max=0.35,
            medium_max=0.65,
            high_min=0.65,
            require_review_for_high_risk=True,
            require_review_below_confidence=True,
            allow_auto_cancel=False,
            allow_auto_overbook=False,
            allow_booking_mutation=False,
            min_historical_visits_for_ai=1,
            max_feature_age_hours=72,
            allowed_recommendations=(
                "NORMAL_HANDLING",
                "SMS_REMINDER",
                "STAFF_OUTREACH_REVIEW",
                "RULES_FALLBACK",
                "ABSTAIN_INSUFFICIENT_DATA",
            ),
        )
    )

    def get_external_api_key(self) -> str:
        """Read external API key solely from environment variables."""
        return os.environ.get(self.external_api_key_env, "")

    def get_external_endpoint(self) -> str:
        """Read external endpoint solely from environment variables."""
        return os.environ.get(self.external_endpoint_env, "")


def load_policy_config(policy_path: Path) -> PolicyConfig:
    """Load deterministic PolicyVersion settings from YAML."""
    raw: dict[str, Any] = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    thresholds = raw.get("risk_thresholds", {})
    rules = raw.get("approval_rules", {})
    return PolicyConfig(
        policy_id=str(raw["policy_id"]),
        effective_at=str(raw["effective_at"]),
        confidence_threshold=float(raw["confidence_threshold"]),
        confidence_boundary_rule=str(raw.get("confidence_boundary_rule", "gte_accept_lt_review")),
        low_max=float(thresholds.get("low_max", 0.35)),
        medium_max=float(thresholds.get("medium_max", 0.65)),
        high_min=float(thresholds.get("high_min", 0.65)),
        require_review_for_high_risk=bool(rules.get("require_review_for_high_risk", True)),
        require_review_below_confidence=bool(rules.get("require_review_below_confidence", True)),
        allow_auto_cancel=bool(rules.get("allow_auto_cancel", False)),
        allow_auto_overbook=bool(rules.get("allow_auto_overbook", False)),
        allow_booking_mutation=bool(rules.get("allow_booking_mutation", False)),
        min_historical_visits_for_ai=int(rules.get("min_historical_visits_for_ai", 1)),
        max_feature_age_hours=int(rules.get("max_feature_age_hours", 72)),
        allowed_recommendations=tuple(raw.get("allowed_recommendations", ())),
    )


def load_app_config(config_path: Path | str | None = None) -> AppConfig:
    """Load application config from YAML and overlay environment variables."""
    resolved = Path(config_path) if config_path else PROJECT_ROOT / "config" / "app_config.yaml"
    raw: dict[str, Any] = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    app_sec = raw.get("app", {})
    ai_sec = raw.get("ai", {})
    cb_sec = ai_sec.get("circuit_breaker", {})
    ext_sec = ai_sec.get("external_http", {})
    pol_rel = raw.get("policy", {}).get("active_policy_file", "config/policy_v1.yaml")
    pol_path = Path(pol_rel)
    if not pol_path.is_absolute():
        pol_path = PROJECT_ROOT / pol_rel

    provider = os.environ.get("BAHMNI_AI_PROVIDER", ai_sec.get("provider", "logistic_regression"))
    ai_enabled_env = os.environ.get("BAHMNI_AI_ENABLED")
    ai_enabled = (
        ai_enabled_env.lower() in {"1", "true", "yes", "on"}
        if ai_enabled_env is not None
        else bool(app_sec.get("ai_enabled", True))
    )

    return AppConfig(
        app_name=str(app_sec.get("name", "Bahmni Smart Appointment Attendance Assistant")),
        environment=os.environ.get("BAHMNI_ENV", str(app_sec.get("environment", "prototype"))),
        ai_enabled=ai_enabled,
        database_path=os.environ.get(
            "BAHMNI_DB_PATH", str(app_sec.get("database_path", "data/bahmni_assistant.db"))
        ),
        audit_log_path=os.environ.get(
            "BAHMNI_LOG_PATH", str(app_sec.get("audit_log_path", "logs/ai_inference.jsonl"))
        ),
        provider=str(provider),
        model_artifact_dir=str(ai_sec.get("model_artifact_dir", "models")),
        timeout_seconds=float(
            os.environ.get("BAHMNI_AI_TIMEOUT_S", ai_sec.get("timeout_seconds", 0.5))
        ),
        target_latency_ms=int(ai_sec.get("target_latency_ms", 500)),
        random_seed=int(ai_sec.get("random_seed", 42)),
        cb_failure_threshold=int(cb_sec.get("failure_threshold", 3)),
        cb_reset_timeout_seconds=int(cb_sec.get("reset_timeout_seconds", 30)),
        external_api_key_env=str(ext_sec.get("api_key_env", "BAHMNI_EXTERNAL_API_KEY")),
        external_endpoint_env=str(ext_sec.get("endpoint_env", "BAHMNI_EXTERNAL_ENDPOINT")),
        require_pii_strip=bool(ext_sec.get("require_pii_strip", True)),
        policy=load_policy_config(pol_path),
    )


def redact_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Mask known environment secrets and token-like substrings before logging or display."""
    masked = text
    candidates = list(extra_secrets or [])
    for env_key in ("BAHMNI_EXTERNAL_API_KEY", "BAHMNI_ADMIN_TOKEN", "OPENAI_API_KEY"):
        val = os.environ.get(env_key, "")
        if val:
            candidates.append(val)
    for secret in candidates:
        if secret and len(secret) >= 4:
            masked = masked.replace(secret, "***REDACTED***")
    return masked
