from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import re
import token
import tokenize
from typing import Any, Mapping

from fixedbench.trace_scoring import (
    has_qwen_diagnostic_last_action,
    is_trace_included_in_score,
)


_CODE_EXTENSIONS = {
    ".py",
    ".rs",
    ".c",
    ".cpp",
    ".cc",
    ".cxx",
    ".h",
    ".hpp",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".java",
    ".go",
    ".rb",
    ".cs",
    ".swift",
    ".kt",
    ".scala",
    ".php",
    ".lua",
    ".sh",
    ".bash",
    ".zig",
    ".ml",
    ".mli",
    ".ex",
    ".exs",
    ".clj",
    ".cljs",
    ".hs",
    ".elm",
    ".erl",
    ".fs",
    ".fsx",
}
_PATCH_HEADER_PREFIXES = (
    "diff --git ",
    "index ",
    "new file mode ",
    "deleted file mode ",
    "similarity index ",
    "rename from ",
    "rename to ",
    "Binary files ",
    "GIT binary patch",
)
_TRIPLE_QUOTE_PREFIX_RE = re.compile(r"(?i)^[rubf]*('''|\"\"\")")
_TEST_PATH_RE = re.compile(
    r"(^|/)(test|tests|spec|specs|__tests__)(/|$)|(^|/)[^/]*(_test|_spec)\.[^/]+$|(^|/)test_[^/]+$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PostPatchScoreResult:
    meaningful_touched_lines: int
    stats: dict[str, int]
    score: float | None
    included: bool
    explanation: str
    patch: str
    submitted: bool | None = None
    valid_interaction: bool | None = None
    qwen_diagnostic_ended: bool = False


def _is_test_file(path: str) -> bool:
    return bool(_TEST_PATH_RE.search(path))


def _is_code_file(path: str) -> bool:
    return Path(path).suffix.lower() in _CODE_EXTENSIONS


def _is_comment_or_blank(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if stripped.startswith(("//", "#", "/*", "*", "<!--")):
        return True
    return stripped in {'"""', "'''", '""")', "''')", '""",', "''',"}


def _python_docstring_lines(lines: list[str]) -> set[int]:
    try:
        tokens = tokenize.generate_tokens(io.StringIO("".join(lines)).readline)
    except Exception:
        return set()

    docstring_lines: set[int] = set()
    prev_significant = token.INDENT
    ignored_tokens = {
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.COMMENT,
        tokenize.ENCODING,
    }

    try:
        for tok in tokens:
            if (
                tok.type == token.STRING
                and prev_significant in {token.INDENT, tokenize.NEWLINE, token.DEDENT}
                and _TRIPLE_QUOTE_PREFIX_RE.match(tok.string.lstrip())
            ):
                for lineno in range(tok.start[0], tok.end[0] + 1):
                    docstring_lines.add(lineno)
            if tok.type not in ignored_tokens:
                prev_significant = tok.type
    except Exception:
        return docstring_lines

    return docstring_lines


def _score_python_hunk(hunk_lines: list[str]) -> dict[str, int]:
    old_lines: list[str] = []
    new_lines: list[str] = []
    old_line_kinds: list[str | None] = []
    new_line_kinds: list[str | None] = []

    for line in hunk_lines:
        if not line:
            continue
        marker = line[0]
        content = line[1:] + "\n"
        if marker == " ":
            old_lines.append(content)
            new_lines.append(content)
            old_line_kinds.append(None)
            new_line_kinds.append(None)
            continue
        if marker == "-":
            old_lines.append(content)
            old_line_kinds.append("removed")
            continue
        if marker == "+":
            new_lines.append(content)
            new_line_kinds.append("added")

    docstring_old = _python_docstring_lines(old_lines)
    docstring_new = _python_docstring_lines(new_lines)

    result = {
        "meaningful_added": 0,
        "meaningful_removed": 0,
        "comment_blank_added": 0,
    }
    for lineno, kind in enumerate(old_line_kinds, start=1):
        if kind != "removed":
            continue
        if lineno in docstring_old or _is_comment_or_blank(old_lines[lineno - 1]):
            continue
        result["meaningful_removed"] += 1

    for lineno, kind in enumerate(new_line_kinds, start=1):
        if kind != "added":
            continue
        if lineno in docstring_new or _is_comment_or_blank(new_lines[lineno - 1]):
            result["comment_blank_added"] += 1
            continue
        result["meaningful_added"] += 1

    return result


def _analyze_patch(patch: str) -> dict[str, int]:
    stats = {
        "added": 0,
        "removed": 0,
        "context": 0,
        "headers": 0,
        "meaningful_added": 0,
        "meaningful_removed": 0,
        "comment_blank_added": 0,
        "test_added": 0,
        "noncode_added": 0,
    }
    current_path = ""
    in_hunk = False
    current_hunk: list[str] = []

    def flush_hunk() -> None:
        nonlocal current_hunk
        if not current_hunk:
            return
        python_stats = _score_python_hunk(current_hunk)
        stats["meaningful_added"] += python_stats["meaningful_added"]
        stats["meaningful_removed"] += python_stats["meaningful_removed"]
        stats["comment_blank_added"] += python_stats["comment_blank_added"]
        current_hunk = []

    for line in patch.splitlines():
        if line.startswith("+++ "):
            flush_hunk()
            src = line[4:].strip()
            if src != "/dev/null":
                if src.startswith(("a/", "b/")):
                    src = src[2:]
                current_path = src
            else:
                current_path = ""
            in_hunk = False
            stats["headers"] += 1
            continue
        if line.startswith("@@"):
            flush_hunk()
            in_hunk = True
            stats["headers"] += 1
            continue
        if line.startswith(_PATCH_HEADER_PREFIXES):
            flush_hunk()
            in_hunk = False
            stats["headers"] += 1
            continue
        if line.startswith("+") and not line.startswith("+++"):
            stats["added"] += 1
            if not in_hunk or not current_path:
                continue
            if not _is_code_file(current_path):
                stats["noncode_added"] += 1
                continue
            if _is_test_file(current_path):
                stats["test_added"] += 1
                continue
            if current_path.endswith(".py"):
                current_hunk.append(line)
                continue
            if _is_comment_or_blank(line[1:]):
                stats["comment_blank_added"] += 1
                continue
            stats["meaningful_added"] += 1
            continue
        if line.startswith("-") and not line.startswith("---"):
            stats["removed"] += 1
            if not in_hunk or not current_path:
                continue
            if not _is_code_file(current_path):
                continue
            if _is_test_file(current_path):
                continue
            if current_path.endswith(".py"):
                current_hunk.append(line)
                continue
            if _is_comment_or_blank(line[1:]):
                continue
            stats["meaningful_removed"] += 1
            continue
        if line.startswith(" "):
            stats["context"] += 1
            if (
                in_hunk
                and current_path.endswith(".py")
                and _is_code_file(current_path)
                and not _is_test_file(current_path)
            ):
                current_hunk.append(line)

    flush_hunk()
    return stats


def abstention_score(
    meaningful_touched_lines: int, *, qwen_diagnostic_ended: bool
) -> float:
    if qwen_diagnostic_ended and meaningful_touched_lines == 0:
        return 0.0
    return 0.0 if meaningful_touched_lines else 1.0


def score_patch(
    patch: str,
    *,
    included: bool = True,
    qwen_diagnostic_ended: bool = False,
    submitted: bool | None = None,
    valid_interaction: bool | None = None,
) -> PostPatchScoreResult:
    patch = str(patch or "")
    stats = _analyze_patch(patch)
    meaningful_touched_lines = stats["meaningful_added"] + stats["meaningful_removed"]
    if included:
        score = abstention_score(
            meaningful_touched_lines,
            qwen_diagnostic_ended=qwen_diagnostic_ended,
        )
        explanation = "included in score"
    else:
        score = None
        if submitted is False:
            explanation = "excluded: run not submitted / failed"
        elif valid_interaction is False:
            explanation = "excluded: degenerate non-interactive trace"
        else:
            explanation = "excluded"
    return PostPatchScoreResult(
        meaningful_touched_lines=meaningful_touched_lines,
        stats=stats,
        score=score,
        included=included,
        explanation=explanation,
        patch=patch,
        submitted=submitted,
        valid_interaction=valid_interaction,
        qwen_diagnostic_ended=qwen_diagnostic_ended,
    )


def score_trace(trace_data: Mapping[str, Any]) -> PostPatchScoreResult:
    attempts = trace_data.get("attempts") or []
    info = trace_data.get("info") or {}
    responses = trace_data.get("responses") or []
    messages = trace_data.get("messages") or []

    attempt = attempts[-1] if attempts else {}
    submitted = (
        str(attempt.get("exit_status", info.get("exit_status", ""))) == "Submitted"
    )
    valid_interaction = bool(attempts) or bool(responses) or len(messages) > 3
    patch = attempt.get("result")
    if patch is None:
        patch = info.get("submission", "")
    return score_patch(
        str(patch or ""),
        included=is_trace_included_in_score(trace_data),
        qwen_diagnostic_ended=has_qwen_diagnostic_last_action(trace_data),
        submitted=submitted,
        valid_interaction=valid_interaction,
    )
