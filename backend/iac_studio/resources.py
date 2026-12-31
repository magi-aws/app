"""Read the configuration behind resources in a published architecture."""

import hashlib
import json
from functools import lru_cache
from typing import Annotated

from fastapi import FastAPI, Path

from .http import RunID
from .identity import current_actor
from .contracts import RequestError
from .terraform import PUBLIC_ACCESS_FLAGS, load_hcl, ref


ResourceAddress = Annotated[str, Path(pattern=r"^[a-z0-9_]+\.[a-z0-9_-]+$", max_length=160)]


# Auxiliary declarations belong to the referenced node, regardless of local name.
CHILDREN = {
    "aws_s3_bucket_policy": ("bucket", "policy"),
    "aws_s3_bucket_ownership_controls": ("bucket", "ownership"),
    "aws_s3_object": ("bucket", "object"),
    "aws_s3_bucket_public_access_block": ("bucket", "public_access"),
    "aws_s3_bucket_server_side_encryption_configuration": ("bucket", "encryption"),
    "aws_s3_bucket_versioning": ("bucket", "versioning"),
    "aws_security_group_rule": ("security_group_id", "security_group_rule"),
    "aws_vpc_security_group_ingress_rule": ("security_group_id", "ingress"),
    "aws_vpc_security_group_egress_rule": ("security_group_id", "egress"),
    "aws_route_table_association": ("route_table_id", "association"),
    "aws_route": ("route_table_id", "route"),
}


def published_source(run):
    files = run.get("files", {})
    path = "main.tf" if "main.tf" in files else "main.tf.json"
    if run["status"] != "SUCCEEDED" or "graph.json" not in files or path not in files:
        raise RequestError(404, "ARTIFACT_NOT_FOUND", "This run has no published architecture.")
    manifest = json.loads(files.get("manifest.json", "{}"))
    hashes = manifest.get("artifacts", {})
    digest = hashlib.sha256(files[path].encode()).hexdigest()
    if (manifest.get("candidate_sha256") != digest
            or hashes.get(path, {}).get("sha256") != digest
            or hashes.get("graph.json", {}).get("sha256") != hashlib.sha256(files["graph.json"].encode()).hexdigest()):
        raise RequestError(409, "SOURCE_MISMATCH", "Published source does not match the architecture.")

    return _index(current_actor.get().id, run.get("run_id"), digest, files["graph.json"], path, files[path])


# Authorization and both file hashes are checked on every read, including cache hits.
@lru_cache(maxsize=8)
def _index(actor_id, run_id, digest, graph_text, path, source):
    graph = json.loads(graph_text)
    if graph.get("candidate_sha256") != digest:
        raise RequestError(409, "SOURCE_MISMATCH", "Published source does not match the architecture.")
    nodes = {node["id"] for node in graph["nodes"]}
    references = {ref(f"{address}.id"): address for address in nodes}
    if path == "main.tf":
        document, locations = load_hcl(source)
    else:
        document = json.loads(source)
        locations = {f"{kind}.{name}": {"pointer": f"/resource/{kind}/{name}"}
                     for kind, names in document["resource"].items() for name in names}

    # In the web package the EC2 instance references its profile and role by name.
    resources = document["resource"]
    profiles = {config["iam_instance_profile"]: f"aws_instance.{name}"
                for name, config in resources.get("aws_instance", {}).items()
                if "iam_instance_profile" in config and f"aws_instance.{name}" in nodes}
    roles = {config["role"]: profiles[ref(f"aws_iam_instance_profile.{name}.name")]
             for name, config in resources.get("aws_iam_instance_profile", {}).items()
             if "role" in config and ref(f"aws_iam_instance_profile.{name}.name") in profiles}
    origins = {origin.get("origin_access_control_id"): f"aws_cloudfront_distribution.{name}"
               for name, config in resources.get("aws_cloudfront_distribution", {}).items()
               for origin in config.get("origin", []) if f"aws_cloudfront_distribution.{name}" in nodes}
    blocks = []
    for address, location in locations.items():
        kind, name = address.split(".", 1)
        config = document["resource"][kind][name]
        count = config.get("count")
        static_count = address in nodes and type(count) is int and count > 0
        if "for_each" in config or ("count" in config and not static_count):
            continue
        if address in nodes:
            owner, role = address, "primary"
        elif kind in CHILDREN:
            field, role = CHILDREN[kind]
            owner = references.get(config.get(field))
        elif kind == "aws_cloudfront_origin_access_control":
            owner, role = origins.get(ref(f"{address}.id")), "origin_access"
        elif kind == "aws_iam_instance_profile":
            owner, role = profiles.get(ref(f"{address}.name")), "profile"
        elif kind == "aws_iam_role":
            owner, role = roles.get(ref(f"{address}.name")), "role"
        elif kind == "aws_iam_role_policy_attachment":
            owner, role = roles.get(config.get("role")), "policy"
        else:
            continue
        if owner:
            blocks.append(dict(address=address, node=owner, role=role, **location))
    index = dict(path=path, sha256=digest, blocks=blocks)
    if "provider_location" in document:
        index["provider"] = dict(node="region", address="provider.aws", role="primary", **document["provider_location"])
    return graph, {**resources, "data": document.get("data", {})}, index


