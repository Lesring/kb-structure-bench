"""DeepSeek chat-completions client for the frozen non-thinking pre-experiment.

No function in this module sends a request unless ``DeepSeekClient.chat`` is
called, and that constructor refuses a missing API key before any HTTP.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from kbbench.prompts import (
    HANDOFF_INSTRUCTIONS,
    USER_HANDOFF,
    USER_WRITE,
    WRITE_INSTRUCTIONS,
    openai_tools,
)
from kbbench.session import ToolError

MODEL_ID = "deepseek-flash"
SERVED_MODEL = "DeepSeek-V4.1-Flash-1017"
BASE_URL = "https://api.deepseek.com"
API_KEY_ENV = "DEEPSEEK_API_KEY"
API_MAX_OUTPUT_TOKENS = 393216
CONTEXT_WINDOW_TOKENS = 1048576
RETIRED_MODEL_IDS = (
    "deepseek-chat",
    "deepseek-reasoner",
    "deepseek-v4-flash",
    "deepseek-v4-flash-vision-exp",
)

# Fields sent on every pre-experiment completion. top_p, presence_penalty,
# and frequency_penalty are omitted on purpose: see docs/status.md.
FROZEN_DECODING = {
    "model": MODEL_ID,
    "thinking": {"type": "disabled"},
    "reasoning_effort": "none",
    "temperature": 0,
    "stream": False,
}


class DeepSeekError(Exception):
    pass


class MissingAPIKey(DeepSeekError):
    pass


class DeepSeekHTTPError(DeepSeekError):
    def __init__(self, status: int, body_preview: str):
        super().__init__(f"DeepSeek HTTP {status}: {body_preview}")
        self.status = status


def refuse_retired_model(model_id: str) -> None:
    if model_id in RETIRED_MODEL_IDS:
        raise DeepSeekError(
            f"{model_id} is retired. The pre-experiment model id is {MODEL_ID} "
            f"({SERVED_MODEL}). No request was sent."
        )


class DeepSeekClient:
    """POST ``/chat/completions``. ``transport`` replaces urllib in tests."""

    def __init__(self, api_key: str | None, *, base_url: str = BASE_URL, transport=None, timeout: float = 120):
        if not api_key:
            raise MissingAPIKey(
                f"{API_KEY_ENV} is not set. Refusing to call the DeepSeek API. No request was sent."
            )
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.transport = transport or self._urllib_transport
        self.timeout = timeout

    def _urllib_transport(self, request: urllib.request.Request):
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def chat(
        self,
        *,
        messages: list[dict],
        tools: list[dict],
        max_tokens: int,
        user_id: str,
        response_format: dict | None = None,
    ) -> dict:
        if not (1 <= max_tokens <= API_MAX_OUTPUT_TOKENS):
            raise DeepSeekError(
                f"max_tokens {max_tokens} is outside 1..{API_MAX_OUTPUT_TOKENS}. No request was sent."
            )
        encoded_user = user_id.encode("utf-8")
        if not encoded_user or len(encoded_user) > 512:
            raise DeepSeekError("user_id must be 1..512 bytes. No request was sent.")
        if any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for ch in user_id):
            raise DeepSeekError("user_id has characters the DeepSeek docs do not recommend. No request was sent.")
        body = dict(FROZEN_DECODING)
        body["messages"] = messages
        body["tools"] = tools
        body["max_tokens"] = max_tokens
        body["user_id"] = user_id
        if response_format is not None:
            body["response_format"] = response_format
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        status, raw = self.transport(request)
        text = raw.decode("utf-8", errors="replace").lstrip("\r\n")
        if status != 200:
            raise DeepSeekHTTPError(status, text[:500])
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise DeepSeekHTTPError(status, text[:500]) from exc


def _message_text(message: dict) -> str:
    parts = [str(message.get("content") or "")]
    reasoning = message.get("reasoning_content")
    if reasoning:
        parts.append(str(reasoning))
    if message.get("tool_calls"):
        parts.append(json.dumps(message["tool_calls"], ensure_ascii=False, separators=(",", ":")))
    return "\n".join(parts)


def local_prompt_tokens(tokenizer, messages: list[dict], tools: list[dict]) -> int:
    chunks = [_message_text(message) for message in messages]
    chunks.append(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))
    return tokenizer.count("\n".join(chunks))


def usage_record(response: dict, *, tokenizer, messages: list[dict], tools: list[dict]) -> dict:
    """One call, one source. Never blends API usage with the local tokenizer."""
    usage = response.get("usage") if isinstance(response, dict) else None
    if isinstance(usage, dict) and "prompt_tokens" in usage and "completion_tokens" in usage:
        details = usage.get("completion_tokens_details") or {}
        return {
            "token_count_source": "api_usage",
            "prompt_tokens": int(usage["prompt_tokens"]),
            "completion_tokens": int(usage["completion_tokens"]),
            "total_tokens": usage.get("total_tokens"),
            "prompt_cache_hit_tokens": usage.get("prompt_cache_hit_tokens"),
            "prompt_cache_miss_tokens": usage.get("prompt_cache_miss_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens"),
        }
    prompt_tokens = local_prompt_tokens(tokenizer, messages, tools)
    message = {}
    choices = response.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
    parts = [str(message.get("content") or "")]
    if message.get("reasoning_content"):
        parts.append(str(message["reasoning_content"]))
    if message.get("tool_calls"):
        parts.append(json.dumps(message["tool_calls"], ensure_ascii=False, separators=(",", ":")))
    completion_tokens = tokenizer.count("\n".join(parts))
    return {
        "token_count_source": "official_tokenizer",
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": None,
        "prompt_cache_hit_tokens": None,
        "prompt_cache_miss_tokens": None,
        "reasoning_tokens": None,
    }


def totals_by_source(calls: list[dict]) -> dict:
    """Sums inside one source. No cross-source mean."""
    buckets: dict[str, dict] = {}
    for row in calls:
        if row.get("event") != "model_call":
            continue
        source = row["token_count_source"]
        bucket = buckets.setdefault(
            source, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
        )
        bucket["calls"] += 1
        bucket["prompt_tokens"] += int(row["prompt_tokens"])
        bucket["completion_tokens"] += int(row["completion_tokens"])
    return buckets


def prompt_base_tokens(tokenizer, *, allow_files: bool, user_text: str, system_text: str) -> int:
    tools = openai_tools(allow_files)
    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]
    return local_prompt_tokens(tokenizer, messages, tools)


class DeepSeekAgent:
    """Tool loop. ``name`` is the API model id, not a paper system."""

    name = MODEL_ID

    def __init__(self, client: DeepSeekClient, *, n_steps: int, max_output_tokens: int, tokenizer, max_tool_calls: int):
        if n_steps < 1:
            raise ValueError("n_steps must be >= 1")
        self.client = client
        self.n_steps = n_steps
        self.max_output_tokens = max_output_tokens
        self.tokenizer = tokenizer
        self.max_tool_calls = max_tool_calls
        self.calls: list[dict] = []
        self.failed = False
        self.failure_reason: str | None = None

    def run_write(self, session, *, user_id: str, tool_result_token_cap: int) -> None:
        self._loop(
            session,
            system_text=WRITE_INSTRUCTIONS,
            user_text=USER_WRITE,
            user_id=user_id,
            tool_result_token_cap=tool_result_token_cap,
            response_format=None,
            session_name="write",
        )

    def run_handoff(self, session, *, user_id: str, tool_result_token_cap: int) -> str:
        return self._loop(
            session,
            system_text=HANDOFF_INSTRUCTIONS,
            user_text=USER_HANDOFF,
            user_id=user_id,
            tool_result_token_cap=tool_result_token_cap,
            response_format={"type": "json_object"},
            session_name="handoff",
        )

    def _loop(
        self,
        session,
        *,
        system_text: str,
        user_text: str,
        user_id: str,
        tool_result_token_cap: int,
        response_format: dict | None,
        session_name: str,
    ) -> str:
        if tool_result_token_cap is None or tool_result_token_cap < 1:
            raise DeepSeekError("tool_result_token_cap is required. No request was sent.")
        tools = openai_tools(session.allow_files)
        messages: list[dict] = [
            {"role": "system", "content": system_text},
            {"role": "user", "content": user_text},
        ]
        final = ""
        for step in range(1, self.n_steps + 1):
            response = self.client.chat(
                messages=messages,
                tools=tools,
                max_tokens=self.max_output_tokens,
                user_id=user_id,
                response_format=response_format,
            )
            record = usage_record(response, tokenizer=self.tokenizer, messages=messages, tools=tools)
            choice = (response.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            tool_calls = message.get("tool_calls") or []
            finish = choice.get("finish_reason")
            self.calls.append(
                {
                    "event": "model_call",
                    "session": session_name,
                    "step": step,
                    "user_id": user_id,
                    "finish_reason": finish,
                    "response_model": response.get("model"),
                    "tool_calls": len(tool_calls),
                    **record,
                }
            )
            assistant: dict = {"role": "assistant", "content": message.get("content")}
            if message.get("reasoning_content"):
                assistant["reasoning_content"] = message["reasoning_content"]
            if tool_calls:
                assistant["tool_calls"] = tool_calls
            messages.append(assistant)
            final = str(message.get("content") or "")
            if not tool_calls:
                return final
            if step == self.n_steps:
                self.failed = True
                self.failure_reason = "n_steps"
                self.calls.append(
                    {
                        "event": "n_steps",
                        "session": session_name,
                        "step": step,
                        "executed_tool_calls": 0,
                    }
                )
                return final
            self._execute_tools(
                session,
                tool_calls,
                messages,
                tool_result_token_cap=tool_result_token_cap,
                session_name=session_name,
                step=step,
            )
        self.failed = True
        self.failure_reason = "n_steps"
        return final

    def _execute_tools(self, session, tool_calls, messages, *, tool_result_token_cap, session_name, step) -> None:
        for index, call in enumerate(tool_calls):
            call_id = call.get("id") or f"missing-id-{step}-{index}"
            if index >= self.max_tool_calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": "error: this pre-experiment executes at most "
                        f"{self.max_tool_calls} tool calls per model step",
                    }
                )
                continue
            function = call.get("function") or {}
            name = function.get("name") or ""
            raw_args = function.get("arguments") or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = None
            if not isinstance(args, dict):
                result = "error: tool arguments must be a JSON object"
            else:
                try:
                    result = session.call(name, args)
                except ToolError as exc:
                    result = f"error: {exc}"
            truncated, removed = _truncate_result(self.tokenizer, result, tool_result_token_cap)
            if removed:
                self.calls.append(
                    {
                        "event": "tool_result_truncated",
                        "session": session_name,
                        "step": step,
                        "tool": name,
                        "token_count_source": "official_tokenizer",
                        "truncated_tokens": removed,
                    }
                )
            messages.append({"role": "tool", "tool_call_id": call_id, "content": truncated})


def _truncate_result(tokenizer, text: str, cap: int) -> tuple[str, int]:
    before = tokenizer.count(text)
    if before <= cap:
        return text, 0
    truncated = tokenizer.truncate(text, cap)
    return truncated, before - tokenizer.count(truncated)

