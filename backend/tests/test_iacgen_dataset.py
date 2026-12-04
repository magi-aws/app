"""The CloudFormation corpus must remain original and separate from model context."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest


APP = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location('iacgen_dataset_tests', APP / 'scripts/iacgen-dataset.py')
dataset = module_from_spec(SPEC)
SPEC.loader.exec_module(dataset)


class IaCGenDatasetTests(unittest.TestCase):
    def setUp(self):
        self.document = json.loads((APP / 'eval/iacgen-native.json').read_text())

    def test_frozen_corpus_keeps_original_format_and_all_five_difficulties(self):
        cases = dataset.validate(self.document)
        self.assertEqual(153, len(cases))
        self.assertEqual({1, 2, 3, 4, 5}, {case['difficulty'] for case in cases})
        self.assertEqual('We need a CloudFormation template that creates an AWS SQS queue with basic configuration.',
                         cases[0]['steps'][0]['message'])
        self.assertTrue(all(set(case['steps'][0]) == {'message', 'expected'} for case in cases))

    def test_cannot_relabel_a_cloudformation_case_as_supported_generation(self):
        for key, value in [('capability', 'supported'),
                           ('steps', [{'message': 'Generate Terraform.', 'expected': {'action': 'generate'}}])]:
            with self.subTest(key=key):
                changed = deepcopy(self.document)
                changed['cases'][0][key] = value
                with self.assertRaises(ValueError):
                    dataset.validate(changed)

    def test_rejects_duplicate_ids_and_missing_cases(self):
        changed = deepcopy(self.document)
        changed['cases'][1] = deepcopy(changed['cases'][0])
        with self.assertRaises(ValueError):
            dataset.validate(changed)
        changed = deepcopy(self.document)
        changed['cases'].pop()
        with self.assertRaises(ValueError):
            dataset.validate(changed)
