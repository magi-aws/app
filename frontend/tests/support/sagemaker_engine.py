"""Real HTTP engine using local test doubles for SageMaker Runtime and public docs."""
import io
import json
import os
from unittest.mock import patch

from iac_agent.__main__ import main
from iac_agent.catalog import fixture_intake
from iac_agent.knowledge.client import McpEndpoint


class LocalRuntime:
    def invoke_endpoint(self, *, EndpointName, Body, ContentType, Accept):
        assert EndpointName == "local-magi" and ContentType == Accept == "application/json"
        context = json.loads(Body)["context"]
        if "allowed_responses" in context:
            if context["tool_results"]:
                assert context["tool_results"][0]["result"]["text"] == "Local S3 reference"
            value = context["allowed_responses"][0]
        elif "binding_example" in context:
            value = context["binding_example"]
        else:
            value = fixture_intake(context["request"], context["answers"])
        raw = json.dumps({"finish_reason": "stop", "text": json.dumps(value)}).encode()
        return {"ContentType": "application/json", "Body": io.BytesIO(raw)}


def reference(self, operation, arguments):
    assert operation == "search_documentation" and "Amazon S3" in arguments["search_phrase"]
    return {"text": "Local S3 reference"}


os.environ.update(IAC_LLM_PROVIDER="sagemaker", IAC_INTAKE_LLM_PROVIDER="sagemaker",
                  IAC_MODEL_ID="local-magi", AWS_REGION="us-east-1", IAC_INTAKE_MODE="legacy",
                  IAC_MCP_AWS_KNOWLEDGE_URL="http://127.0.0.1:1/mcp")
with patch("boto3.client", return_value=LocalRuntime()), patch.object(McpEndpoint, "request", reference):
    main()
