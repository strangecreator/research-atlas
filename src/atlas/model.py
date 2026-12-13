"""JSON decisions from DeepSeek or an OpenRouter model. Only validated fields reach the tools."""

import re
import json
import asyncio
from dataclasses import dataclass

import httpx

from .settings import Settings


class ModelError(RuntimeError):
    pass


@dataclass(frozen=True)
class Completion:
    data: dict
    usage: dict[str, int]


class Model:
    def __init__(self, config: Settings, transport=None):
        self.name = config.model
        self.key = config.api_key
        self.transport = transport

    async def complete(self, instruction: str, payload: dict) -> Completion:
        router = "/" in self.name

        if not self.key:
            name = "OPENROUTER_API_KEY" if router else "DEEPSEEK_API_KEY"
            raise ModelError(f"Set {name} in your environment or .env, then restart Atlas. The paper reader works without a key.")

        base = "https://openrouter.ai/api/v1" if router else "https://api.deepseek.com"
        messages = [{"role": "system", "content": instruction}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        request = {"model": self.name, "messages": messages, "max_tokens": 8192 if router else 1600}

        if router:
            request["reasoning"] = {"effort": "medium"}
        else:
            request.update(thinking={"type": "disabled"}, response_format={"type": "json_object"}, temperature=0)

        counts = {"input": 0, "output": 0}
        headers = {"Authorization": "Bearer " + self.key}

        async with httpx.AsyncClient(base_url=base, headers=headers, transport=self.transport, timeout=150 if router else 60) as client:
            for attempt in range(2):
                try:
                    response = await client.post("/chat/completions", json=request)
                except httpx.HTTPError as error:
                    raise ModelError("The model provider could not be reached. Retry the request.") from error

                if response.status_code in {429, 502, 503, 504} and not attempt:
                    await asyncio.sleep(1)
                    continue

                if not response.is_success:
                    raise ModelError(
                        f"The model provider returned HTTP {response.status_code}. Check the model, key and available balance."
                    )

                try:
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    text = re.sub(r"^```(?:json)?\s*|```$", "", content.strip(), flags=re.I)
                    usage = data.get("usage", {})
                    counts["input"] += int(usage.get("prompt_tokens", 0))
                    counts["output"] += int(usage.get("completion_tokens", 0))
                    body = json.loads(text)

                    if isinstance(body, dict):
                        return Completion(body, counts)
                except (KeyError, AttributeError, IndexError, ValueError, TypeError):
                    pass

                messages.append({"role": "user", "content": "Return one complete JSON object, without a code block or commentary."})

        raise ModelError("The model returned an incomplete decision. Try a shorter question with one claim.")
