"""Launch DeepSeek Harness with Atlas as the default model in an isolated profile."""

import os
import json
import shutil
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path("/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-open", action="store_true", help="Print the private sign-in link without launching a browser")
    args = parser.parse_args()
    command = os.getenv("DSH_BIN") or shutil.which("dsh") or str(BUNDLE)

    if not os.access(command, os.X_OK):
        parser.error("Install DeepSeek Harness or set DSH_BIN to the dsh executable.")

    home = Path(os.getenv("ATLAS_HOME", ROOT / ".atlas")).expanduser().resolve() / "harness"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    plugin = ROOT / "harness" / "index.js"
    patch = home / "atlas.patch.yml"
    patch.write_text(f"""- id: agent-default-model
  config:
    provider: research-atlas
    model: atlas
- id: session-title-llm
  disabled: true
- insert:
    - id: research-atlas
      name: {json.dumps(str(plugin), ensure_ascii=False)}
""")

    args = [command, "web", "--patch", str(patch), "--port", "3086"] + (["--no-open"] if args.no_open else [])
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_SECRET_KEY", "_TOKEN", "_PASSWORD"))}
    os.chdir(home)
    os.execve(command, args, {**env, "DSH_HOME": str(home)})


if __name__ == "__main__":
    main()
