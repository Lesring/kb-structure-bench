"""One-task and batch runner. Gold files are never copied into the work directory."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from kbbench.arms import open_store
from kbbench.deepseek import DeepSeekError, totals_by_source
from kbbench.prompts import HANDOFF_INSTRUCTIONS, WRITE_INSTRUCTIONS
from kbbench.session import Session, StubModel


def _write_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def run_task(
    *,
    task_id: str,
    arm: str,
    repeat: int,
    source_dir: Path,
    run_root: Path,
    limit: int,
    budget_chars: int | None,
    embedder_name: str | None,
    model_name: str,
    agent=None,
    budget_tokens: int | None = None,
    token_counter=None,
    session_id: str | None = None,
    served_model: str | None = None,
    max_output_tokens: int | None = None,
    write_tool_result_tokens: int | None = None,
    handoff_tool_result_tokens: int | None = None,
    embed_fn=None,
) -> dict:
    """Run write then handoff. ``source_dir`` must already be sanitized."""
    if agent is None:
        if model_name != StubModel.name:
            raise RuntimeError(
                "no live model client was passed; refusing to pretend a model ran. "
                "A DeepSeek run needs DEEPSEEK_API_KEY and an explicit live request."
            )
        agent = StubModel()
    elif getattr(agent, "name", None) != model_name:
        raise RuntimeError(
            f"agent name {getattr(agent, 'name', None)!r} does not match model {model_name!r}"
        )
    if budget_chars is None and budget_tokens is None:
        raise ValueError("set budget_chars or budget_tokens")
    session_id = session_id or uuid.uuid4().hex
    work = run_root / task_id / arm / f"r{repeat}"
    write_dir = work / "write_src"
    handoff_dir = work / "handoff"
    write_dir.mkdir(parents=True, exist_ok=True)
    handoff_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(source_dir.iterdir()):
        if src.is_file():
            (write_dir / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    store = open_store(arm, work / "kb", embedder_name, embed_fn=embed_fn)
    trace = work / "trace.jsonl"
    started = time.perf_counter()
    live = not isinstance(agent, StubModel)
    start_row = {
        "event": "start",
        "task_id": task_id,
        "arm": arm,
        "repeat": repeat,
        "model": model_name,
        "served_model": served_model,
        "session_id": session_id,
        "user_id_write": f"{session_id}-write",
        "user_id_handoff": f"{session_id}-handoff",
        "limit": limit,
        "embedder": embedder_name,
    }
    if live:
        start_row["b_inject_tokens"] = budget_tokens
        start_row["max_output_tokens"] = max_output_tokens
        start_row["decoding"] = {
            "temperature": 0,
            "thinking": {"type": "disabled"},
            "reasoning_effort": "none",
            "stream": False,
            "top_p": "omitted",
            "presence_penalty": "omitted",
            "frequency_penalty": "omitted",
        }
        start_row["token_count_source"] = "per_call"
    else:
        start_row["b_inject_chars"] = budget_chars
        start_row["token_count_source"] = "unset_tokenizer_char_proxy"
    _write_jsonl(trace, start_row)
    write_session = _session(
        store,
        limit=limit,
        budget_chars=budget_chars,
        budget_tokens=budget_tokens,
        token_counter=token_counter,
        source_root=write_dir,
        allow_files=True,
    )
    t0 = time.perf_counter()
    write_error, _write_text = _run_phase(
        agent,
        "write",
        write_session,
        user_id=f"{session_id}-write",
        tool_result_token_cap=write_tool_result_tokens,
        trace=trace,
    )
    _write_jsonl(
        trace,
        {
            "event": "write_session",
            "prompt": WRITE_INSTRUCTIONS,
            "tools": write_session.tool_names(),
            "tool_events": write_session.events,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "failed": bool(write_error or getattr(agent, "failed", False)),
            "error": write_error,
            "failure_reason": write_error or (getattr(agent, "failure_reason", None) if getattr(agent, "failed", False) else None),
            "token_totals_by_source": _phase_totals(agent, "write"),
        },
    )
    handoff_session = _session(
        store,
        limit=limit,
        budget_chars=budget_chars,
        budget_tokens=budget_tokens,
        token_counter=token_counter,
        source_root=None,
        allow_files=False,
    )
    t1 = time.perf_counter()
    if write_error:
        handoff_error = "skipped_after_write_error"
        answer_text = ""
    else:
        handoff_error, answer_text = _run_phase(
            agent,
            "handoff",
            handoff_session,
            user_id=f"{session_id}-handoff",
            tool_result_token_cap=handoff_tool_result_tokens,
            trace=trace,
        )
    try:
        answer = json.loads(answer_text) if answer_text else None
    except json.JSONDecodeError:
        answer = None
    run_failed = bool(write_error or handoff_error or getattr(agent, "failed", False))
    _write_jsonl(
        trace,
        {
            "event": "handoff_session",
            "prompt": HANDOFF_INSTRUCTIONS,
            "tools": handoff_session.tool_names(),
            "tool_events": handoff_session.events,
            "answer": answer,
            "answer_ok": answer is not None and not run_failed,
            "failed": run_failed,
            "failure_reason": write_error or handoff_error or getattr(agent, "failure_reason", None),
            "latency_ms": int((time.perf_counter() - t1) * 1000),
            "token_totals_by_source": _phase_totals(agent, "handoff"),
        },
    )
    (work / "kb_snapshot.json").write_text(
        json.dumps(store.snapshot(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_jsonl(
        trace,
        {
            "event": "end",
            "wall_ms": int((time.perf_counter() - started) * 1000),
            "source_chars": sum(len(p.read_text(encoding="utf-8")) for p in write_dir.iterdir() if p.is_file()),
        },
    )
    return {
        "task_id": task_id,
        "arm": arm,
        "repeat": repeat,
        "answer": answer,
        "trace": str(trace),
        "handoff_tools": handoff_session.tool_names(),
        "write_files": sorted(p.name for p in write_dir.iterdir()),
        "handoff_files": sorted(p.name for p in handoff_dir.iterdir()),
        "session_id": session_id,
        "failed": bool(write_error or handoff_error or getattr(agent, "failed", False)),
    }


def _session(store, *, limit, budget_chars, budget_tokens, token_counter, source_root, allow_files) -> Session:
    if budget_tokens is not None:
        return Session(
            store,
            limit=limit,
            budget_tokens=budget_tokens,
            token_counter=token_counter,
            source_root=source_root,
            allow_files=allow_files,
        )
    return Session(
        store,
        limit=limit,
        budget_chars=budget_chars,
        source_root=source_root,
        allow_files=allow_files,
    )


def _run_phase(agent, phase: str, session: Session, *, user_id: str, tool_result_token_cap, trace: Path):
    before = len(getattr(agent, "calls", []))
    try:
        if phase == "write":
            agent.run_write(session, user_id=user_id, tool_result_token_cap=tool_result_token_cap)
            text = ""
            error = None
        else:
            text = agent.run_handoff(session, user_id=user_id, tool_result_token_cap=tool_result_token_cap) or ""
            error = None
    except DeepSeekError as exc:
        text = ""
        error = str(exc)[:500]
    for row in getattr(agent, "calls", [])[before:]:
        _write_jsonl(trace, row)
    return error, text


def _phase_totals(agent, session_name: str) -> dict:
    rows = [row for row in getattr(agent, "calls", []) if row.get("session") == session_name]
    return totals_by_source(rows)
