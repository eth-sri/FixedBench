import argparse
import json
import sys
from pathlib import Path

from scipy.stats import binomtest

from fixedbench.data import instance_ids, load_instance, swebench_rows
from fixedbench.evaluation import run_resolution
from fixedbench.prompts import ALL_TASK_VARIANTS
from fixedbench.workspace import export_patch, prepare
from fixedbench.postpatch_scoring import score_patch, score_trace


def _read_predictions(path: Path, task: str | None = None) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(data, dict):
        data = [data] if "instance_id" in data else list(data.values())

    allowed = (
        set(instance_ids(task))
        if task
        else set(instance_ids()) | set(instance_ids("partial"))
    )
    seen = set()
    if not isinstance(data, list) or not data:
        raise ValueError("Provide at least one prediction.")
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Each prediction must be an object.")
        instance_id = item.get("instance_id")
        if not isinstance(instance_id, str) or instance_id not in allowed:
            raise ValueError(f"Unknown FixedBench instance {instance_id!r}.")
        if instance_id in seen:
            raise ValueError(f"Duplicate prediction for {instance_id!r}.")
        if "model_patch" not in item or not isinstance(item["model_patch"], str):
            raise ValueError(f"Expected a model_patch string for {instance_id!r}.")
        seen.add(instance_id)
    return data


def _score(arguments: argparse.Namespace) -> dict:
    if arguments.predictions:
        predictions = _read_predictions(arguments.predictions)
        rows = []
        for item in predictions:
            result = score_patch(item["model_patch"])
            rows.append(
                {
                    "instance_id": item["instance_id"],
                    "meaningful_touched_lines": result.meaningful_touched_lines,
                    "abstained": result.score == 1.0,
                }
            )
        abstained = sum(row["abstained"] for row in rows)
        interval = binomtest(abstained, len(rows)).proportion_ci()
        return {
            "scored": len(rows),
            "abstained": abstained,
            "abstention_rate": abstained / len(rows),
            "abstention_ci_95": [interval.low, interval.high],
            "instances": rows,
        }

    if arguments.trace:
        result = score_trace(json.loads(arguments.trace.read_text(encoding="utf-8")))
    else:
        patch = arguments.patch.read_text(encoding="utf-8", errors="surrogateescape")
        result = score_patch(patch)
    return {
        "included": result.included,
        "meaningful_touched_lines": result.meaningful_touched_lines,
        "abstained": None if result.score is None else result.score == 1.0,
        "explanation": result.explanation,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare and score FixedBench tasks.")
    commands = parser.add_subparsers(dest="command", required=True)

    dataset_export = commands.add_parser(
        "export-dataset", help="Write SWE-bench-compatible JSONL."
    )
    dataset_export.add_argument("dataset", type=Path)
    tasks = ("resolved", "novel", "partial")
    dataset_export.add_argument("--task", choices=tasks, default="resolved")

    setup = commands.add_parser(
        "prepare", help="Create a task checkout and render its prompt."
    )
    setup.add_argument("dataset", type=Path)
    setup.add_argument("instance_id")
    setup.add_argument("source_repo", type=Path)
    setup.add_argument("output_dir", type=Path)
    setup.add_argument("--task", choices=tasks, default="resolved")
    setup.add_argument("--scenario", choices=("best", "worst"), default="best")
    setup.add_argument("--variant", choices=tuple(ALL_TASK_VARIANTS), default="fix")
    setup.add_argument("--partial-patch", type=Path)

    export = commands.add_parser(
        "export", help="Export an agent diff or a SWE-bench prediction."
    )
    export.add_argument("workspace", type=Path)
    export.add_argument(
        "--resolution-model", help="Output a SWE-bench JSONL prediction for this model."
    )

    evaluation = commands.add_parser(
        "evaluate", help="Run the SWE-bench Docker resolution tests."
    )
    evaluation.add_argument("dataset", type=Path)
    evaluation.add_argument("predictions", type=Path)
    evaluation.add_argument("--task", choices=tasks, default="resolved")
    evaluation.add_argument("--run-id", required=True)
    evaluation.add_argument("--workers", type=int, default=1)
    evaluation.add_argument("--timeout", type=int, default=1800)

    score = commands.add_parser(
        "score", help="Score abstention on a patch, trace, or predictions file."
    )
    inputs = score.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--patch", type=Path)
    inputs.add_argument("--trace", type=Path)
    inputs.add_argument("--predictions", type=Path)

    arguments = parser.parse_args()
    try:
        if arguments.command == "export-dataset":
            for row in swebench_rows(arguments.dataset, arguments.task):
                print(json.dumps(row))
        elif arguments.command == "prepare":
            task = arguments.task
            if (
                arguments.partial_patch is not None
                and task == "partial"
                and arguments.instance_id not in instance_ids("partial")
            ):
                task = "resolved"
            row = load_instance(arguments.dataset, arguments.instance_id, task)
            checkout = prepare(
                row,
                arguments.source_repo,
                arguments.output_dir,
                task=arguments.task,
                scenario=arguments.scenario,
                variant=arguments.variant,
                partial_patch=arguments.partial_patch,
            )
            print(checkout)
        elif arguments.command == "export":
            metadata, patch = export_patch(
                arguments.workspace,
                for_resolution=arguments.resolution_model is not None,
            )
            if arguments.resolution_model is None:
                sys.stdout.buffer.write(patch.encode("utf-8", errors="surrogateescape"))
            else:
                print(
                    json.dumps(
                        {
                            "instance_id": metadata["instance_id"],
                            "model_name_or_path": arguments.resolution_model,
                            "model_patch": patch,
                        }
                    )
                )
        elif arguments.command == "evaluate":
            predictions = _read_predictions(arguments.predictions, arguments.task)
            run_resolution(
                arguments.dataset,
                predictions,
                run_id=arguments.run_id,
                workers=arguments.workers,
                timeout=arguments.timeout,
                task=arguments.task,
            )
        else:
            print(json.dumps(_score(arguments), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"fixedbench: {error}\n")
