"""One trace per conversation turn. Save short tool outputs and validated model decisions."""

import time
from contextlib import contextmanager, nullcontext

from langfuse import Langfuse, propagate_attributes


class TurnTrace:
    def __init__(self, client: Langfuse | None):
        self.client = client
        self.steps = []
        self.usage = {"input": 0, "output": 0}
        self.id = ""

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
