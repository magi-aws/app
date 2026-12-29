"""Exercise the existing model boundary with an over-broad proposal."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from iac_studio.assistant.routing import component_proposal
from iac_studio.resources import edit_preview
from iac_agent.contracts import RequestError
from iac_agent.edits import edit
from iac_agent.workflow import Workflow


class ComponentProposalTests(unittest.TestCase):
    def test_unselected_component_requires_confirmation(self):
        import json
        workflow = Workflow()
        text = "Create isolated EC2 in Singapore, no inbound, no NAT and a private S3 bucket."
        run = workflow.run(text, [], lambda *_: None)
        run.update(run_version=1, requirements=json.loads(run["files"]["requirements.json"]),
                   messages=[{"role": "user", "text": text}])
        store = Mock()
        store.get.return_value = run
        service = SimpleNamespace(store=store, workflow=workflow)
        engine = SimpleNamespace(edit_run=lambda identifier, body: edit(service, identifier, body))
        fields = engine.edit_run("run", {"action": "schema"})["fields"]
        model = Mock()
        model.generate.return_value = {"changes": {"instance_type": "t3.small", "versioning": True},
                                       "reasons": {"versioning": "recovery"}}
        scope = "aws_instance.app"
        context = {"attachments": [{"id": scope}], "run": run, "conversation": run["messages"]}
        self.assertIsNone(component_proposal(model, "What is this server?", context, fields))
        model.generate.assert_not_called()
        reasons = {}
        changes = component_proposal(model, "Make this server larger", context, fields, reasons)
        self.assertEqual(reasons, {"versioning": "Keep earlier copies for file recovery."})
        body = dict(action="preview", version=1, scope=scope, changes=changes, language="en")
        preview = edit_preview(engine, "run", body)
        self.assertEqual(preview["outside"], ["versioning"])
        self.assertEqual(preview["effects"], ["aws_s3_bucket.app"])
        self.assertEqual(set(preview["diffs"]), {"aws_s3_bucket.app", scope})
        with self.assertRaises(RequestError):
            edit_preview(engine, "run", dict(body, action="apply", token=preview["token"]))
        store.apply_edit.assert_not_called()
