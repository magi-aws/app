import hashlib
import json
import unittest

from iac_studio.contracts import RequestError
from iac_studio.resources import describe_resource


def published(source, *addresses):
    digest = hashlib.sha256(source.encode()).hexdigest()
    files = {'main.tf': source, 'graph.json': json.dumps({
        'region': 'eu-central-1', 'candidate_sha256': digest, 'nodes': [{'id': key} for key in addresses]})}
    files['manifest.json'] = json.dumps({'candidate_sha256': digest, 'artifacts': {
        key: {'sha256': hashlib.sha256(value.encode()).hexdigest()} for key, value in files.items()}})
    return {'status': 'SUCCEEDED', 'files': files}


class SourceBlocks(unittest.TestCase):
    def test_static_count_has_one_source_declaration(self):
        address = "aws_instance.servers"
        source = 'resource "aws_instance" "servers" { count = 2 }'
        block, = describe_resource(published(source, address), address)["source_blocks"]
        self.assertEqual(address, block["address"])
        dynamic = published(source.replace("2", "var.count"), address)
        self.assertEqual([], describe_resource(dynamic, address)["source_blocks"])

    def test_exact_utf8_slices(self):
        first = 'resource "aws_subnet" "one" { cidr_block = "10.20.1.0/24" }'
        second = '''resource "aws_subnet" "two" {
  cidr_block = "10.20.2.0/24"
  tags = { Name = "}" }
  note = <<EOF
  } {
EOF
  /* } */
}'''
        source = '# mạng\n' + first + ' ' + second + ' # }\n'
        run = published(source, 'aws_subnet.one', 'aws_subnet.two')
        for address, expected in [('aws_subnet.one', first), ('aws_subnet.two', second)]:
            block, = describe_resource(run, address)['source_blocks']
            self.assertEqual(expected.encode(), source.encode()[block['start_byte']:block['end_byte']])
            self.assertEqual((2, 2 + expected.count('\n')), (block['start_line'], block['end_line']))

    def test_reference_and_integrity(self):
        source = '''resource "aws_s3_bucket" "one" {}
resource "aws_s3_bucket" "two" {}
resource "aws_s3_bucket_versioning" "one" { bucket = aws_s3_bucket.two.id }'''
        run = published(source, 'aws_s3_bucket.one', 'aws_s3_bucket.two')
        self.assertEqual(['primary', 'versioning'], [b['role'] for b in
                         describe_resource(run, 'aws_s3_bucket.two')['source_blocks']])
        self.assertEqual(1, len(describe_resource(run, 'aws_s3_bucket.one')['source_blocks']))
        for path in ('main.tf', 'graph.json'):
            with self.assertRaises(RequestError):
                describe_resource({**run, 'files': {**run['files'], path: run['files'][path] + ' '}}, 'aws_s3_bucket.one')

    def test_related_declarations_have_a_specific_role(self):
        source = '''resource "aws_route_table" "private" {}
resource "aws_route_table_association" "two" {
  route_table_id = aws_route_table.private.id
  subnet_id = aws_subnet.two.id
}
resource "aws_security_group" "server" {}
resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.server.id
}'''
        run = published(source, 'aws_route_table.private', 'aws_security_group.server')
        for node, role in [('aws_route_table.private', 'association'), ('aws_security_group.server', 'ingress')]:
            primary, child = describe_resource(run, node)['source_blocks']
            self.assertEqual('primary', primary['role'])
            self.assertEqual((node, role), (child['node'], child['role']))

    def test_standalone_routes_belong_only_to_the_referenced_table(self):
        source = '''provider "aws" { region = "eu-central-1" }
resource "aws_route_table" "a" {}
resource "aws_route_table" "b" {}
resource "aws_route" "a" {
  route_table_id = aws_route_table.b.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id = aws_internet_gateway.app.id
}'''
        for extra in [(), ('aws_route.a',)]:
            run = published(source, 'aws_route_table.a', 'aws_route_table.b', *extra)
            self.assertFalse(describe_resource(run, 'aws_route_table.a')['children'])
            route = describe_resource(run, 'aws_route_table.b')['children']['aws_route.a']
            self.assertEqual('0.0.0.0/0', route['destination_cidr_block'])
            self.assertEqual('${aws_internet_gateway.app.id}', route['gateway_id'])
