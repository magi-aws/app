#!/usr/bin/env python3
"""Exercise the running Compose app, remote engine, real MCP retrieval and Git."""

import json
import os
from pathlib import Path
from urllib.error import HTTPError
import time
import urllib.request
import uuid

ADMIN = os.getenv('IAC_TEST_ADMIN_URL', 'http://127.0.0.1:8089').rstrip('/')
BASE = os.environ.get("IAC_TEST_APP_URL", "http://127.0.0.1:8088")


def call(path, body=None, *, base=BASE):
    payload = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        base + path,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": uuid.uuid4().hex,
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()
        return (
            json.loads(data)
            if "application/json" in response.headers.get("Content-Type", "")
            else data.decode()
        )


def settled(value):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        value = call("/api/v1/conversations/" + value["conversation_id"])
        if value.get("run") and value["run"]["status"] in {
            "SUCCEEDED",
            "FAILED",
            "WAITING_FOR_INPUT",
        }:
            assert value["run"]["status"] == "SUCCEEDED", value["run"]["status"]
            return value
        time.sleep(0.3)
    raise AssertionError("Generation did not complete within 90 seconds.")


assert call("/api/v1/ready")["status"] == "ready"
operations = call("/api/v1/operations", base=ADMIN)
assert operations["app"]["storage"] == "PostgreSQL"
# A standalone invocation must also refuse a live provider before sending test prompts.
assert operations["app"]["provider"] == "fixture", "Smoke tests require the fixture app provider."
assert operations["engine"]["report"]["provider"] == "fixture", "Smoke tests require the fixture engine provider."
checks = call("/api/v1/integrations/mcp", base=ADMIN)["checks"]
assert len(checks) == 3 and all(item["status"] == "up" for item in checks), checks
value = settled(
    call(
        "/api/v1/conversations",
        {"text": "Create a private S3 bucket with versioning in Tokyo."},
    )
)
path = "/api/v1/conversations/" + value["conversation_id"]
references = call(value["run"]["artifacts"]["knowledge.json"])
assert not references["errors"], references["errors"]
assert {source["source"] for source in references["sources"]} == {
    "terraform",
    "aws-knowledge",
}
assert 'resource "aws_s3_bucket"' in call(value["run"]["artifacts"]["main.tf"])
initial = call(path + "/versions")["versions"][0]["commit"]
value = settled(
    call(
        path + "/messages",
        {
            "text": "Create a private S3 bucket with versioning in Singapore.",
            "context": [],
            "expected_version": value["version"],
        },
    )
)
latest = call(path + "/versions")["versions"][0]["commit"]
assert initial != latest
comparison = call(path + "/versions/diff?base=" + initial + "&target=" + latest)
assert (
    comparison["diff"]
    and "-  region" in comparison["diff"]
    and "+  region" in comparison["diff"]
)
cost = call("/api/v1/runs/" + value["run"]["run_id"] + "/cost")
assert cost["provider"] == "aws-public" and cost["monthly_subtotal"] is not None
assert all(
    line["status"] == "PRICED" and line.get("price_source") for line in cost["lines"]
)
print(
    "PASS: Credential-free public AWS prices retrieved and matched for the generated S3 scenario."
)
print(
    "PASS: PostgreSQL app → HTTP engine → Terraform + AWS documentation → generation → Git diff."
)
print(
    "AWS API MCP protocol connected. AWS account credentials require a separate explicit identity check."
)

enterprise_request = (
    (
        Path(__file__).resolve().parents[1]
        / "backend/tests/fixtures/multi-region-request.txt"
    )
    .read_text()
    .strip()
)
enterprise = call("/api/v1/conversations", {"text": enterprise_request})
for message in ["customer của chúng tôi", "xây dựng thôi", "Singapore"]:
    enterprise = call(
        "/api/v1/conversations/" + enterprise["conversation_id"] + "/messages",
        {"text": message, "context": [], "expected_version": enterprise["version"]},
    )
    assert enterprise["run"] is None and not enterprise["run_ids"]
    assert enterprise["brief"]["objective"] == enterprise_request
    assert enterprise["brief"]["regions"] == ["ap-southeast-1", "eu-central-1"]
# The direct run endpoint must also reject bypassing assistant scope policy.
unsupported = call("/api/v1/runs", {"text": enterprise_request})
for _ in range(100):
    unsupported = call("/api/v1/runs/" + unsupported["run_id"])
    if unsupported["status"] in {"SUCCEEDED", "FAILED", "WAITING_FOR_INPUT"}:
        break
    time.sleep(0.1)
assert (
    unsupported["status"] == "FAILED"
    and unsupported["error"]["code"] == "UNSUPPORTED_SCOPE"
)
assert not unsupported.get("artifacts")
try:
    call("/api/v1/me/memory")
    raise AssertionError("Anonymous users must not share account memory.")
except HTTPError as error:
    assert error.code == 401
print(
    "PASS: Enterprise goal retained across terse turns; direct engine scope bypass rejected; anonymous account memory denied."
)
