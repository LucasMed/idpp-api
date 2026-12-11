#!/usr/bin/env python3
"""Run the bounded invoice dataset against a running IDPP instance.

The report is an evaluation aid, not a production-accuracy claim. The caller
must provide a disposable evaluation account and an HTTPS/localhost base URL.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path
from typing import Any

import httpx


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    api_root = Path(__file__).resolve().parents[1]
    parser.add_argument(
        "--dataset",
        type=Path,
        default=api_root / "evaluation/invoice_dataset.json",
    )
    return parser.parse_args()


def request_json(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("IDPP returned a non-object JSON response.")
    return body


def session_headers(
    client: httpx.Client,
    headers: dict[str, str] | None = None,
) -> dict[str, str]:
    result = dict(headers or {})
    if client.base_url.scheme == "http" and client.base_url.host in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        # Browsers treat localhost as a secure development context, while
        # HTTPX correctly withholds Secure cookies on plain HTTP. Mirror the
        # browser's local-only behavior without weakening production cookies.
        cookies = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
        if cookies:
            result["Cookie"] = cookies
    return result


def login(client: httpx.Client, username: str, password: str) -> str:
    login_csrf = request_json(client.get("/auth/login-csrf"))["csrf_token"]
    request_json(
        client.post(
            "/auth/login",
            json={"username": username, "password": password},
            headers=session_headers(client, {"X-CSRF-Token": login_csrf}),
        )
    )
    return request_json(client.get("/auth/csrf", headers=session_headers(client)))["csrf_token"]


def evaluate_case(
    client: httpx.Client,
    csrf_token: str,
    case: dict[str, Any],
    project_root: Path,
) -> dict[str, Any]:
    file_path = project_root / case["file"]
    started = time.perf_counter()
    with file_path.open("rb") as document:
        response = client.post(
            "/documents",
            files={"file": (file_path.name, document, "application/octet-stream")},
            headers=session_headers(client, {"X-CSRF-Token": csrf_token}),
        )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    upload = request_json(response)
    run = request_json(
        client.get(
            f"/processing-runs/{upload['processing_run_id']}",
            headers=session_headers(client),
        )
    )

    fields = {
        field["field"]: field
        for field in run.get("validation", {}).get("fields", [])
        if isinstance(field, dict) and isinstance(field.get("field"), str)
    }
    expected = case["expected_fields"]
    matches = sum(
        fields.get(name, {}).get("validated_value") == value
        or fields.get(name, {}).get("value") == value
        for name, value in expected.items()
    )
    schema_valid = (
        isinstance(run.get("validation"), dict)
        and isinstance(run["validation"].get("fields"), list)
        and isinstance(run["validation"].get("outcome"), str)
        and isinstance(run.get("status"), str)
    )
    return {
        "id": case["id"],
        "route": case["route"],
        "processing_run_id": upload["processing_run_id"],
        "schema_valid": schema_valid,
        "field_accuracy": round(matches / len(expected), 4) if expected else None,
        "matched_fields": matches,
        "expected_fields": len(expected),
        "latency_ms": elapsed_ms,
        "status": run["status"],
        "outcome": run["validation"]["outcome"],
    }


def main() -> int:
    args = parse_args()
    project_root = Path(__file__).resolve().parents[1]
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = dataset.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Dataset must contain a non-empty cases list.")

    started_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    with httpx.Client(base_url=args.base_url, timeout=180.0) as client:
        csrf_token = login(client, args.username, args.password)
        results = [evaluate_case(client, csrf_token, case, project_root) for case in cases]
    max_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        max_rss_kb = round(max_rss / 1024)
    else:
        max_rss_kb = max_rss
    report = {
        "dataset": dataset.get("version"),
        "results": results,
        "summary": {
            "cases": len(results),
            "schema_valid_cases": sum(result["schema_valid"] for result in results),
            "average_field_accuracy": round(
                sum(result["field_accuracy"] for result in results) / len(results), 4
            ),
            "average_latency_ms": round(
                sum(result["latency_ms"] for result in results) / len(results), 2
            ),
            "max_rss_kb": max_rss_kb,
            "baseline_rss_kb": (
                round(started_rss / 1024) if sys.platform == "darwin" else started_rss
            ),
        },
        "limitations": [
            "This bounded dataset is not a production-accuracy claim.",
            "Resource usage is the evaluator process maximum resident set size.",
            "The cases cover one native-text PDF and two OCR inputs only.",
        ],
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