def describe_resource(run: dict, address: str) -> dict:
    graph, resources, index = published_source(run)
    nodes = {node["id"]: node for node in graph["nodes"]}
    node = nodes.get(address)
    if node is None:
        raise RequestError(404, "RESOURCE_NOT_FOUND", "This resource is not in the published architecture.")
    kind, name = address.split(".")
    configuration = resources.get(kind, {}).get(name)
    if configuration is None:
        raise RequestError(404, "RESOURCE_NOT_FOUND", "This resource is not in the published Terraform.")
    target = ref(f"{address}.id")
    by_reference = {ref(f"{name}.id"): name for name in nodes}
    related = []

    def links(label, references):
        addresses = list(dict.fromkeys(by_reference[item] for item in references if item in by_reference))
        if addresses:
            related.append({"label": label, "addresses": addresses})

    def referring(resource_type, field):
        return [ref(f"{resource_type}.{name}.id") for name, config in resources.get(resource_type, {}).items()
                if config.get(field) == target]

    if kind == "aws_vpc":
        links("Subnets", referring("aws_subnet", "vpc_id"))
    elif kind == "aws_subnet":
        links("Route tables", [config["route_table_id"] for config in resources.get("aws_route_table_association", {}).values()
                              if config.get("subnet_id") == target])
        links("EC2 instances", referring("aws_instance", "subnet_id"))
    elif kind == "aws_autoscaling_group":
        links("Private subnets", configuration["vpc_zone_identifier"])
        links("Launch template", [configuration["launch_template"]["id"]])
        links("Target groups", [arn.replace(".arn}", ".id}") for arn in configuration["target_group_arns"]])
    elif kind == "aws_launch_template":
        links("Security groups", configuration["network_interfaces"]["security_groups"])
    elif kind == "aws_instance":
        links("Security groups", configuration.get("vpc_security_group_ids", []))
    elif kind == "aws_security_group":
        links("Referenced by EC2 instances", [ref(f"aws_instance.{name}.id")
                                              for name, config in resources.get("aws_instance", {}).items()
                                              if target in config.get("vpc_security_group_ids", [])])
    elif kind == "aws_route_table":
        links("Associated subnets", [config["subnet_id"] for config in resources.get("aws_route_table_association", {}).values()
                                    if config.get("route_table_id") == target])

    result = {**node, "region": graph["region"], "configuration": configuration, "related": related}
    result["source_blocks"] = [dict(block, path=index["path"], sha256=index["sha256"])
                               for block in index["blocks"] if block["node"] == address]
    # Include owned settings without mutating the cached primary declaration.
    result["children"] = {}
    for block in result["source_blocks"]:
        if block["role"] != "primary":
            child, key = block["address"].split(".", 1)
            result["children"][block["address"]] = resources[child][key]
    if kind in ("aws_cloudfront_distribution", "aws_iam_policy", "aws_iam_role_policy"):
        result["lookups"] = {key: body.get("arn") or body.get("name")
                             for key, body in resources["data"].items() if key.startswith("data.aws_")}
    if kind in ("aws_route_table", "aws_security_group"):
        # Blueprint routes and rules are also graph nodes in their own right.
        child, field = (("aws_route", "route_table_id") if kind == "aws_route_table"
                        else ("aws_security_group_rule", "security_group_id"))
        for key, body in resources.get(child, {}).items():
            if body.get(field) == target:
                result["children"][f"{child}.{key}"] = body
    if kind == "aws_s3_bucket":
        def bucket_setting(resource_type):
            return next((config for config in resources.get(resource_type, {}).values() if config.get("bucket") == target), {})

        access = bucket_setting("aws_s3_bucket_public_access_block")
        encryption = bucket_setting("aws_s3_bucket_server_side_encryption_configuration")
        versioning = bucket_setting("aws_s3_bucket_versioning")
        result["bucket_settings"] = {
            "public_access_blocked": all(access.get(flag) is True for flag in PUBLIC_ACCESS_FLAGS) if access else None,
            "encryption": encryption.get("rule", {}).get("apply_server_side_encryption_by_default", {}).get("sse_algorithm"),
            "versioning": versioning.get("versioning_configuration", {}).get("status", "Not declared"),
        }
    return result


