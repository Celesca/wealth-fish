"""Multi-model LLM gateway: one OpenAI-compatible client, a model per role.

Every call returns parsed JSON or raises LLMError. Callers fall back to the
deterministic mock when a call fails, and the failure is counted, so a run
never silently mixes modes without the report saying so.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field

import httpx

from . import config

REFUSAL_PATTERNS = re.compile(
    r"(I can(?:'|’)t help|I cannot help|I can(?:'|’)t assist|as an AI|I'm sorry, but|"
    r"ไม่สามารถช่วย|ในฐานะ AI|ฉันเป็น AI)",
    re.IGNORECASE,
)


class LLMError(RuntimeError):
    pass


class RefusalError(LLMError):
    pass


@dataclass
class CallStats:
    calls: int = 0
    failures: int = 0
    refusals: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    by_role: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "calls": self.calls, "failures": self.failures, "refusals": self.refusals,
            "prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
            "by_role": self.by_role,
        }


class Gateway:
    def __init__(self) -> None:
        cfg = config.models_config()
        self.roles: dict = cfg.get("roles", {})
        self.disable_reasoning = cfg.get("disable_reasoning", True)
        self.timeout = cfg.get("timeout_seconds", 60)
        self.sem = asyncio.Semaphore(cfg.get("max_concurrency", 12))
        self.stats = CallStats()
        self._client: httpx.AsyncClient | None = None

    def model_for(self, role: str) -> str:
        return self.roles.get(role, {}).get("model", "")

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def chat_json(self, role: str, system: str, user: str, retries: int = 2) -> dict:
        role_cfg = self.roles.get(role, {})
        body = {
            "model": role_cfg.get("model"),
            "temperature": role_cfg.get("temperature", 0.7),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        url = config.base_url()
        if self.disable_reasoning and "openrouter" in url:
            body["reasoning"] = {"enabled": False}
        headers = {"Authorization": f"Bearer {config.api_key()}"}
        headers["X-Title"] = "WealthFish"

        rs = self.stats.by_role.setdefault(role, {"calls": 0, "failures": 0, "refusals": 0, "latency_s": 0.0})
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            async with self.sem:
                t0 = time.monotonic()
                try:
                    client = await self._http()
                    resp = await client.post(f"{url}/chat/completions", headers=headers, json=body)
                    self.stats.calls += 1
                    rs["calls"] += 1
                    rs["latency_s"] += time.monotonic() - t0
                    if resp.status_code >= 400:
                        raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                    data = resp.json()
                    usage = data.get("usage") or {}
                    self.stats.prompt_tokens += usage.get("prompt_tokens", 0)
                    self.stats.completion_tokens += usage.get("completion_tokens", 0)
                    content = data["choices"][0]["message"].get("content") or ""
                    if REFUSAL_PATTERNS.search(content):
                        self.stats.refusals += 1
                        rs["refusals"] += 1
                        raise RefusalError(content[:200])
                    return parse_json(content)
                except RefusalError:
                    raise
                except Exception as e:  # network, parse, HTTP
                    last_err = e
            await asyncio.sleep(0.6 * (attempt + 1))
        self.stats.failures += 1
        rs["failures"] += 1
        raise LLMError(str(last_err))


def parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise LLMError(f"not JSON: {text[:120]}")
