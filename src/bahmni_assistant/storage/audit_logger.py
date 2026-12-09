"""Restricted PII-free AIInferenceLog writer (FR-05, AIR-02, TC-17)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from bahmni_assistant.config import redact_secrets
from bahmni_assistant.domain.entities import AIInferenceLog
from bahmni_assistant.storage.repository import BahmniRepository


class AuditWriteError(RuntimeError):
    """Raised when restricted audit persistence fails (triggers fail-closed outreach)."""


class AuditLogger:
    """Writes structured, PII-free AIInferenceLog records to DB and append-only JSONL."""

    def __init__(self, repo: BahmniRepository, log_file_path: str | Path) -> None:
        self._repo = repo
        self._log_file = Path(log_file_path)
        self._log_file.parent.mkdir(parents=True, exist_ok=True)
        self.fail_writes_for_test = False

    def log_event(
        self,
        request_id: str,
        event_key: str,
        model_version: str,
        outcome: str,
        output_summary: str,
        latency_ms: float,
        confidence: float | None = None,
        prediction_ref: str | None = None,
        error_code: str = "",
    ) -> AIInferenceLog:
        """Persist PII-free audit entry; raise AuditWriteError on failure."""
        if self.fail_writes_for_test:
            raise AuditWriteError("Simulated audit log store failure.")

        safe_summary = redact_secrets(output_summary)
        entry = AIInferenceLog(
            log_id=f"LOG-{uuid.uuid4().hex[:10].upper()}",
            request_id=request_id,
            prediction_ref=prediction_ref,
            event_key=event_key,
            model_version=model_version,
            outcome=outcome,
            output_summary=safe_summary,
            confidence=confidence,
            latency_ms=round(float(latency_ms), 3),
            error_code=error_code,
        )
        try:
            self._repo.save_inference_log(entry)
            payload = {
                "log_id": entry.log_id,
                "request_id": entry.request_id,
                "prediction_ref": entry.prediction_ref,
                "event_key": entry.event_key,
                "model_version": entry.model_version,
                "outcome": entry.outcome,
                "output_summary": entry.output_summary,
                "confidence": entry.confidence,
                "latency_ms": entry.latency_ms,
                "error_code": entry.error_code,
                "created_at": entry.created_at,
            }
            with self._log_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload) + "\n")
        except Exception as exc:
            raise AuditWriteError(f"Audit write failed: {exc}") from exc
        return entry