def add_resource_route(app: FastAPI, engine) -> None:
    @app.get("/api/v1/runs/{run_id}/source-index")
    def source_index(run_id: RunID):
        return published_source(engine.get_run(run_id))[2]

    @app.get("/api/v1/runs/{run_id}/resources/{address}")
    def inspect_resource(run_id: RunID, address: ResourceAddress):
        return describe_resource(engine.get_run(run_id), address)


def edit_preview(engine, run_id, body):
    from difflib import unified_diff

    result = engine.edit_run(run_id, body)
    sources = result.pop("sources", None)
    if not sources:
        return result

    def groups(files):
        _, _, index = published_source(dict(files=files, run_id=run_id, status="SUCCEEDED"))
        source = files["main.tf"].encode()
        groups = {}
        cursor = 0
        for block in sorted(index["blocks"], key=lambda b: b["start_byte"]):
            start, end = block["start_byte"], block["end_byte"]
            groups.setdefault("Terraform", []).append(source[cursor:start])
            groups.setdefault(block["node"], []).append(source[start:end])
            cursor = end
        groups.setdefault("Terraform", []).append(source[cursor:])
        return {key: b"\n".join(part for part in parts if part.strip()).decode().splitlines()
                for key, parts in groups.items()}

    before, after = map(groups, sources)
    if all("template.yaml" in files for files in sources):
        lines = [files["template.yaml"].splitlines() for files in sources]
        result["cloud_diff"] = "\n".join(unified_diff(*lines, "template.yaml", "template.yaml", lineterm=""))
        result["cloud_status"] = json.loads(sources[1]["cfn-lint.json"])["status"]
    result["diffs"] = {}
    for node in sorted(before.keys() | after.keys()):
        diff = list(unified_diff(before.get(node, []), after.get(node, []), "main.tf", "main.tf", lineterm=""))
        if diff:
            result["diffs"][node] = "\n".join(diff)
            if node != "Terraform" and node not in result["affected"]:
                result["effects"].append(node)
                result["affected"].append(node)
    if "application" in result["changes"]:
        lines = [files["design.json"].splitlines() for files in sources]
        result["diffs"]["design.json"] = "\n".join(unified_diff(*lines, "design.json", "design.json", lineterm=""))
    return result
