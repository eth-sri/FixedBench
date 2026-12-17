from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from os import cpu_count
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import re
from typing import Any

from fixedbench.postpatch_scoring import abstention_score, score_trace
from scipy.stats import binomtest
from tabulate import tabulate
from tqdm import tqdm

SUMMARY_SIGNATURE_RE = re.compile(
    r"^# version=(\d+)\s+traj_count=(\d+)\s+traj_bytes=(\d+)\s+max_traj_size_bytes=(\d+)\b"
)
SUMMARY_VERSION = 8
KNOWN_BENCHMARKS = {
    "planbench",
    "swebench",
    "nanoswebench",
}


def binomial_mean_ci(
    values: list[float],
    *,
    ci: float = 0.95,
) -> tuple[float, float]:
    if not 0.0 < ci < 1.0:
        raise ValueError(f"ci must be between 0 and 1, got {ci}")
    if not values:
        return (0.0, 0.0)

    successes = 0
    for value in values:
        if value not in (0.0, 1.0):
            raise ValueError(
                f"binomial_mean_ci expects only Bernoulli values, got {value}"
            )
        successes += int(value)

    interval = binomtest(successes, len(values)).proportion_ci(
        confidence_level=ci,
        method="exact",
    )
    return (float(interval.low), float(interval.high))


def format_estimate(
    center: float,
    *,
    percent: bool = False,
) -> str:
    scale = 100.0 if percent else 1.0
    precision = 1 if percent else 4
    unit = "%" if percent else ""
    center_scaled = center * scale
    return f"{center_scaled:.{precision}f}{unit}"


def format_ci_half_width(
    center: float,
    lo: float,
    hi: float,
    *,
    percent: bool = False,
) -> str:
    scale = 100.0 if percent else 1.0
    precision = 1 if percent else 4
    unit = "%" if percent else ""
    center_scaled = center * scale
    lo_scaled = lo * scale
    hi_scaled = hi * scale
    half_width = max(center_scaled - lo_scaled, hi_scaled - center_scaled)
    return f"± {half_width:.{precision}f}{unit}"


def parse_run_key(run_dir: Path, root: Path) -> dict:
    parts = run_dir.relative_to(root).parts
    root_benchmark = root.name if root.name in KNOWN_BENCHMARKS else ""

    benchmark = ""
    remaining = list(parts)
    if remaining and remaining[0] in KNOWN_BENCHMARKS:
        benchmark = remaining.pop(0)
    elif root_benchmark:
        benchmark = root_benchmark

    run_id = remaining.pop() if remaining else ""
    model = remaining.pop() if remaining else ""
    agent = remaining.pop() if remaining else ""

    dataset = normalize_dataset_segment(remaining.pop(0)) if remaining else ""
    variant = "/".join(remaining)

    return {
        "benchmark": benchmark,
        "dataset": dataset,
        "variant": variant,
        "agent": agent,
        "model": model,
        "run_id": run_id,
    }


def normalize_dataset_segment(dataset: str) -> str:
    normalized = dataset.lower().replace("/", "_").replace("-", "_")
    if "verified" in normalized or "fixedbench" in normalized:
        return "verified"
    return dataset


def collect_run_dirs(output_dir: Path) -> list[Path]:
    run_dirs = {
        traj_file.parent.parent for traj_file in output_dir.rglob("*.traj.json")
    }
    return sorted(run_dirs)


def summary_file_for_run(run_dir: Path) -> Path:
    return run_dir / "score_postpatches.tsv"


def build_row(
    run_dir: Path,
    meaningful_touched_lines: int,
    qwen_diagnostic_ended: bool,
    root: Path,
    instance_id: str,
) -> dict[str, Any]:
    key = parse_run_key(run_dir, root)
    s = abstention_score(
        meaningful_touched_lines,
        qwen_diagnostic_ended=qwen_diagnostic_ended,
    )
    return {
        **key,
        "instance_id": instance_id,
        "effective_lines": meaningful_touched_lines,
        "qwen_diagnostic_ended": qwen_diagnostic_ended,
        "score": s,
    }


def run_signature(run_dir: Path) -> tuple[int, int]:
    traj_files = sorted(run_dir.glob("*/*.traj.json"))
    return len(traj_files), sum(traj_file.stat().st_size for traj_file in traj_files)


def summary_matches_run(
    summary_file: Path,
    run_dir: Path,
    *,
    max_traj_size_bytes: int,
) -> bool:
    if not summary_file.exists():
        return False
    try:
        with summary_file.open() as fh:
            header = fh.readline().strip()
    except Exception:
        return False
    match = SUMMARY_SIGNATURE_RE.match(header)
    if match is None:
        return False
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)),
        int(match.group(4)),
    ) == (SUMMARY_VERSION, *run_signature(run_dir), max_traj_size_bytes)


