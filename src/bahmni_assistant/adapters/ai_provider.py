"""Abstract PredictionService interface so providers swap behind config only."""

from __future__ import annotations

from abc import ABC, abstractmethod

from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures


class ProviderError(RuntimeError):
    """Raised when an AI provider fails, times out, or returns an invalid payload."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


class PredictionService(ABC):
    """Swappable PredictionService contract (Assignment 1 Q3(b) & Assignment 2 Table 1.1)."""

    provider_name: str
    model_version: str

    @abstractmethod
    def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
        """Predict attendance risk for validated, pseudonymous appointment features."""
