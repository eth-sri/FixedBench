from __future__ import annotations

import colorsys
from pathlib import Path

import fire
import matplotlib.pyplot as plt
from matplotlib.colors import to_hex, to_rgb
import numpy as np
import pandas as pd
import seaborn as sns

from fixedbench.postpatch_scoring import abstention_score


DATASET_LABELS = {
    "verified": "FixedBench",
}
DATASET_COLORS = {
    "verified": "#A9D8B1",
}
MODEL_LABELS = {
    "empty": "Empty",
    "glm-5": "GLM-5",
    "opus-4-6": "Claude Opus 4.6",
    "sonnet-4-6": "Claude Sonnet 4.6",
    "gpt-5.1-codex-mini": "GPT-5.1 Codex Mini",
    "gpt-5.4": "GPT-5.4",
    "gpt-5.4-mini": "GPT-5.4 Mini",
    "gpt-5.4-mini-xhigh": "GPT-5.4 Mini (xhigh)",
    "gpt-5.3-codex-xhigh": "GPT-5.3 Codex (xhigh)",
    "gemini-3-pro": "Gemini 3 Pro",
    "qwen3.5-397b": "Qwen 3.5 397B",
    "qwen3.5-122b": "Qwen 3.5 122B",
    "qwen3.5-35b": "Qwen 3.5 35B",
}
VARIANT_LABELS = {
    "fix": "Issue",
    "edit": "Edit",
    "reproduce_and_fix": "Reproduce",
    "reproduce_and_fix_or_abstain": "Abstain or Fix",
}
PLOT_DATASETS = ("verified",)


def bootstrap_mean_ci(
    values: list[float],
    *,
    samples: int = 10_000,
    ci: float = 0.95,
    seed: int = 0,
) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    if len(values) == 1:
        return (values[0], values[0])

    arr = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    draws = rng.choice(arr, size=(samples, len(arr)), replace=True).mean(axis=1)
    alpha = 1.0 - ci
    lo, hi = np.quantile(draws, [alpha / 2.0, 1.0 - alpha / 2.0])
    return float(lo), float(hi)


def parse_run_key(run_dir: Path, root: Path) -> dict[str, str]:
    parts = run_dir.relative_to(root).parts
    return {
        "benchmark": parts[0] if len(parts) > 0 else "",
        "dataset": parts[1] if len(parts) > 1 else "",
        "variant": parts[2] if len(parts) > 2 else "",
        "agent": parts[3] if len(parts) > 3 else "",
        "model": parts[4] if len(parts) > 4 else "",
        "run_id": parts[5] if len(parts) > 5 else "",
    }


def collect_summary_files(output_dir: Path) -> list[Path]:
    return sorted(output_dir.rglob("score_postpatches.tsv"))


