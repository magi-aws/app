"""Read-only Terraform resource attributes for the app inspector; never executes Terraform."""

import hcl2
from hcl2.utils import SerializationOptions


PUBLIC_ACCESS_FLAGS = ('block_public_acls', 'block_public_policy', 'ignore_public_acls', 'restrict_public_buckets')
SINGLE_BLOCKS = {'metadata_options', 'root_block_device', 'rule',
                 'apply_server_side_encryption_by_default', 'versioning_configuration'}


def ref(address):
    return '${' + address + '}'


def _attributes(fields):
    result = {}
    for name, value in fields.items():
        if name == '__is_block__':
            continue
        if name in SINGLE_BLOCKS and isinstance(value, list) and len(value) == 1:
            value = _attributes(value[0])
        result[name] = value
    return result


def load_hcl(source):
    parsed = hcl2.loads(source, serialization_options=SerializationOptions(with_comments=False, strip_string_quotes=True))
    resources = {}
    for block in parsed.get('resource', []):
        for kind, names in block.items():
            group = resources.setdefault(kind, {})
            if group.keys() & names.keys():
                raise ValueError('Duplicate Terraform resource')
            group.update({name: _attributes(fields) for name, fields in names.items()})
    return {'resource': resources}
