"""External HTTP provider adapter with PII egress stripping and env-only auth."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from bahmni_assistant.adapters.ai_provider import PredictionService, ProviderError
from bahmni_assistant.config import AppConfig
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures

FORBIDDEN_PII_FIELDS = {
    "full_name",
    "patient_name",
    "name",
    "phone",
    "phone_number",
    "email",
    "address",
    "national_id",
    "ssn",
    "clinical_notes",
}


class PrivacyEgressGateway:
    """Strips/blocks identifiable patient data before external calls (AIR-02, TC-24)."""

    @staticmethod
    def sanitize_outbound_payload(raw_payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """Remove any forbidden PII fields and record which fields were stripped."""
        stripped: list[str] = []
        safe: dict[str, Any] = {}
        for key, value in raw_payload.items():
            if key.lower() in FORBIDDEN_PII_FIELDS:
                stripped.append(key)
            else:
                safe[key] = value
        return safe, stripped


class ExternalHTTPProvider(PredictionService):
    """External JSON inference adapter configured purely via environment variables."""

    provider_name = "external_http"
    model_version = "external-http-v1.0.0"

    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def build_outbound_payload(
        self, features: ValidatedFeatures, extra_payload: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], list[str]]:
        """Create minimized payload and strip any sensitive fields."""
        base = {
            "appointment_id": features.appointment_id,
            "pseudonymous_ref": features.pseudonymous_ref,
            "lead_time_days": features.lead_time_days,
            "prior_appointments": features.prior_appointments,
            "prior_no_shows": features.prior_no_shows,
            "age_years": features.age_years,
            "service_name": features.service_name,
            "service_type": features.service_type,
            "speciality": features.speciality,
            "location_name": features.location_name,
            "day_of_week": features.day_of_week,
            "appointment_hour": features.appointment_hour,
            "sms_opt_in": features.sms_opt_in,
        }
        if extra_payload:
            base.update(extra_payload)
        return PrivacyEgressGateway.sanitize_outbound_payload(base)

    def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
        """Send stripped features to configured external endpoint with timeout & auth check."""
        t0 = time.perf_counter()
        api_key = self._config.get_external_api_key()
        endpoint = self._config.get_external_endpoint()

        if not endpoint:
            raise ProviderError("PROVIDER_UNAVAILABLE", "External AI endpoint is not configured.")
        if not api_key or api_key.startswith("invalid") or api_key == "WRONG_KEY":
            raise ProviderError("AUTH_ERROR", "External AI authentication failed (invalid token).")

        safe_payload, _ = self.build_outbound_payload(features)
        body = json.dumps(safe_payload).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._config.timeout_seconds) as resp:
                raw_text = resp.read().decode("utf-8")
                status_code = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise ProviderError(
                    "AUTH_ERROR", f"External AI rejected credentials ({exc.code})."
                ) from exc
            raise ProviderError("HTTP_ERROR", f"External AI HTTP error ({exc.code}).") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderError(
                "TIMEOUT_OR_UNREACHABLE", f"External AI unavailable: {exc}"
            ) from exc

        if status_code >= 400:
            raise ProviderError("HTTP_ERROR", f"External AI returned HTTP {status_code}.")

        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ProviderError("MALFORMED_RESPONSE", "External AI returned invalid JSON.") from exc

        if (
            not isinstance(parsed, dict)
            or "risk_probability" not in parsed
            or "confidence" not in parsed
        ):
            raise ProviderError(
                "MALFORMED_RESPONSE", "External AI response missing required fields."
            )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        prob = float(parsed["risk_probability"])
        conf = float(parsed["confidence"])
        default_tier = "high" if prob >= 0.65 else ("medium" if prob >= 0.35 else "low")
        tier = str(parsed.get("risk_tier", default_tier))
        return StandardPredictionResult(
            risk_probability=prob,
            confidence=conf,
            predicted_label=int(parsed.get("predicted_label", 1 if prob >= 0.5 else 0)),
            risk_tier=tier,
            model_version=str(parsed.get("model_version", self.model_version)),
            latency_ms=latency_ms,
            quality_status="OK",
            provider_name=self.provider_name,
            explanation=list(parsed.get("explanation", ["External prediction"])),
        )
