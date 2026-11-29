"""Read the configuration behind resources in a published architecture."""

import json
from typing import Annotated

from fastapi import FastAPI, Path

from iac_agent.api import RunID
from iac_agent.hcl import load_hcl
from iac_agent.service import RequestError, RunStore
from iac_agent.terraform import PUBLIC_ACCESS_FLAGS, ref


ResourceAddress = Annotated[str, Path(pattern=r"^[a-z0-9_]+\.[a-z0-9_-]+$", max_length=160)]


def describe_resource(run: dict, address: str) -> dict:
    files = run.get("files", {})
    if run["status"] != "SUCCEEDED" or "graph.json" not in files:
        raise RequestError(404, "ARTIFACT_NOT_FOUND", "This run has no published architecture.")
    graph = json.loads(files["graph.json"])
    nodes = {node["id"]: node for node in graph["nodes"]}
    node = nodes.get(address)
    if node is None:
        raise RequestError(404, "RESOURCE_NOT_FOUND", "This resource is not in the published architecture.")
    if "main.tf" in files:
        document = load_hcl(files["main.tf"])
    elif "main.tf.json" in files:
        document = json.loads(files["main.tf.json"])
    else:
        raise RequestError(404, "ARTIFACT_NOT_FOUND", "This run has no published Terraform configuration.")

    resources = document["resource"]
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


def add_resource_route(app: FastAPI, store: RunStore) -> None:
    @app.get("/api/v1/runs/{run_id}/resources/{address}")
    def inspect_resource(run_id: RunID, address: ResourceAddress):
        return describe_resource(store.get(run_id), address)
