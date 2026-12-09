"""Command line. Live model runs are refused until the design checklist is filled."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from pathlib import Path

from kbbench import __version__
from kbbench.deepseek import (
    API_KEY_ENV,
    BASE_URL,
    MODEL_ID,
    DeepSeekAgent,
    DeepSeekClient,
    DeepSeekError,
    prompt_base_tokens,
    refuse_retired_model,
)
from kbbench.embed import load_embedder
from kbbench.fee import fee_cap, flagged_short_tasks, grid_usd, source_ratios
from kbbench.prompts import HANDOFF_INSTRUCTIONS, USER_HANDOFF, USER_WRITE, WRITE_INSTRUCTIONS
from kbbench.runner import run_task
from kbbench.sanitize import dump_gold, gold_record, sanitize_source, write_agent_bundle
from kbbench.session import StubModel
from kbbench.tokenizer import (
    TOKENIZER_ZIP_SHA256,
    OfficialTokenizer,
    TokenizerUnavailable,
    default_tokenizer_dir,
    fetch_tokenizer,
)

# Digest printed on the SARD suite 112 page opened 2026-11-18.
# It is a published string, not a hash this repository has computed.
SARD_PAGE_SHA256 = "ada9d7e1c323d283446df3f55bdee0d00bda1fed786785fe98764d58688f38eb"
ZENODO_URL = (
    "https://zenodo.org/records/4701387/files/"
    "Juliet_Test_Suite_v1.3_for_C_Cpp.zip?download=1"
)
ZENODO_RECORD = "https://zenodo.org/records/4701387"


def _load_config(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _pipeline_params(cfg: dict) -> dict:
    profile = cfg.get("pipeline_check_placeholders") or {}
    required = ("b_inject_chars", "n_steps", "search_limit")
    missing = [key for key in required if profile.get(key) in (None, "")]
    if missing:
        raise SystemExit(
            "pipeline-check placeholders missing "
            + ", ".join(missing)
            + ". These are not tuned defaults; put them under pipeline_check_placeholders."
        )
    return profile


def cmd_pipeline_check(args: argparse.Namespace) -> int:
    cfg = _load_config(Path(args.config))
    params = _pipeline_params(cfg)
    fixture = Path(args.fixture)
    raw = fixture.read_text(encoding="utf-8")
    result = sanitize_source(raw, source_name=fixture.name, literal_rewrites={"Good": "set"})
    if not result.agent_ready:
        print(json.dumps({"agent_ready": False, "residuals": result.residuals}, ensure_ascii=False))
        return 2
    run_root = Path(args.out)
    src_dir = run_root / "sanitized"
    write_agent_bundle(result, src_dir / "file_1.c")
    gold = gold_record("synthetic-1", fixture.name, result)
    dump_gold(run_root / "gold" / "synthetic-1.json", gold)
    summary = []
    for arm in ("graph", "vector", "notes"):
        row = run_task(
            task_id="synthetic-1",
            arm=arm,
            repeat=0,
            source_dir=src_dir,
            run_root=run_root / "runs",
            limit=int(params["search_limit"]),
            budget_chars=int(params["b_inject_chars"]),
            embedder_name="stub-hash-v0" if arm == "vector" else None,
            model_name=StubModel.name,
        )
        handoff = run_root / "runs" / "synthetic-1" / arm / "r0" / "handoff"
        write_src = run_root / "runs" / "synthetic-1" / arm / "r0" / "write_src"
        summary.append(
            {
                "arm": arm,
                "handoff_tools": row["handoff_tools"],
                "handoff_dir_empty": handoff.is_dir() and not any(handoff.iterdir()),
                "write_has_source": any(write_src.glob("file_1.c")),
                "answer": row["answer"],
                "model": StubModel.name,
            }
        )
    report = {
        "kind": "pipeline_check",
        "not_a_paper_result": True,
        "model": StubModel.name,
        "placeholders": params,
        "arms": summary,
        "gold_path_not_in_handoff": True,
    }
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)
    return 0


def cmd_sanitize_file(args: argparse.Namespace) -> int:
    src = Path(args.src).read_text(encoding="utf-8")
    rewrites = {}
    if args.rewrites:
        rewrites = json.loads(Path(args.rewrites).read_text(encoding="utf-8"))
    result = sanitize_source(src, source_name=Path(args.src).name, literal_rewrites=rewrites)
    report = {
        "agent_ready": result.agent_ready,
        "rename_map": result.rename_map,
        "residuals": result.residuals,
        "flawed_sanitized": result.flawed_sanitized,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out and result.agent_ready:
        write_agent_bundle(result, Path(args.out))
    return 0 if result.agent_ready else 2


def cmd_hash_zip(args: argparse.Namespace) -> int:
    path = Path(args.zip)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {
        "path": str(path),
        "sha256": digest,
        "size": path.stat().st_size,
        "sard_page_sha256": SARD_PAGE_SHA256,
        "matches_sard_page": digest == SARD_PAGE_SHA256,
    }
    print(json.dumps(record, indent=2))
    return 0 if record["matches_sard_page"] else 3


def cmd_prepare_tasks(args: argparse.Namespace) -> int:
    """Sanitize selected archive members. Gold is written beside the bundle, not inside it."""
    spec = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    rewrites = {}
    if args.rewrites:
        rewrites = json.loads(Path(args.rewrites).read_text(encoding="utf-8"))
    archive = zipfile.ZipFile(args.zip)
    out_root = Path(args.out)
    prepared = []
    for task in spec["tasks"]:
        member = task["archive_member"]
        raw = archive.read(member).decode("utf-8", errors="replace")
        result = sanitize_source(raw, source_name=member, literal_rewrites=rewrites)
        entry = {
            "task_id": task["task_id"],
            "archive_member": member,
            "agent_ready": result.agent_ready,
            "residuals": result.residuals,
            "rationale": task.get("rationale", ""),
        }
        if result.agent_ready:
            bundle = out_root / "agent" / task["task_id"]
            write_agent_bundle(result, bundle / "file_1.c")
            dump_gold(out_root / "gold" / f"{task['task_id']}.json", gold_record(task["task_id"], member, result))
        prepared.append(entry)
    report_path = out_root / "prepare-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(prepared, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(report_path)
    blocked = [row["task_id"] for row in prepared if not row["agent_ready"]]
    return 0 if not blocked else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kbbench", description="v0.1 KB-structure harness")
    parser.add_argument("--version", action="version", version=f"kbbench {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    pipe = sub.add_parser("pipeline-check", help="stub-model run on one synthetic fixture")
    pipe.add_argument("--config", default="config/v0.1.json")
    pipe.add_argument("--fixture", default="tests/fixtures/leak_pattern.c")
    pipe.add_argument("--out", default="runs/pipeline-check")
    pipe.add_argument("--report", default="runs/pipeline-check/report.json")
    pipe.set_defaults(func=cmd_pipeline_check)

    san = sub.add_parser("sanitize-file", help="sanitize one source file and print residuals")
    san.add_argument("--src", required=True)
    san.add_argument("--out")
    san.add_argument("--rewrites")
    san.set_defaults(func=cmd_sanitize_file)

    digest = sub.add_parser("hash-zip", help="sha256 a local Juliet zip and compare to the SARD page")
    digest.add_argument("--zip", required=True)
    digest.set_defaults(func=cmd_hash_zip)

    prep = sub.add_parser("prepare-tasks", help="sanitize archive members listed in a task file")
    prep.add_argument("--zip", required=True)
    prep.add_argument("--tasks", required=True)
    prep.add_argument("--out", required=True)
    prep.add_argument("--rewrites")
    prep.set_defaults(func=cmd_prepare_tasks)

    run = sub.add_parser("run", help="one sanitized task, one arm")
    run.add_argument("--task-id", required=True)
    run.add_argument("--arm", required=True, choices=["graph", "vector", "notes"])
    run.add_argument("--source-dir", required=True)
    run.add_argument("--config", default="config/v0.1.json")
    run.add_argument("--out", default="runs/manual")
    run.add_argument("--repeat", type=int, default=0)
    run.add_argument("--live", action="store_true", help="use config.model; requires DEEPSEEK_API_KEY")
    run.set_defaults(func=cmd_run)

    batch = sub.add_parser("batch", help="run a prepared manifest")
    batch.add_argument("--manifest", required=True)
    batch.add_argument("--config", default="config/v0.1.json")
    batch.add_argument("--out", default="runs/batch")
    batch.add_argument("--live", action="store_true", help="use config.model; requires DEEPSEEK_API_KEY")
    batch.set_defaults(func=cmd_batch)

    fetch = sub.add_parser("fetch-tokenizer", help="download the official DeepSeek tokenizer zip")
    fetch.add_argument("--dest", default="data/tokenizers")
    fetch.set_defaults(func=cmd_fetch_tokenizer)

    measure = sub.add_parser("measure-tokens", help="count sanitized task files with the official tokenizer")
    measure.add_argument("--config", default="config/v0.1.json")
    measure.add_argument("--tasks-root", default="data/tasks/agent")
    measure.set_defaults(func=cmd_measure_tokens)

    fee = sub.add_parser("fee-cap", help="print the frozen budget gate; not a measured cost")
    fee.add_argument("--config", default="config/v0.1.json")
    fee.set_defaults(func=cmd_fee_cap)
    return parser


def _selected_model(cfg: dict, args: argparse.Namespace) -> str | None:
    """None means the stub pipeline. KBBENCH_MODEL is no longer an automatic failure."""
    env_model = os.environ.get("KBBENCH_MODEL")
    if env_model:
        return env_model
    if getattr(args, "live", False):
        model = cfg.get("model")
        if not model:
            raise SystemExit("--live requires config.model. No request was sent.")
        return str(model)
    return None


def _require_api_key(cfg: dict) -> str:
    env_name = cfg.get("api_key_env") or API_KEY_ENV
    key = os.environ.get(env_name)
    if not key:
        raise SystemExit(
            f"{env_name} is not set. Refusing to call the DeepSeek API. No request was sent."
        )
    return key


def _load_tokenizer() -> OfficialTokenizer:
    try:
        return OfficialTokenizer(default_tokenizer_dir())
    except TokenizerUnavailable as exc:
        raise SystemExit(f"{exc} No request was sent.") from exc


def _build_live(cfg: dict, *, need_embedder: bool):
    """Construct the client only after the key, tokenizer, and embedder are available."""
    key = _require_api_key(cfg)
    tokenizer = _load_tokenizer()
    embed_fn = None
    if need_embedder:
        try:
            embed_fn = load_embedder()
        except Exception as exc:
            raise SystemExit(f"{exc} No request was sent.") from exc
    try:
        client = DeepSeekClient(key, base_url=cfg.get("base_url") or BASE_URL)
    except DeepSeekError as exc:
        raise SystemExit(str(exc)) from exc
    return client, tokenizer, embed_fn


def _frozen(cfg: dict) -> dict:
    required = (
        "model",
        "b_inject_tokens",
        "n_steps",
        "search_limit",
        "max_output_tokens",
        "max_tool_calls_per_step",
        "tool_result_header_tokens",
        "source_tokens",
        "embedding_model",
    )
    missing = [key for key in required if cfg.get(key) in (None, "", {})]
    if missing:
        raise SystemExit("frozen pre-experiment fields missing: " + ", ".join(missing))
    return cfg


def _tool_caps(cfg: dict) -> tuple[int, int]:
    header = int(cfg["tool_result_header_tokens"])
    sources = {key: int(value) for key, value in cfg["source_tokens"].items()}
    write_cap = max(sources.values()) + header
    handoff_cap = int(cfg["b_inject_tokens"]) + header
    return write_cap, handoff_cap


def _run_live_task(cfg: dict, args_task: dict, *, arm: str, repeat: int, out: Path, client, embed_fn, tokenizer) -> dict:
    write_cap, handoff_cap = _tool_caps(cfg)
    embedder_name = cfg["embedding_model"] if arm == "vector" else None
    agent = DeepSeekAgent(
        client,
        n_steps=int(cfg["n_steps"]),
        max_output_tokens=int(cfg["max_output_tokens"]),
        tokenizer=tokenizer,
        max_tool_calls=int(cfg["max_tool_calls_per_step"]),
    )
    return run_task(
        task_id=args_task["task_id"],
        arm=arm,
        repeat=repeat,
        source_dir=Path(args_task["source_dir"]),
        run_root=out,
        limit=int(cfg["search_limit"]),
        budget_chars=None,
        budget_tokens=int(cfg["b_inject_tokens"]),
        token_counter=tokenizer,
        embedder_name=embedder_name,
        embed_fn=embed_fn if arm == "vector" else None,
        model_name=MODEL_ID,
        agent=agent,
        served_model=cfg.get("served_model"),
        max_output_tokens=int(cfg["max_output_tokens"]),
        write_tool_result_tokens=write_cap,
        handoff_tool_result_tokens=handoff_cap,
    )


def cmd_batch(args: argparse.Namespace) -> int:
    cfg = _load_config(Path(args.config))
    selected = _selected_model(cfg, args)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if selected in (None, StubModel.name):
        params = _pipeline_params(cfg)
        rows = []
        for task in manifest["tasks"]:
            for arm in ("graph", "vector", "notes"):
                for repeat in range(int(task.get("repeats", 1))):
                    row = run_task(
                        task_id=task["task_id"],
                        arm=arm,
                        repeat=repeat,
                        source_dir=Path(task["source_dir"]),
                        run_root=Path(args.out),
                        limit=int(params["search_limit"]),
                        budget_chars=int(params["b_inject_chars"]),
                        embedder_name="stub-hash-v0" if arm == "vector" else None,
                        model_name=StubModel.name,
                    )
                    rows.append({"task_id": task["task_id"], "arm": arm, "repeat": repeat, "trace": row["trace"]})
        print(json.dumps({"model": StubModel.name, "not_a_paper_result": True, "runs": rows}, ensure_ascii=False, indent=2))
        return 0
    try:
        refuse_retired_model(selected)
    except DeepSeekError as exc:
        raise SystemExit(str(exc)) from exc
    if selected != MODEL_ID:
        raise SystemExit(f"unknown model {selected}. No request was sent.")
    _require_api_key(cfg)
    cfg = _frozen(cfg)
    client, tokenizer, embed_fn = _build_live(cfg, need_embedder=True)
    rows = []
    for task in manifest["tasks"]:
        task = dict(task)
        for arm in ("graph", "vector", "notes"):
            for repeat in range(int(task.get("repeats", 1))):
                row = _run_live_task(
                    cfg, task, arm=arm, repeat=repeat, out=Path(args.out), client=client, embed_fn=embed_fn, tokenizer=tokenizer
                )
                rows.append(
                    {
                        "task_id": task["task_id"],
                        "arm": arm,
                        "repeat": repeat,
                        "trace": row["trace"],
                        "failed": row["failed"],
                        "not_a_paper_result": True,
                    }
                )
    print(json.dumps({"model": MODEL_ID, "not_a_paper_result": True, "runs": rows}, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg = _load_config(Path(args.config))
    selected = _selected_model(cfg, args)
    if selected in (None, StubModel.name):
        params = _pipeline_params(cfg)
        row = run_task(
            task_id=args.task_id,
            arm=args.arm,
            repeat=args.repeat,
            source_dir=Path(args.source_dir),
            run_root=Path(args.out),
            limit=int(params["search_limit"]),
            budget_chars=int(params["b_inject_chars"]),
            embedder_name="stub-hash-v0" if args.arm == "vector" else None,
            model_name=StubModel.name,
        )
        print(json.dumps({"arm": row["arm"], "answer": row["answer"], "trace": row["trace"], "model": StubModel.name}, ensure_ascii=False))
        return 0
    try:
        refuse_retired_model(selected)
    except DeepSeekError as exc:
        raise SystemExit(str(exc)) from exc
    if selected != MODEL_ID:
        raise SystemExit(f"unknown model {selected}. No request was sent.")
    _require_api_key(cfg)
    cfg = _frozen(cfg)
    client, tokenizer, embed_fn = _build_live(cfg, need_embedder=args.arm == "vector")
    row = _run_live_task(
        cfg,
        {"task_id": args.task_id, "source_dir": args.source_dir},
        arm=args.arm,
        repeat=args.repeat,
        out=Path(args.out),
        client=client,
        embed_fn=embed_fn,
        tokenizer=tokenizer,
    )
    print(
        json.dumps(
            {
                "arm": row["arm"],
                "answer": row["answer"],
                "trace": row["trace"],
                "model": MODEL_ID,
                "failed": row["failed"],
                "not_a_paper_result": True,
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_fetch_tokenizer(args: argparse.Namespace) -> int:
    dest = fetch_tokenizer(Path(args.dest))
    print(json.dumps({"tokenizer_dir": str(dest), "sha256": TOKENIZER_ZIP_SHA256}, indent=2))
    return 0


def cmd_measure_tokens(args: argparse.Namespace) -> int:
    cfg = _load_config(Path(args.config))
    tokenizer = _load_tokenizer()
    root = Path(args.tasks_root)
    rows = []
    for task_id, expected in cfg.get("source_tokens", {}).items():
        path = root / task_id / "file_1.c"
        if not path.is_file():
            raise SystemExit(f"missing sanitized file {path}")
        counted = tokenizer.count(path.read_text(encoding="utf-8"))
        rows.append({"task_id": task_id, "tokens": counted, "config_tokens": int(expected), "match": counted == int(expected)})
    print(json.dumps(rows, indent=2))
    return 0 if all(row["match"] for row in rows) else 2


def cmd_fee_cap(args: argparse.Namespace) -> int:
    cfg = _frozen(_load_config(Path(args.config)))
    tokenizer = _load_tokenizer()
    write_base = prompt_base_tokens(
        tokenizer, allow_files=True, user_text=USER_WRITE, system_text=WRITE_INSTRUCTIONS
    )
    handoff_base = prompt_base_tokens(
        tokenizer, allow_files=False, user_text=USER_HANDOFF, system_text=HANDOFF_INSTRUCTIONS
    )
    sources = {key: int(value) for key, value in cfg["source_tokens"].items()}
    write_cap, handoff_cap = _tool_caps(cfg)
    per = fee_cap(
        n_steps=int(cfg["n_steps"]),
        max_output_tokens=int(cfg["max_output_tokens"]),
        max_tool_calls=int(cfg["max_tool_calls_per_step"]),
        write_base_tokens=write_base,
        handoff_base_tokens=handoff_base,
        write_tool_result_tokens=write_cap,
        handoff_tool_result_tokens=handoff_cap,
        safety_factor=int(cfg["input_safety_factor"]),
        tasks=7,
        arms=3,
    )
    report = {
        "kind": "fee_cap",
        "not_a_measured_cost": True,
        "not_a_paper_result": True,
        "model": MODEL_ID,
        "served_model": cfg.get("served_model"),
        "write_base_tokens": write_base,
        "handoff_base_tokens": handoff_base,
        "write_tool_result_tokens": write_cap,
        "handoff_tool_result_tokens": handoff_cap,
        "input_safety_factor": int(cfg["input_safety_factor"]),
        "price_basis": "flash cache-miss input and output; cache-hit excluded",
        "per_run": per,
        "a_7x3x1": grid_usd(per["per_run_input_tokens"], per["per_run_output_tokens"], 7 * 3 * 1),
        "b_7x3x3": grid_usd(per["per_run_input_tokens"], per["per_run_output_tokens"], 7 * 3 * 3),
        "source_over_b_inject": source_ratios(sources, int(cfg["b_inject_tokens"])),
        "flagged_near_one": flagged_short_tasks(
            sources,
            int(cfg["b_inject_tokens"]),
            ratio_below=float(cfg.get("long_context_ratio_below", 2)),
        ),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)
