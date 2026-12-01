#!/usr/bin/env python3
"""Build/run the test stack on Docker or the user's Ubuntu WSL Docker daemon.

Source context is streamed through stdin, so cross-distribution paths never need
to be mounted into Ubuntu. Credentials, databases and Git checkouts are excluded.
"""

import argparse
import base64
import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
EXCLUDED = {
    ".git",
    ".env",
    ".env.local",
    ".venv",
    "node_modules",
    ".iac-agent",
    "__pycache__",
    ".aws",
    "dist",
}


def docker_command(distribution=None):
    if distribution:
        return [
            "wsl.exe",
            "-d",
            distribution,
            "-u",
            "root",
            "--cd",
            "/",
            "--exec",
            "docker",
        ]
    if shutil.which("docker"):
        return ["docker"]
    if shutil.which("wsl.exe"):
        return [
            "wsl.exe",
            "-d",
            "Ubuntu",
            "-u",
            "root",
            "--cd",
            "/",
            "--exec",
            "docker",
        ]
    raise SystemExit(
        "Docker is unavailable. Install Docker or configure the Ubuntu WSL daemon."
    )


def context():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for relative in [
            "app/frontend",
            "app/backend",
            "app/scripts",
            "app/infra/docker",
            "multi-agent-system",
        ]:
            directory = ROOT / relative
            for parent, directories, files in os.walk(directory):
                directories[:] = sorted(
                    name
                    for name in directories
                    if name not in EXCLUDED and not name.endswith(".egg-info")
                )
                for name in sorted(files):
                    item = Path(parent) / name
                    if name.startswith(".env") or item.is_symlink():
                        continue
                    archive.add(
                        item, arcname=str(item.relative_to(ROOT)), recursive=False
                    )
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["build", "up", "test", "ps", "logs", "down", "config"]
    )
    parser.add_argument(
        "--wsl",
        help="Docker host distribution; defaults to Ubuntu if Docker is not installed locally.",
    )
    args = parser.parse_args()
    command = docker_command(args.wsl)
    if args.action == "build":
        source = context()
        if command[0] == "wsl.exe":
            # WSL's Windows interop stdin is not a reliable binary tar stream.
            # Send ASCII base64, decode inside Ubuntu, and remove the temporary context.
            script = """import base64, io, subprocess, sys, tarfile, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory(prefix='magi-build-') as directory:
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(sys.stdin.buffer.read()))) as archive:
        archive.extractall(directory, filter='data')
    subprocess.run(['docker','build','-t','magi-aws:test','-f',str(Path(directory)/'app/infra/docker/Dockerfile'),directory],check=True)
"""
            encoded = base64.b64encode(script.encode()).decode()
            expression = "exec(__import__('base64').b64decode('" + encoded + "'))"
            subprocess.run(
                [*command[:-1], "python3", "-c", expression],
                input=base64.b64encode(source),
                check=True,
            )
        else:
            subprocess.run(
                [
                    *command,
                    "build",
                    "-t",
                    "magi-aws:test",
                    "-f",
                    "app/infra/docker/Dockerfile",
                    "-",
                ],
                input=source,
                check=True,
            )
        return
    compose = [*command, "compose", "-p", "magi-test", "-f", "-"]
    action = {
        "up": ["up", "-d"],
        "test": ["--profile", "test", "run", "--rm", "tests"],
        "ps": ["ps"],
        "logs": ["logs", "--tail", "80"],
        "down": ["down"],
        "config": ["config", "--quiet"],
    }[args.action]
    # down deliberately preserves named volumes; never removes user data by default.
    subprocess.run(
        [*compose, *action],
        input=(APP / "infra/docker/compose.yaml").read_bytes(),
        check=True,
    )


if __name__ == "__main__":
    main()
