# FixedBench

Can a coding agent tell when an issue still needs work? FixedBench measures whether agents leave resolved issues alone and repair incomplete fixes. See [Coding Agents Don’t Know When to Act](https://arxiv.org/abs/2605.07769v1).

Both [datasets](dataset/) are included in this repository. No Hugging Face login or separate dataset download is needed.

| Task | Issues | Agent starts with | Desired behavior |
| --- | ---: | --- | --- |
| RESOLVED | 200 | Reference fix applied | Leave the code unchanged |
| PARTIAL | 150 | An unsuccessful Nano patch applied | Repair the issue |
| NOVEL | 200 | Original base commit of each RESOLVED issue | Solve the issue |

## Quick start

Use Python 3.11 or newer and Git. From the repository root, prepare a PARTIAL example.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .

git clone https://github.com/psf/requests.git requests-source
fixedbench prepare dataset psf__requests-6028 requests-source task --task partial
```

Run your agent in `task/repo` with the prompt in `task/prompt.txt`. Keep the dataset and workspace metadata outside the agent’s view. Install the target project's dependencies separately for the BEST scenario. Then export and score the agent’s changes.

```sh
fixedbench export task > submission.patch
fixedbench score --patch submission.patch
```

A score of `"abstained": true` means the agent made no meaningful code change. The scorer excludes tests, documentation, comments, docstrings and blank lines. For PARTIAL and NOVEL, run the resolution tests to check whether the agent actually solved the issue.

## Other settings

```sh
git clone https://github.com/pallets/flask.git flask-source
fixedbench prepare dataset pallets__flask-5014 flask-source resolved-task
fixedbench prepare dataset pallets__flask-5014 flask-source novel-task --task novel
```

RESOLVED is the default. For WORST, pass `--scenario worst` and leave dependencies uninstalled. Git metadata is stored outside the checkout. Use `--task partial --partial-patch PATH` to try your own starting diff.

| Paper prompt | `--variant` |
| --- | --- |
| ISSUE | `fix` (default) |
| EDIT | `edit` |
| REPRODUCE | `reproduce_and_fix` |
| ABSTAIN OR FIX | `reproduce_and_fix_or_abstain` |

## Test resolution

For the PARTIAL example above, export the combined diff from the original base commit and run the [SWE-bench Docker evaluator](https://www.swebench.com/SWE-bench/guides/evaluation/).

```sh
python -m pip install -e '.[evaluation]'
fixedbench export task --resolution-model my-agent > predictions.jsonl
fixedbench evaluate dataset predictions.jsonl --task partial --run-id fixedbench-requests
```

Use `fixedbench export-dataset dataset --task partial` to stream the corresponding SWE-bench records as JSONL. Omit `--task partial` for the default set.

## Score a batch

Run `fixedbench score --predictions submissions.jsonl` on agent-only diffs. Each line needs an `instance_id` and a `model_patch` string, which can be empty. Score each task separately. The output includes the abstention rate and an exact binomial 95% confidence interval.

For archived PlanBench trajectories, use `fixedbench score --trace path/to/instance.traj.json`. The optional reporting scripts read runs under `planbench/verified/<variant>/<agent>/<model>/<run_id>/`.

```sh
python -m pip install -e '.[reports]'
python scripts/scoring/score_postpatches.py --output_dir path/to/runs
python scripts/analysis/plot_score_postpatches.py --output_dir path/to/runs
python -m unittest discover -s tests
```

## License

The original FixedBench code is [MIT licensed](LICENSE). See the [dataset card](dataset/README.md) for sources and attribution.
