"""MonitoringService (A2 Table 1.1): restricted aggregate metrics and audit log access."""

from __future__ import annotations

import uuid
from typing import Any

from bahmni_assistant.services.review_service import AccessDeniedError
from bahmni_assistant.storage.audit_logger import AuditLogger
from bahmni_assistant.storage.repository import BahmniRepository

MONITORING_ALLOWED_ROLES = {"admin", "model_engineer", "supervisor"}


class MonitoringService:
    """Computes real observed operational metrics from repository & audit logs (RBAC gated)."""

    def __init__(self, repo: BahmniRepository, audit_logger: AuditLogger) -> None:
        self._repo = repo
        self._audit = audit_logger

    def get_monitoring_snapshot(self, role: str) -> dict[str, Any]:
        """Return observed inference counts, latency percentiles, fallback and override rates."""
        if role not in MONITORING_ALLOWED_ROLES:
            self._audit.log_event(
                request_id=f"MON-{uuid.uuid4().hex[:6].upper()}",
                event_key="model_monitoring",
                model_version="rbac-guard",
                outcome="ACCESS_DENIED",
                output_summary=f"Unauthorized monitoring/log view attempt by role={role}",
                latency_ms=0.1,
                error_code="RBAC_DENIED",
            )
            raise AccessDeniedError(
                f"Role '{role}' is denied access to Model Monitoring and AI audit logs."
            )

        preds = self._repo.list_predictions()
        logs = self._repo.list_inference_logs()
        reviews = self._repo.list_review_decisions()

        latencies = sorted(float(log.latency_ms) for log in logs if log.latency_ms >= 0)
        p50 = latencies[len(latencies) // 2] if latencies else 0.0
        p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1))) if latencies else 0
        p95 = latencies[p95_idx] if latencies else 0.0

        fallback_count = sum(1 for p in preds if p.review_status == "FALLBACK")
        abstain_count = sum(1 for p in preds if p.review_status == "ABSTAINED")
        pending_count = sum(1 for p in preds if p.review_status == "PENDING_REVIEW")
        override_count = sum(1 for r in reviews if r.decision in {"EDIT", "REJECT"})

        return {
            "total_predictions": len(preds),
            "total_logs": len(logs),
            "total_reviews": len(reviews),
            "pending_review_count": pending_count,
            "fallback_count": fallback_count,
            "abstain_count": abstain_count,
            "override_rate": round(override_count / len(reviews), 4) if reviews else None,
            "p50_latency_ms": round(p50, 3),
            "p95_latency_ms": round(p95, 3),
            "recent_logs": [
                {
                    "log_id": log.log_id,
                    "request_id": log.request_id,
                    "model_version": log.model_version,
                    "outcome": log.outcome,
                    "confidence": log.confidence,
                    "latency_ms": log.latency_ms,
                    "error_code": log.error_code,
                    "created_at": log.created_at,
                }
                for log in logs[:20]
            ],
        }
