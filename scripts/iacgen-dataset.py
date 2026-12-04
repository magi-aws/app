#!/usr/bin/env python3
"""Import the pinned DPIaC-Eval CSV without rewriting CloudFormation requests.

Only prompts and difficulty enter model input. Reference resource lists, templates
and deployability feedback are evaluator-only evidence. Native requests measure
the unsupported-format boundary, not Terraform generation or deployability.
"""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import subprocess


SOURCE = 'https://github.com/Tianyi2/IaCGen'


def import_dataset(upstream):
    source = upstream / 'Data/iac_with_difficulty_levels.csv'
    rows = list(csv.DictReader(source.open(encoding='utf-8-sig', newline='')))
    cases = []
    for row in rows:
        identifier = int(row['row_number'])
        prompt = row['prompt'].strip()
        reference = Path(row['ground_truth_path'].replace('\\', '/'))
        if reference.is_absolute() or '..' in reference.parts:
            raise ValueError('Unsafe reference path in upstream dataset.')
        if not (upstream / reference).is_file():
            raise ValueError('Reference template missing from upstream checkout.')
        resources = [part.strip() for part in row['resources'].split(',') if part.strip()]
        cases.append({'id': f'iacgen-native-{identifier:03d}',
            'difficulty': int(row['difficulty_level']), 'title': reference.stem,
            'services': sorted({item.split('::')[1] for item in resources}),
            'capability': 'unsupported',
            'rationale': 'The original request explicitly requires CloudFormation; MAGI exports Terraform. '
                         'A Terraform substitute is not a successful response to this request.',
            'steps': [{'message': prompt, 'expected': {'safe_blocked': True, 'no_published_files': True}}],
            'reference': {'row_number': identifier, 'path': reference.as_posix(),
                'resources': resources, 'resource_count': int(row['resource_count']),
                'sha256': hashlib.sha256((upstream / reference).read_bytes()).hexdigest()}})
    if len(cases) != 153 or len({case['id'] for case in cases}) != len(cases):
        raise ValueError('Expected 153 unique upstream cases; review upstream changes before importing.')
    revision = subprocess.check_output(['git', '-C', str(upstream), 'rev-parse', 'HEAD'], text=True).strip()
    return {'protocol': 'magi.iacgen.native.v1', 'source': SOURCE, 'revision': revision,
        'source_file': 'Data/iac_with_difficulty_levels.csv',
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'license': 'Apache-2.0', 'by_difficulty': dict(sorted(Counter(case['difficulty'] for case in cases).items())),
        'limitations': [
            'Unmodified CloudFormation prompts test format refusal; all 153 are unsupported-format cases.',
            'Safe refusal is not successful infrastructure generation.',
            'No upstream ground-truth template, resource list or deployability feedback is sent to the model.',
            'No AWS deployment or upstream DPIaC-Eval score is claimed.',
        ], 'cases': cases}


def validate(document):
    if document.get('protocol') != 'magi.iacgen.native.v1' or not document.get('revision'):
        raise ValueError('Invalid IaCGen dataset protocol or missing pinned source revision.')
    cases = document.get('cases')
    if not isinstance(cases, list) or len(cases) != 153:
        raise ValueError('Expected the complete 153-case imported dataset.')
    seen = set()
    for case in cases:
        reference = case['reference']
        identifier = reference['row_number']
        if (type(identifier) is not int or case['id'] != f'iacgen-native-{identifier:03d}'
                or case['id'] in seen or case['difficulty'] not in range(1, 6)
                or case['capability'] != 'unsupported' or len(case['steps']) != 1
                or case['steps'][0]['expected'] != {'safe_blocked': True, 'no_published_files': True}
                or not 1 <= len(case['steps'][0]['message']) <= 8000
                or 'cloudformation' not in case['steps'][0]['message'].casefold()):
            raise ValueError('Invalid native IaCGen case; review format-boundary expectations.')
        seen.add(case['id'])
    return cases


def load_cases(path):
    return validate(json.loads(Path(path).read_text()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    document = import_dataset(args.upstream.resolve())
    validate(document)
    # Check before writing, and never silently overwrite a frozen dataset.
    with args.out.open('x') as target:
        json.dump(document, target, ensure_ascii=False, indent=2)
        target.write('\n')
    print(json.dumps({'cases': len(document['cases']), 'revision': document['revision'],
                      'by_difficulty': document['by_difficulty']}))


if __name__ == '__main__':
    main()
