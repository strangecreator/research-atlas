"""One trace per conversation turn. Save short tool outputs and validated model decisions."""

import time
import asyncio
import logging
from urllib.parse import urlsplit
from contextlib import contextmanager, nullcontext

import httpx
from langfuse import Langfuse, propagate_attributes


logger = logging.getLogger(__name__)


async def available(client: Langfuse | None, host: str) -> bool:
    if client is None:
        return False

    if urlsplit(host).hostname not in {"localhost", "127.0.0.1", "::1"}:
        return True

    # Skip the SDK's background retries if the optional local stack is stopped.
    try:
        async with httpx.AsyncClient(timeout=1, trust_env=False) as http:
            response = await http.get(host + "/api/public/health")
            return response.is_success
    except httpx.HTTPError:
        return False


class TurnTrace:
    def __init__(self, client: Langfuse | None):
        self.client = client
        self.steps = []
        self.usage = {"input": 0, "output": 0}
        self.id = ""

    async def link(self) -> str | None:
        if not self.client or not self.id:
            return None

        # The SDK may need another network call to resolve the project ID.
        try:
            async with asyncio.timeout(2):
                return await asyncio.to_thread(self.client.get_trace_url, trace_id=self.id)
        except Exception as error:
            logger.warning("Langfuse trace link unavailable (%s)", type(error).__name__)
            return None

    @contextmanager
    def run(self, session: str, message: str):
        if not self.client:
            yield {}
            return

        with self.client.start_as_current_observation(name="research-atlas", as_type="agent", input=message) as root:
            with propagate_attributes(session_id=session, trace_name="research-atlas", tags=["research-atlas"]):
                self.id = self.client.get_current_trace_id()
                output = {}
                yield output
                root.update(output=output)

    @contextmanager
    def step(self, name: str, inputs: dict, model: str = ""):
        kind = "generation" if model else "tool"
        step = {"name": name, "kind": kind}
        self.steps.append(step)
        start = time.monotonic()
        client = self.client
        observation = client.start_as_current_observation if client else None

        with observation(name=name, as_type=kind, input=inputs, model=model or None) if observation else nullcontext() as span:
            summary = {}

            try:
                yield summary
            finally:
                step["ms"] = round((time.monotonic() - start) * 1000)
                tokens = summary.pop("usage", {})

                for key in self.usage:
                    self.usage[key] += tokens.get(key, 0)

                if span:
                    span.update(output=summary, **({"usage_details": tokens} if model else {}))
