"""Start or stop local Langfuse. Keep all generated keys in the private data directory."""

import os
import time
import secrets
import argparse
import subprocess
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
HOST = "http://127.0.0.1:3106"


def initialize(path: Path):
    if path.exists():
        return

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    names = ("POSTGRES_PASSWORD", "REDIS_AUTH", "MINIO_ROOT_PASSWORD", "CLICKHOUSE_PASSWORD", "ENCRYPTION_KEY", "SALT", "NEXTAUTH_SECRET")
    config = {name: secrets.token_hex(32) for name in names}
    config.update(
        LANGFUSE_BASE_URL=HOST,
        LANGFUSE_PUBLIC_KEY="pk-lf-" + secrets.token_hex(16),
        LANGFUSE_SECRET_KEY="sk-lf-" + secrets.token_hex(32),
        LANGFUSE_EMAIL="atlas@example.org",
        LANGFUSE_PASSWORD="Atlas1!" + secrets.token_urlsafe(24),
    )

    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        file.writelines(f"{key}={value}\n" for key, value in config.items())


def ready(config: dict):
    auth = (config["LANGFUSE_PUBLIC_KEY"], config["LANGFUSE_SECRET_KEY"])

    with httpx.Client(base_url=HOST, auth=auth, timeout=3, trust_env=False) as client:
        for _ in range(90):
            try:
                status = client.get("/api/public/projects")

                if status.is_success and any(p["id"] == "research-atlas" for p in status.json()["data"]):
                    print(f"Langfuse is ready at {HOST}/project/research-atlas")
                    return
            except httpx.HTTPError:
                pass

            time.sleep(2)

    raise SystemExit("Langfuse has yet to confirm the project. Check the web and worker logs with Docker Compose.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["up", "down", "status"], default="up", nargs="?")
    args = parser.parse_args()
    path = Path(os.getenv("ATLAS_HOME", ROOT / ".atlas")).expanduser().resolve() / "langfuse.env"

    if args.command == "up":
        initialize(path)
        print(f"Local sign-in details are in {path} (LANGFUSE_EMAIL and LANGFUSE_PASSWORD).", flush=True)

    if not path.is_file():
        parser.error("Run this script with 'up' to create the local project.")

    config = dotenv_values(path, interpolate=False)
    env = {**os.environ, **config}
    compose = ["docker", "compose", "--env-file", str(path)]
    options = {"up": ["up", "-d"], "down": ["down"], "status": ["ps"]}
    subprocess.run([*compose, *options[args.command]], cwd=ROOT, env=env, check=True)

    if args.command == "up":
        ready(config)


if __name__ == "__main__":
    main()
