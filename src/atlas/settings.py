"""Read local configuration without exporting provider credentials to subprocesses."""

import os
from pathlib import Path
from dataclasses import dataclass, field

from langfuse import Langfuse
from dotenv import dotenv_values


@dataclass(frozen=True)
class Settings:
    home: Path
    model: str = "deepseek-v4-pro"
    api_key: str = field(default="", repr=False)
    trace_host: str = "http://127.0.0.1:3106"
    public_key: str = field(default="", repr=False)
    secret_key: str = field(default="", repr=False)

    @classmethod
    def load(cls):
        config = {**dotenv_values(".env", interpolate=False), **os.environ}
        home = Path(config.get("ATLAS_HOME") or ".atlas").expanduser()
        model = config.get("ATLAS_MODEL") or "deepseek-v4-pro"
        external = config.get("ATLAS_ENV_FILE")
        provider = dotenv_values(Path(external).expanduser(), interpolate=False) if external else {}
        name = "OPENROUTER_API_KEY" if "/" in model else "DEEPSEEK_API_KEY"

        traces = {**dotenv_values(home / "langfuse.env", interpolate=False), **config}
        enabled = (config.get("ATLAS_TRACING") or "auto").lower() not in ("0", "false", "off")

        return cls(
            home=home,
            model=model,
            api_key=config.get(name) or provider.get(name) or "",
            trace_host=(traces.get("LANGFUSE_BASE_URL") or "http://127.0.0.1:3106").rstrip("/"),
            public_key=(traces.get("LANGFUSE_PUBLIC_KEY") or "") if enabled else "",
            secret_key=(traces.get("LANGFUSE_SECRET_KEY") or "") if enabled else "",
        )

    def tracing(self) -> Langfuse | None:
        if self.public_key and self.secret_key:
            return Langfuse(public_key=self.public_key, secret_key=self.secret_key, base_url=self.trace_host, flush_interval=1, timeout=4)
