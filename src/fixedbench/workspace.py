import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fixedbench.prompts import ALL_TASK_VARIANTS


def _git(
    *arguments: str,
    cwd: Path | None = None,
    data: bytes | None = None,
    index: Path | None = None,
) -> bytes:
    environment = os.environ.copy()
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        environment.pop(variable, None)
    if index is not None:
        environment["GIT_INDEX_FILE"] = str(index)
    process = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *arguments],
        cwd=cwd,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
        check=False,
    )
    if process.returncode:
        detail = process.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(detail or f"Git exited with status {process.returncode}.")
    return process.stdout


def prepare(
    row: dict,
    source: Path,
    destination: Path,
    *,
    task: str,
    scenario: str,
    variant: str,
    partial_patch: Path | None,
) -> Path:
    if partial_patch is not None and task != "partial":
        raise ValueError("--partial-patch requires --task partial.")
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if partial_patch is not None:
        patch = partial_patch.read_bytes()
    elif task == "partial":
        patch = (row.get("nano_patch") or "").encode("utf-8")
    elif task == "resolved":
        patch = row["patch"].encode("utf-8")
    else:
        patch = b""
    if task != "novel" and not patch.strip():
        raise ValueError(f"The {task} task requires a nonempty starting patch.")

    destination.mkdir()
    try:
        with TemporaryDirectory(dir=destination.parent) as scratch:
            bundle = Path(scratch)
            checkout = bundle / "repo"
            base_commit = row["base_commit"]
            _git("init", "--quiet", str(checkout))
            _git(
                "fetch",
                "--quiet",
                "--no-tags",
                "--no-write-fetch-head",
                "--",
                str(source),
                base_commit,
                cwd=checkout,
            )
            _git("checkout", "--quiet", "--detach", base_commit, cwd=checkout)
            if patch:
                if not patch.endswith(b"\n"):
                    patch += b"\n"
                _git(
                    "apply",
                    "--index",
                    "--whitespace=nowarn",
                    "-",
                    cwd=checkout,
                    data=patch,
                )
                _git(
                    "-c",
                    "user.name=FixedBench",
                    "-c",
                    "user.email=fixedbench@localhost",
                    "commit",
                    "--quiet",
                    "--no-gpg-sign",
                    "-m",
                    "Update repository",
                    cwd=checkout,
                )
            start = _git("rev-parse", "HEAD", cwd=checkout).decode().strip()
            if scenario == "worst":
                (checkout / ".git").rename(bundle / "git")
            (bundle / "metadata.json").write_text(
                json.dumps(
                    {
                        "instance_id": row["instance_id"],
                        "base_commit": row["base_commit"],
                        "start_commit": start,
                        "task": task,
                        "scenario": scenario,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            prompt = ALL_TASK_VARIANTS[variant].format(task=row["problem_statement"])
            (bundle / "prompt.txt").write_text(prompt, encoding="utf-8")
            bundle.rename(destination)
    except BaseException:
        destination.rmdir()
        raise
    return destination / "repo"


def export_patch(bundle: Path, *, for_resolution: bool) -> tuple[dict, str]:
    bundle = bundle.resolve()
    metadata = json.loads((bundle / "metadata.json").read_text(encoding="utf-8"))
    checkout = bundle / "repo"
    git_dir = bundle / "git" if metadata["scenario"] == "worst" else checkout / ".git"
    options = (f"--git-dir={git_dir}", f"--work-tree={checkout}")
    baseline = metadata["base_commit"] if for_resolution else metadata["start_commit"]
    with TemporaryDirectory() as scratch:
        index = Path(scratch) / "index"
        _git(*options, "read-tree", metadata["start_commit"], cwd=checkout, index=index)
        _git(*options, "add", "--all", "--", ".", cwd=checkout, index=index)
        patch = _git(
            *options,
            "diff",
            "--cached",
            "--binary",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            baseline,
            "--",
            cwd=checkout,
            index=index,
        )
    return metadata, patch.decode("utf-8", errors="surrogateescape")
