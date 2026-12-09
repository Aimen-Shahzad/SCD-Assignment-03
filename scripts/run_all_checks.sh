#!/usr/bin/env bash
set -euo pipefail

mkdir -p report_artifacts/logs report_artifacts/reports report_artifacts/screenshots

echo "=== 1. Ruff Lint & Format Check ==="
.venv/bin/ruff check src tests eval scripts | tee report_artifacts/reports/ruff_lint_report.txt || true

echo "=== 2. Pytest Full Suite + Coverage ==="
PYTHONUNBUFFERED=1 .venv/bin/pytest --cov=bahmni_assistant --cov-report=term-missing --cov-report=json:report_artifacts/reports/coverage.json --junitxml=report_artifacts/reports/junit_results.xml | tee report_artifacts/logs/pytest_full_run.log

echo "=== 3. Fixed-Seed Reproducible Evaluation ==="
.venv/bin/python eval/run_evaluation.py | tee report_artifacts/logs/evaluation_run.log
