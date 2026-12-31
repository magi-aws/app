#!/usr/bin/env python3
"""Build/run the test stack on Docker or the user's Ubuntu WSL Docker daemon.

Source context is streamed through stdin, so cross-distribution paths never need
to be mounted into Ubuntu. Credentials, databases and Git checkouts are excluded.
"""

import argparse
import base64
import io
import json
import os
from pathlib import Path
import shutil
import secrets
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
    "dist-admin",
}
APP_MODEL_SETTINGS = {
    "IAC_LLM_PROVIDER", "IAC_MODEL_ID", "IAC_MODEL_TIMEOUT", "IAC_MODEL_MAX_TOKENS",
    "DEEPSEEK_API_KEY", "GEMINI_API_KEY", "IAC_LLM_BASE_URL", "IAC_LLM_API_KEY",
    "IAC_LLM_JSON_MODE", "AWS_REGION", "AWS_DEFAULT_REGION",
}


def app_model_settings(path):
    """Read an explicit private runtime file; never inherit engine settings silently."""
    if path.stat().st_size > 65536:
        raise ValueError("App model configuration exceeds 64 KiB.")
    value = json.loads(path.read_text())
    if (not isinstance(value, dict) or not value or set(value) - APP_MODEL_SETTINGS
            or any(not isinstance(item, str) or '\0' in item for item in value.values())):
        raise ValueError("App model configuration must contain only supported model settings as strings.")
    if value.get("IAC_LLM_PROVIDER") not in {"fixture", "deepseek", "gemini", "openai-compatible", "bedrock"}:
        raise ValueError("App model configuration requires a supported IAC_LLM_PROVIDER.")
    # Compose interpolates dollar signs even in JSON values. Preserve literal keys.
    return {key: item.replace('$', '$$') for key, item in value.items()}


def observability_settings(path, *, create=False):
    names = {'LF_DATABASE_PASSWORD', 'LF_NEXTAUTH_SECRET', 'LF_SALT', 'LF_ENCRYPTION_KEY',
             'LF_CLICKHOUSE_PASSWORD', 'LF_REDIS_PASSWORD', 'LF_MINIO_PASSWORD', 'LF_ADMIN_PASSWORD',
             'LANGFUSE_PUBLIC_KEY', 'LANGFUSE_SECRET_KEY'}
    if create and not path.exists():
        value = {name: secrets.token_hex(32) for name in names}
        value.update(LANGFUSE_PUBLIC_KEY='pk-lf-'+secrets.token_hex(16),
                     LANGFUSE_SECRET_KEY='sk-lf-'+secrets.token_hex(32))
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'x', opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
            json.dump(value, file, indent=2)
    if path.stat().st_size > 65536:
        raise ValueError('Observability configuration exceeds 64 KiB.')
    value = json.loads(path.read_text())
    if (not isinstance(value, dict) or set(value) != names
            or any(not isinstance(item, str) or not item or not all(c.isalnum() or c == '-' for c in item) for item in value.values())):
        raise ValueError('Invalid private observability configuration.')
    return value


def database_settings():
    path = APP / "backend/.env.postgres.json"
    keys = ("POSTGRES_PASSWORD", "APP_PASSWORD", "ENGINE_PASSWORD")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
            json.dump({key: secrets.token_hex(32) for key in keys}, file)
    if path.is_symlink() or path.stat().st_mode & 0o777 != 0o600:
        raise ValueError("Private database settings require mode 600.")
    return json.loads(path.read_text())


def runtime_compose(command, action, settings, observability=None):
    """Stream a private app-only override to the Docker host, outside build context."""
    payload = {
        "compose": (APP / "infra/docker/compose.yaml").read_text(),
        "override": {"services": {"app": {"environment": settings}}},
        "action": action,
        "observability": (APP / 'infra/docker/observability.yaml').read_text() if observability else None,
        "environment": observability or {},
        "database": database_settings(),
    }
    script = """import base64, json, os, subprocess, sys, tempfile
from pathlib import Path
value = json.loads(base64.b64decode(sys.stdin.buffer.read()))
with tempfile.TemporaryDirectory(prefix='magi-runtime-') as directory:
    compose = Path(directory) / 'compose.yaml'
    override = Path(directory) / 'app-model.json'
    compose.write_text(value['compose'])
    override.write_text(json.dumps(value['override']))
    os.chmod(override, 0o600)
    files = ['-f',str(compose),'-f',str(override)]
    if value.get('observability'):
        extra = Path(directory) / 'observability.yaml'
        extra.write_text(value['observability'])
        files += ['-f',str(extra)]
    environment = dict(os.environ, **value['database'], **value['environment'])
    subprocess.run(['docker','compose','-p','magi-test',*files,*value['action']],check=True,env=environment)
"""
    if command[0] == "wsl.exe":
        encoded = base64.b64encode(script.encode()).decode()
        runner = [*command[:-1], "python3", "-c", "exec(__import__('base64').b64decode('" + encoded + "'))"]
    else:
        runner = [os.sys.executable, "-c", script]
    subprocess.run(runner, input=base64.b64encode(json.dumps(payload).encode()), check=True)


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
        "action", choices=["build", "up", "observe", "test", "ps", "logs", "down", "config"]
    )
    parser.add_argument(
        "--wsl",
        help="Docker host distribution; defaults to Ubuntu if Docker is not installed locally.",
    )
    parser.add_argument("--app-env", type=Path,
                        help="Private JSON file with app model settings, applied at runtime only.")
    args = parser.parse_args()
    saved_app_env = APP / "backend/.env.docker.json"
    if args.action in {"up", "observe"} and args.app_env is None and saved_app_env.is_file():
        args.app_env = saved_app_env
    settings = None
    observability = None
    observability_path = APP / 'backend/.env.observability.json'
    if args.action == 'observe' or (args.action not in {'build', 'test'} and observability_path.is_file()):
        try:
            observability = observability_settings(observability_path, create=args.action == 'observe')
        except (OSError, ValueError):
            parser.error('Cannot load private observability configuration.')
    if args.app_env:
        if args.action in {"build", "test"}:
            parser.error("--app-env is runtime-only; build/test never use live app model credentials.")
        try:
            settings = app_model_settings(args.app_env)
        except (OSError, ValueError):
            parser.error("Cannot read app model configuration. Check its file, keys and value types.")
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
        "observe": ["up", "-d"],
        "test": ["--profile", "test", "run", "--rm", "tests"],
        "ps": ["ps"],
        "logs": ["logs", "--tail", "80"],
        "down": ["down"],
        "config": ["config", "--quiet"],
    }[args.action]
    if settings is not None or observability is not None or command[0] == "wsl.exe":
        if args.action == "test":
            runtime_compose(command, ["up", "-d"], {})
        if observability is None:
            runtime_compose(command, action, settings or {})
        else:
            runtime_compose(command, action, settings or {}, observability)
        return
    environment = {**os.environ, **database_settings()}
    source = (APP / "infra/docker/compose.yaml").read_bytes()
    if args.action == "test":
        # Automated smoke tests must not inherit a live interactive app provider.
        subprocess.run([*compose, "up", "-d"], input=source, check=True, env=environment)
    # down deliberately preserves named volumes; never removes user data by default.
    subprocess.run(
        [*compose, *action],
        input=source,
        env=environment,
        check=True,
    )


if __name__ == "__main__":
    main()