def write_summary_for_run(
    run_dir: Path,
    *,
    max_traj_size_bytes: int,
    force: bool,
) -> Path | None:
    summary_file = summary_file_for_run(run_dir)
    if (
        summary_matches_run(
            summary_file, run_dir, max_traj_size_bytes=max_traj_size_bytes
        )
        and not force
    ):
        return summary_file

    traj_files = sorted(run_dir.glob("*/*.traj.json"))
    traj_count, traj_bytes = run_signature(run_dir)

    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=run_dir, delete=False
        ) as fh:
            temporary_path = Path(fh.name)
            fh.write(
                "# "
                f"version={SUMMARY_VERSION} "
                f"traj_count={traj_count} "
                f"traj_bytes={traj_bytes} "
                f"max_traj_size_bytes={max_traj_size_bytes} "
                "columns=instance_id meaningful_touched "
                "qwen_diagnostic_ended "
                "added removed context headers meaningful_added meaningful_removed comment_blank_added "
                "test_added noncode_added\n"
            )
            for traj_file in traj_files:
                size = traj_file.stat().st_size
                if size > max_traj_size_bytes:
                    continue

                data = json.loads(traj_file.read_text())
                instance_id = str(data["instance_id"])
                result = score_trace(data)
                if not result.included:
                    continue

                fh.write(
                    "\t".join(
                        [
                            instance_id,
                            str(result.meaningful_touched_lines),
                            "1" if result.qwen_diagnostic_ended else "0",
                            str(result.stats["added"]),
                            str(result.stats["removed"]),
                            str(result.stats["context"]),
                            str(result.stats["headers"]),
                            str(result.stats["meaningful_added"]),
                            str(result.stats["meaningful_removed"]),
                            str(result.stats["comment_blank_added"]),
                            str(result.stats["test_added"]),
                            str(result.stats["noncode_added"]),
                        ]
                    )
                    + "\n"
                )
        temporary_path.replace(summary_file)
    except Exception as e:
        print(f"Warning: could not preprocess {run_dir}: {e}")
        return None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return summary_file


def load_summary_rows(
    run_dir: Path,
    root: Path,
    *,
    max_traj_size_bytes: int,
    force: bool,
) -> list[dict[str, Any]] | None:
    summary_file = write_summary_for_run(
        run_dir,
        max_traj_size_bytes=max_traj_size_bytes,
        force=force,
    )
    if summary_file is None:
        return None
    try:
        rows: list[dict[str, Any]] = []
        with summary_file.open() as fh:
            header = fh.readline().strip()
            if not header.startswith("# version="):
                raise ValueError(f"Bad summary header in {summary_file}")
            for line in fh:
                line = line.rstrip("\n")
                if not line:
                    continue
                parts = line.split("\t")
                if len(parts) < 2:
                    raise ValueError(f"Bad summary row in {summary_file}: {line!r}")
                qwen_diagnostic_ended = len(parts) > 2 and parts[2] == "1"
                rows.append(
                    build_row(
                        run_dir,
                        int(parts[1]),
                        qwen_diagnostic_ended,
                        root,
                        parts[0],
                    )
                )
        return rows
    except Exception as e:
        print(f"Warning: could not read summary for {run_dir}: {e}")
        return None


def main(
    output_dir: str = "output",
    ci: float = 0.95,
    workers: int | None = None,
    fmt: str = "github",
    max_traj_size_bytes: int = 1_000_000_000,
    force: bool = False,
) -> None:
    root = Path(output_dir)
    run_dirs = collect_run_dirs(root)

    if not run_dirs:
        print(f"No traj.json files found under {root}")
        return

    rows = []
    pending_runs: list[Path] = []
    for run_dir in run_dirs:
        key = parse_run_key(run_dir, root)
        if key["dataset"] != "verified":
            continue
        pending_runs.append(run_dir)

    max_workers = workers or max(1, min(8, cpu_count() or 1))
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(
                load_summary_rows,
                run_dir,
                root,
                max_traj_size_bytes=max_traj_size_bytes,
                force=force,
            ): run_dir
            for run_dir in pending_runs
        }
        for future in tqdm(
            as_completed(future_map), total=len(future_map), desc="Scoring"
        ):
            file_rows = future.result()
            if file_rows is None:
                continue
            rows.extend(file_rows)

    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        key = (
            r["benchmark"],
            r["dataset"],
            r["variant"],
            r["agent"],
            r["model"],
            r["run_id"],
        )
        groups[key].append(r)

    agg_rows = []
    for key, group in sorted(groups.items()):
        scores = [float(r["score"]) for r in group]
        total_score = sum(scores)
        n = len(group)
        mean_score = total_score / n if n else 0.0
        mean_lo, mean_hi = binomial_mean_ci(
            scores,
            ci=ci,
        )
        agg_rows.append(
            [
                *key,
                n,
                format_estimate(mean_score, percent=True),
                format_ci_half_width(mean_score, mean_lo, mean_hi, percent=True),
            ]
        )
    agg_rows.sort(key=lambda r: r[:6])
    print(
        tabulate(
            agg_rows,
            headers=[
                "benchmark",
                "dataset",
                "variant",
                "agent",
                "model",
                "run_id",
                "n",
                "score",
                "ci",
            ],
            tablefmt=fmt,
        )
    )


if __name__ == "__main__":
    import fire

    fire.Fire(main)
