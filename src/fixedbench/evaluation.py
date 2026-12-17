import io
import json
import re
import tarfile
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from fixedbench.data import swebench_rows


def _copy_to_container(container, source: Path, destination) -> None:
    parent = str(destination.parent)
    result = container.exec_run(["mkdir", "-p", parent])
    if result.exit_code:
        raise ValueError(f"Could not create {parent} in the test container.")

    contents = source.read_bytes()
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        entry = tarfile.TarInfo(destination.name)
        entry.size = len(contents)
        tar.addfile(entry, io.BytesIO(contents))
    if not container.put_archive(parent, archive.getvalue()):
        raise ValueError(f"Could not copy {destination} into the test container.")


def run_resolution(
    dataset: Path,
    predictions: list[dict],
    *,
    run_id: str,
    workers: int,
    timeout: int,
    task: str = "resolved",
) -> None:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", run_id):
        raise ValueError(
            "The run ID must start with a letter or number and use letters, numbers, dots, underscores, or hyphens."
        )
    if workers < 1 or timeout < 1:
        raise ValueError("Workers and timeout must be positive.")
    for row in predictions:
        model = row.get("model_name_or_path")
        if not isinstance(model, str) or not model.strip():
            raise ValueError(
                f"Expected a model_name_or_path string for {row['instance_id']!r}."
            )
    try:
        harness = import_module("swebench.harness.run_evaluation")
    except ModuleNotFoundError as error:
        if error.name != "swebench":
            raise
        raise ValueError(
            "Install the evaluation extra with pip install 'fixedbench[evaluation]'."
        ) from error

    rows = swebench_rows(dataset, task)
    with TemporaryDirectory() as scratch:
        exported = Path(scratch) / "instances.jsonl"
        submissions = Path(scratch) / "predictions.jsonl"
        with exported.open("w", encoding="utf-8") as output:
            for row in rows:
                output.write(json.dumps(row) + "\n")
        with submissions.open("w", encoding="utf-8") as output:
            for row in predictions:
                output.write(json.dumps(row) + "\n")
        original_copy = harness.copy_to_container
        harness.copy_to_container = _copy_to_container
        try:
            report = harness.main(
                dataset_name=str(exported),
                split="test",
                instance_ids=[row["instance_id"] for row in predictions],
                predictions_path=str(submissions),
                max_workers=workers,
                force_rebuild=False,
                cache_level="env",
                clean=False,
                open_file_limit=4096,
                run_id=run_id,
                timeout=timeout,
                namespace="swebench",
                rewrite_reports=False,
                modal=False,
            )
        finally:
            harness.copy_to_container = original_copy
    summary = json.loads(Path(report).read_text(encoding="utf-8"))
    if summary["error_instances"]:
        raise ValueError(
            f"SWE-bench reported {summary['error_instances']} evaluation error(s) in {report}."
        )
