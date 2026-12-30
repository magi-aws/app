"""Read-only Terraform resource attributes for the app inspector; never executes Terraform."""

import hcl2
from hcl2.utils import SerializationOptions


PUBLIC_ACCESS_FLAGS = ('block_public_acls', 'block_public_policy', 'ignore_public_acls', 'restrict_public_buckets')
SINGLE_BLOCKS = {'launch_template', 'network_interfaces', 'block_device_mappings', 'ebs', 'iam_instance_profile',
                 'instance_refresh', 'preferences', 'target_tracking_configuration', 'predefined_metric_specification',
                 'metadata_options', 'root_block_device', 'rule',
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
    tree = hcl2.parses_to_tree(source)
    declarations = [block for block in tree.children[0].children
                    if block.data == "block" and block.children[0].children[0] == "resource"]
    parsed = hcl2.serialize(hcl2.transform(tree), serialization_options=SerializationOptions(with_comments=False, strip_string_quotes=True))
    resources = {}
    locations = {}
    cursor = offset = 0
    for block, declaration in zip(parsed.get('resource', []), declarations, strict=True):
        meta = declaration.meta
        start = offset + len(source[cursor:meta.start_pos].encode())
        cursor = meta.end_pos
        offset = start + len(source[meta.start_pos:cursor].encode())
        for kind, names in block.items():
            group = resources.setdefault(kind, {})
            if group.keys() & names.keys():
                raise ValueError('Duplicate Terraform resource')
            group.update({name: _attributes(fields) for name, fields in names.items()})
            for name in names:
                locations[f'{kind}.{name}'] = dict(start_line=meta.line, end_line=meta.end_line,
                                                  start_column=meta.column, end_column=meta.end_column,
                                                  start_byte=start, end_byte=offset)
    # Region belongs to the provider, outside the resource declarations.
    document = {'resource': resources, 'data': {}}
    for block in parsed.get('data', []):
        for kind, names in block.items():
            document['data'].update({f'data.{kind}.{key}': _attributes(body) for key, body in names.items()})
    for block in tree.children[0].children:
        if block.data == 'block' and block.children[0].children[0] == 'provider':
            meta = block.meta
            document['provider_location'] = dict(start_line=meta.line, end_line=meta.end_line,
                start_column=meta.column, end_column=meta.end_column,
                start_byte=len(source[:meta.start_pos].encode()), end_byte=len(source[:meta.end_pos].encode()))
            break
    return document, locations
