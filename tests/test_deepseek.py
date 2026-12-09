"""Mocked DeepSeek client tests. These tests must not open a socket."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from kbbench.cli import main
from kbbench.deepseek import (
    MODEL_ID,
    DeepSeekAgent,
    DeepSeekClient,
    DeepSeekHTTPError,
    MissingAPIKey,
    refuse_retired_model,
    totals_by_source,
    usage_record,
)
from kbbench.arms import NotesStore
from kbbench.session import Session


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "v0.1.json"


class FakeTokenizer:
    def count(self, text: str) -> int:
        return len(text.split()) if text else 0

    def truncate(self, text: str, max_tokens: int) -> str:
        return " ".join(text.split()[:max_tokens])


def _session(store, *, files: bool) -> Session:
    return Session(
        store,
        limit=3,
        budget_tokens=64,
        token_counter=FakeTokenizer(),
        source_root=None,
        allow_files=files,
    )


def _tool_response():
    return {
        "id": "resp-1",
        "model": MODEL_ID,
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "kb_list", "arguments": "{}"},
                        }
                    ],
                },
            }
        ],
        "usage": {
            "prompt_tokens": 11,
            "completion_tokens": 4,
            "total_tokens": 15,
            "prompt_cache_hit_tokens": 0,
            "prompt_cache_miss_tokens": 11,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
    }


def _final_response(*, usage=True):
    body = {
        "id": "resp-2",
        "model": MODEL_ID,
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "vulnerable": "unknown",
                            "category": "unknown",
                            "location": "unknown",
                            "evidence_ids": [],
                            "notes": "mock",
                        },
                        ensure_ascii=False,
                    ),
                },
            }
        ],
    }
    if usage:
        body["usage"] = {
            "prompt_tokens": 20,
            "completion_tokens": 18,
            "total_tokens": 38,
            "prompt_cache_hit_tokens": 3,
            "prompt_cache_miss_tokens": 17,
        }
    return body


class ClientTest(unittest.TestCase):
    def test_missing_key_does_not_call_transport(self):
        def transport(_request):
            raise AssertionError("transport was called")

        with self.assertRaises(MissingAPIKey):
            DeepSeekClient("", transport=transport)

    def test_non_thinking_body_and_tool_round_trip(self):
        seen = []

        def transport(request):
            self.assertTrue(request.get_header("Authorization").startswith("Bearer "))
            self.assertNotIn("top_p", request.data.decode())
            body = json.loads(request.data.decode())
            seen.append(body)
            payload = _tool_response() if len(seen) == 1 else _final_response()
            raw = b"\n\n" + json.dumps(payload, ensure_ascii=False).encode()
            return 200, raw

        client = DeepSeekClient("test-key", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            agent = DeepSeekAgent(
                client,
                n_steps=4,
                max_output_tokens=512,
                tokenizer=FakeTokenizer(),
                max_tool_calls=4,
            )
            text = agent.run_handoff(
                _session(NotesStore(Path(tmp)), files=False),
                user_id="abc123-handoff",
                tool_result_token_cap=192,
            )
        self.assertEqual(len(seen), 2)
        body = seen[0]
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(body["reasoning_effort"], "none")
        self.assertEqual(body["temperature"], 0)
        self.assertEqual(body["max_tokens"], 512)
        self.assertIs(body["stream"], False)
        self.assertNotIn("top_p", body)
        self.assertNotIn("presence_penalty", body)
        self.assertNotIn("frequency_penalty", body)
        self.assertEqual(body["user_id"], "abc123-handoff")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        posted = json.dumps(body, ensure_ascii=False)
        self.assertIn("知识库", posted)
        self.assertNotIn("\\u77e5", posted)
        self.assertEqual(agent.calls[0]["token_count_source"], "api_usage")
        self.assertEqual(agent.calls[1]["token_count_source"], "api_usage")
        parsed = json.loads(text)
        self.assertEqual(parsed["vulnerable"], "unknown")
        self.assertFalse(agent.failed)

    def test_missing_usage_is_marked_official_tokenizer_and_not_averaged(self):
        seen = []

        def transport(request):
            seen.append(1)
            if len(seen) == 1:
                return 200, json.dumps(_tool_response()).encode()
            return 200, json.dumps(_final_response(usage=False)).encode()

        client = DeepSeekClient("test-key", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            agent = DeepSeekAgent(
                client, n_steps=4, max_output_tokens=512, tokenizer=FakeTokenizer(), max_tool_calls=4
            )
            agent.run_handoff(
                _session(NotesStore(Path(tmp)), files=False),
                user_id="abc-handoff",
                tool_result_token_cap=192,
            )
        totals = totals_by_source(agent.calls)
        self.assertIn("api_usage", totals)
        self.assertIn("official_tokenizer", totals)
        self.assertNotIn("mean_prompt_tokens", totals)
        self.assertEqual(totals["api_usage"]["calls"], 1)
        self.assertEqual(totals["official_tokenizer"]["calls"], 1)

    def test_step_cap_stops_without_another_request(self):
        calls = []

        def transport(request):
            calls.append(request)
            return 200, json.dumps(_tool_response()).encode()

        client = DeepSeekClient("test-key", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            agent = DeepSeekAgent(
                client, n_steps=1, max_output_tokens=32, tokenizer=FakeTokenizer(), max_tool_calls=4
            )
            agent.run_write(
                _session(NotesStore(Path(tmp)), files=True),
                user_id="abc-write",
                tool_result_token_cap=1428,
            )
        self.assertEqual(len(calls), 1)
        self.assertTrue(agent.failed)
        self.assertEqual(agent.failure_reason, "n_steps")

    def test_http_error_is_not_retried(self):
        calls = []

        def transport(request):
            calls.append(request)
            return 400, b"bad request"

        client = DeepSeekClient("test-key", transport=transport)
        with self.assertRaises(DeepSeekHTTPError):
            client.chat(messages=[{"role": "user", "content": "hi"}], tools=[], max_tokens=8, user_id="u1")
        self.assertEqual(len(calls), 1)

    def test_retired_ids_are_refused(self):
        for model_id in ("deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash"):
            with self.assertRaises(Exception) as ctx:
                refuse_retired_model(model_id)
            self.assertIn("deepseek-flash", str(ctx.exception))

    def test_usage_record_does_not_fill_tokenizer_when_usage_exists(self):
        record = usage_record(
            _final_response(),
            tokenizer=FakeTokenizer(),
            messages=[{"role": "user", "content": "hello world"}],
            tools=[],
        )
        self.assertEqual(record["token_count_source"], "api_usage")
        self.assertEqual(record["prompt_tokens"], 20)


class CliGuardTest(unittest.TestCase):
    def test_setting_deepseek_flash_without_a_key_refuses(self):
        env = {"KBBENCH_MODEL": "deepseek-flash", "PATH": os.environ.get("PATH", "")}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(SystemExit) as ctx:
                main(
                    [
                        "run",
                        "--task-id",
                        "t190",
                        "--arm",
                        "graph",
                        "--source-dir",
                        "does-not-need-to-exist",
                        "--config",
                        str(CONFIG),
                    ]
                )
        self.assertIn("DEEPSEEK_API_KEY", str(ctx.exception.code))
        self.assertIn("No request was sent", str(ctx.exception.code))

    def test_stub_model_env_is_not_a_hard_fail(self):
        raw = (ROOT / "tests" / "fixtures" / "leak_pattern.c").read_text(encoding="utf-8")
        from kbbench.sanitize import sanitize_source, write_agent_bundle

        result = sanitize_source(raw, source_name="leak_pattern.c")
        self.assertTrue(result.agent_ready)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_agent_bundle(result, root / "src" / "file_1.c")
            env = {"KBBENCH_MODEL": "stub-model", "PATH": os.environ.get("PATH", "")}
            with mock.patch.dict(os.environ, env, clear=True):
                with redirect_stdout(io.StringIO()):
                    code = main(
                        [
                            "run",
                            "--task-id",
                            "synthetic",
                            "--arm",
                            "notes",
                            "--source-dir",
                            str(root / "src"),
                            "--config",
                            str(CONFIG),
                            "--out",
                            str(root / "runs"),
                        ]
                    )
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