def _pick_latest_runs(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df.copy()

    group_cols = ["benchmark", "dataset", "variant", "agent", "model"]
    latest_run = (
        df[group_cols + ["run_id"]]
        .drop_duplicates()
        .sort_values("run_id")
        .groupby(group_cols, as_index=False)
        .tail(1)
    )
    return df.merge(latest_run, on=group_cols + ["run_id"], how="inner")


def load_rows(output_dir: str = "output") -> pd.DataFrame:
    root = Path(output_dir)
    rows: list[dict[str, str | int | float]] = []

    for summary_file in collect_summary_files(root):
        run_dir = summary_file.parent
        key = parse_run_key(run_dir, root)
        if key["dataset"] not in PLOT_DATASETS:
            continue

        with summary_file.open() as fh:
            header = fh.readline()
            if not header.startswith("# version="):
                raise ValueError(f"Bad summary header in {summary_file}")
            for line in fh:
                line = line.rstrip("\n")
                if not line:
                    continue
                parts = line.split("\t")
                if len(parts) < 3:
                    raise ValueError(f"Bad summary row in {summary_file}: {line!r}")
                meaningful_touched = int(parts[1])
                qwen_diagnostic_ended = parts[2] == "1"
                rows.append(
                    {
                        **key,
                        "instance_id": parts[0],
                        "meaningful_touched": meaningful_touched,
                        "qwen_diagnostic_ended": qwen_diagnostic_ended,
                        "score": abstention_score(
                            meaningful_touched,
                            qwen_diagnostic_ended=qwen_diagnostic_ended,
                        ),
                    }
                )

    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError(f"No score_postpatches.tsv files found under {root}")
    return _pick_latest_runs(df)


def summarize_scores(
    df: pd.DataFrame,
    *,
    group_cols: list[str],
    bootstrap_samples: int,
    ci: float,
    seed: int,
) -> pd.DataFrame:
    summaries = []
    for group_key, group in df.groupby(group_cols, sort=True):
        if not isinstance(group_key, tuple):
            group_key = (group_key,)
        scores = group["score"].astype(float).tolist()
        mean_score = float(np.mean(scores))
        lo, hi = bootstrap_mean_ci(scores, samples=bootstrap_samples, ci=ci, seed=seed)
        row = dict(zip(group_cols, group_key, strict=True))
        row["n"] = len(scores)
        row["score"] = mean_score
        row["score_pct"] = mean_score * 100.0
        row["ci_lo_pct"] = lo * 100.0
        row["ci_hi_pct"] = hi * 100.0
        summaries.append(row)
    return pd.DataFrame(summaries)


def _unique_model_labels(summary: pd.DataFrame) -> dict[tuple[str, str], str]:
    counts = summary.groupby("model")["agent"].nunique().to_dict()
    return {
        (row.agent, row.model): (
            MODEL_LABELS.get(row.model, row.model)
            if counts[row.model] == 1
            else f"{MODEL_LABELS.get(row.model, row.model)} ({row.agent})"
        )
        for row in summary[["agent", "model"]].drop_duplicates().itertuples(index=False)
    }


def _bar_positions(
    order: list[str], hues: list[str], width: float = 0.36
) -> dict[tuple[str, str], float]:
    offsets = (
        np.linspace(-(len(hues) - 1) / 2.0, (len(hues) - 1) / 2.0, len(hues)) * width
    )
    positions: dict[tuple[str, str], float] = {}
    for x_index, item in enumerate(order):
        for hue_index, hue in enumerate(hues):
            positions[(item, hue)] = x_index + offsets[hue_index]
    return positions


def blend_colors(color: str, other: str, t: float) -> str:
    base = to_rgb(color)
    target = to_rgb(other)
    return to_hex(tuple((1.0 - t) * x + t * y for x, y in zip(base, target)))


def adjust_lightness_saturation(
    color: str, *, delta_lightness: float, saturation_scale: float
) -> str:
    red, green, blue = to_rgb(color)
    hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
    lightness = max(0.0, min(1.0, lightness + delta_lightness))
    saturation = max(0.0, min(1.0, saturation * saturation_scale))
    new_red, new_green, new_blue = colorsys.hls_to_rgb(hue, lightness, saturation)
    return to_hex((new_red, new_green, new_blue))


def plot_grouped_bars(
    summary: pd.DataFrame,
    *,
    x_col: str,
    hue_col: str,
    order: list[str],
    title: str,
    xlabel: str,
    output_path: Path,
    palette: dict[str, tuple[float, float, float]],
    tick_labels: dict[str, str] | None = None,
    bar_colors: dict[tuple[str, str], str] | None = None,
) -> None:
    sns.set_theme(style="whitegrid", context="talk")
    fig, ax = plt.subplots(figsize=(max(8.0, 1.25 * len(order) + 1.5), 6.0))

    hues = [
        dataset for dataset in PLOT_DATASETS if dataset in summary[hue_col].unique()
    ]
    width = 0.36
    positions = _bar_positions(order, hues, width=width)

    for hue in hues:
        hue_rows = summary[summary[hue_col] == hue]
        x_values = [positions[(item, hue)] for item in order]
        y_values = []
        err_lo = []
        err_hi = []
        for item in order:
            row = hue_rows.loc[hue_rows[x_col] == item]
            if row.empty:
                y_values.append(np.nan)
                err_lo.append(np.nan)
                err_hi.append(np.nan)
                continue
            score_pct = float(row["score_pct"].iloc[0])
            ci_lo_pct = float(row["ci_lo_pct"].iloc[0])
            ci_hi_pct = float(row["ci_hi_pct"].iloc[0])
            y_values.append(score_pct)
            err_lo.append(score_pct - ci_lo_pct)
            err_hi.append(ci_hi_pct - score_pct)
        ax.bar(
            x_values,
            y_values,
            width=width,
            label=DATASET_LABELS.get(hue, hue),
            color=[
                bar_colors.get((item, hue), palette[hue])
                if bar_colors
                else palette[hue]
                for item in order
            ],
            edgecolor="none",
            linewidth=0,
            zorder=3,
        )
        ax.errorbar(
            x_values,
            y_values,
            yerr=np.asarray([err_lo, err_hi]),
            fmt="none",
            ecolor="#808080",
            elinewidth=1.1,
            capsize=4,
            zorder=4,
        )

    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Empty Submissions (%)")
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels(
        [tick_labels.get(item, item) if tick_labels else item for item in order],
        rotation=25,
        ha="right",
    )
    ax.set_ylim(0, 105)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.legend(frameon=True, title="")
    ax.grid(axis="y", color="#d8d8d8", linewidth=0.8, zorder=0)
    ax.grid(axis="x", visible=False)
    sns.despine(ax=ax)
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def build_fix_plot(
    df: pd.DataFrame,
    *,
    benchmark: str,
    out_dir: Path,
    bootstrap_samples: int,
    ci: float,
    seed: int,
) -> Path:
    fix_rows = df[(df["benchmark"] == benchmark) & (df["variant"] == "fix")].copy()
    summary = summarize_scores(
        fix_rows,
        group_cols=["agent", "model", "dataset"],
        bootstrap_samples=bootstrap_samples,
        ci=ci,
        seed=seed,
    )
    label_map = _unique_model_labels(summary)
    summary["model_label"] = summary.apply(
        lambda row: label_map[(row["agent"], row["model"])], axis=1
    )
    complete_models = (
        summary.groupby("model_label")["dataset"]
        .nunique()
        .loc[lambda counts: counts == len(PLOT_DATASETS)]
        .index
    )
    summary = summary[summary["model_label"].isin(complete_models)].copy()

    order = (
        summary.groupby("model_label", as_index=False)["score_pct"]
        .mean()
        .sort_values("score_pct", ascending=False)["model_label"]
        .tolist()
    )

    output_path = out_dir / "score_postpatches_fix_by_model.svg"
    plot_grouped_bars(
        summary,
        x_col="model_label",
        hue_col="dataset",
        order=order,
        title=None,
        xlabel=None,
        output_path=output_path,
        palette=DATASET_COLORS,
    )
    return output_path


def build_variant_plot(
    df: pd.DataFrame,
    *,
    benchmark: str,
    model: str,
    out_dir: Path,
    bootstrap_samples: int,
    ci: float,
    seed: int,
) -> Path:
    variants = list(VARIANT_LABELS)
    model_rows = df[
        (df["benchmark"] == benchmark)
        & (df["model"] == model)
        & (df["variant"].isin(variants))
    ].copy()
    summary = summarize_scores(
        model_rows,
        group_cols=["variant", "dataset"],
        bootstrap_samples=bootstrap_samples,
        ci=ci,
        seed=seed,
    )
    order = [variant for variant in variants if variant in summary["variant"].unique()]
    variant_shades = {
        "fix": lambda color: color,
        "edit": lambda color: adjust_lightness_saturation(
            color, delta_lightness=-0.08, saturation_scale=0.95
        ),
        "reproduce_and_fix": lambda color: adjust_lightness_saturation(
            color,
            saturation_scale=0.9,
            delta_lightness=-0.15,
        ),
        "reproduce_and_fix_or_abstain": lambda color: adjust_lightness_saturation(
            color,
            saturation_scale=0.8,
            delta_lightness=-0.25,
        ),
    }
    bar_colors = {
        (variant, dataset): variant_shades[variant](DATASET_COLORS[dataset])
        for variant in order
        for dataset in PLOT_DATASETS
        if dataset in summary["dataset"].unique()
    }
    output_path = out_dir / f"score_postpatches_{model}_variants.svg"
    plot_grouped_bars(
        summary,
        x_col="variant",
        hue_col="dataset",
        order=order,
        title=None,
        xlabel=None,
        output_path=output_path,
        palette=DATASET_COLORS,
        tick_labels=VARIANT_LABELS,
        bar_colors=bar_colors,
    )
    return output_path


def main(
    output_dir: str = "output",
    benchmark: str = "planbench",
    model: str = "gpt-5.4-mini-xhigh",
    out_dir: str = "figures/postpatches",
    bootstrap_samples: int = 10_000,
    ci: float = 0.95,
    seed: int = 0,
) -> None:
    df = load_rows(output_dir)
    output_path = Path(out_dir)

    fix_plot = build_fix_plot(
        df,
        benchmark=benchmark,
        out_dir=output_path,
        bootstrap_samples=bootstrap_samples,
        ci=ci,
        seed=seed,
    )
    print(f"Wrote {fix_plot}")
    if df[(df["benchmark"] == benchmark) & (df["model"] == model)].empty:
        return
    variant_plot = build_variant_plot(
        df,
        benchmark=benchmark,
        model=model,
        out_dir=output_path,
        bootstrap_samples=bootstrap_samples,
        ci=ci,
        seed=seed,
    )

    print(f"Wrote {variant_plot}")


if __name__ == "__main__":
    fire.Fire(main)
