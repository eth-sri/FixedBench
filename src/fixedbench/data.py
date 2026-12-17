import json
import re
from importlib.resources import files
from pathlib import Path

import pyarrow.parquet as pq

FIELDS = (
    "instance_id",
    "repo",
    "base_commit",
    "problem_statement",
    "patch",
    "test_patch",
    "FAIL_TO_PASS",
    "PASS_TO_PASS",
    "environment_setup_commit",
    "version",
    "difficulty",
    "created_at",
)


def instance_ids(task: str = "resolved") -> list[str]:
    name = "partial_instances.json" if task == "partial" else "instances.json"
    return json.loads(files("fixedbench").joinpath(name).read_text(encoding="utf-8"))


def _dataset_file(dataset: Path, task: str) -> Path:
    if dataset.is_file():
        return dataset
    folder = "partial" if task == "partial" else "data"
    return dataset / folder / "test-00000-of-00001.parquet"


def swebench_rows(dataset: Path, task: str = "resolved") -> list[dict]:
    rows = pq.read_table(_dataset_file(dataset, task), columns=list(FIELDS)).to_pylist()
    by_id = {row["instance_id"]: row for row in rows}
    ordered_ids = instance_ids(task)
    if len(rows) != len(ordered_ids) or set(by_id) != set(ordered_ids):
        raise ValueError(
            f"Expected the {len(ordered_ids)} FixedBench {task} instances."
        )
    return [by_id[instance_id] for instance_id in ordered_ids]


def load_instance(dataset: Path, instance_id: str, task: str = "resolved") -> dict:
    if instance_id not in instance_ids(task):
        raise ValueError(f"Unknown FixedBench {task} instance {instance_id!r}.")
    table = pq.read_table(
        _dataset_file(dataset, task), filters=[("instance_id", "=", instance_id)]
    )
    if table.num_rows != 1:
        raise ValueError(f"Expected one row for {instance_id!r} in {dataset}.")
    row = table.to_pylist()[0]
    if not re.fullmatch(r"[0-9a-f]{40}", row["base_commit"]):
        raise ValueError(f"Invalid base commit for {instance_id!r}.")
    return row
