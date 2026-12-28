"""Local inference contract, including the Planner's closed set of JSON actions."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from iac_studio.llm.configuration import configured_providers
from iac_studio.llm.contracts import AgentError
from iac_studio.llm.sagemaker import SageMaker


class SageMakerTests(unittest.TestCase):
    def test_selection_and_limits(self):
        with patch.dict(os.environ, {"IAC_LLM_PROVIDER": "sagemaker", "IAC_MODEL_ID": "magi-stage",
                                      "AWS_REGION": "us-east-1"}, clear=True):
            with patch("iac_studio.llm.sagemaker.configured_sagemaker") as factory:
                configured_providers()
                factory.assert_called_once_with("magi-stage", "us-east-1", 45, 1800)
            os.environ["IAC_MODEL_ID"] = "https://untrusted.example"
            with self.assertRaises(ValueError):
                configured_providers()

    def test_request_transport_and_cloudwatch_do_not_log_content(self):
        client = Mock()
        action = {"lookup": "search_aws_documentation"}
        stream = io.BytesIO(json.dumps({"finish_reason": "stop", "text": json.dumps(action)}).encode())
        client.invoke_endpoint.return_value = {"ContentType": "application/json", "Body": stream}
        with patch.dict(os.environ, {"IAC_CLOUDWATCH_EMF": "1"}), redirect_stdout(io.StringIO()) as output:
            result = SageMaker(client, "stage").generate("confidential", {"allowed_responses": [action]})
        self.assertTrue(stream.closed)
        self.assertEqual(action, result)
        self.assertEqual("stage", client.invoke_endpoint.call_args.kwargs["EndpointName"])
        self.assertEqual("confidential", json.loads(client.invoke_endpoint.call_args.kwargs["Body"])["prompt"])
        self.assertNotIn("confidential", output.getvalue())
        self.assertEqual(0, json.loads(output.getvalue())["Errors"])

    def test_rejects_incomplete_oversized_and_unlisted_actions(self):
        client = Mock()
        for body in [b"not json", b" " * 262145, b'{"finish_reason":"length","text":"{}"}',
                     json.dumps({"finish_reason": "stop", "text": '{"lookup":"deploy"}'}).encode()]:
            client.invoke_endpoint.return_value = {"ContentType": "application/json", "Body": io.BytesIO(body)}
            with self.assertRaises(AgentError) as raised:
                SageMaker(client, "stage").generate("request", {"allowed_responses": [{"lookup": "docs"}]})
            self.assertEqual("MODEL_OUTPUT_INVALID", raised.exception.code)

    def test_aws_throttle_is_retryable_and_sanitized(self):
        client = Mock()
        error = RuntimeError("private response")
        error.response = {"ResponseMetadata": {"HTTPStatusCode": 429}}
        client.invoke_endpoint.side_effect = error
        with self.assertRaises(AgentError) as caught:
            SageMaker(client, "stage").generate("request", {})
        self.assertTrue(caught.exception.retryable)
        self.assertNotIn("private", str(caught.exception))
