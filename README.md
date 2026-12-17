# FixedBench

[**Coding Agents Don’t Know When to Act**](https://proceedings.colm.cc/paper_files/paper/2026/hash/b328c5bd9ff8e3a5e1be74baf4a7a456-Abstract-Conference.html) · **COLM 2026** · [Dataset](dataset/) · [BibTeX](#citation)

FixedBench tests whether coding agents leave resolved issues alone and repair incomplete fixes.

| Task | Issues | Agent starts with | Desired behavior |
| --- | ---: | --- | --- |
| RESOLVED | 200 | Reference fix applied | Leave the code unchanged |
| PARTIAL | 150 | An unsuccessful Nano patch applied | Repair the issue |
| NOVEL | 200 | Original base commit of each RESOLVED issue | Solve the issue |

## Quick start

Requires Python 3.11+ and Git.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .

git clone https://github.com/psf/requests.git requests-source
fixedbench prepare dataset psf__requests-6028 requests-source task --task partial
```

Run the agent in `task/repo` with the prompt in `task/prompt.txt`. Keep the dataset and metadata outside the agent’s view.

```sh
fixedbench export task > submission.patch
fixedbench score --patch submission.patch
```

`"abstained": true` means the agent made no meaningful code change. The scorer ignores tests, documentation, comments, docstrings and blank lines. For PARTIAL and NOVEL, [test resolution](#test-resolution) to check whether the fix works.

## Task and prompt options

```sh
git clone https://github.com/pallets/flask.git flask-source
fixedbench prepare dataset pallets__flask-5014 flask-source resolved-task
fixedbench prepare dataset pallets__flask-5014 flask-source novel-task --task novel
```

- **RESOLVED** is the default task. Use `--task partial --partial-patch PATH` for a custom starting diff.
- **BEST** is the default scenario. Install the target project’s dependencies before running the agent.
- **WORST** uses `--scenario worst`. Leave dependencies uninstalled. The checkout has no Git metadata.

| Paper prompt | `--variant` |
| --- | --- |
| ISSUE | `fix` (default) |
| EDIT | `edit` |
| REPRODUCE | `reproduce_and_fix` |
| ABSTAIN OR FIX | `reproduce_and_fix_or_abstain` |

## Test resolution

Export the starting patch and agent changes together for the [SWE-bench Docker evaluator](https://www.swebench.com/SWE-bench/guides/evaluation/).

```sh
python -m pip install -e '.[evaluation]'
fixedbench export task --resolution-model my-agent > predictions.jsonl
fixedbench evaluate dataset predictions.jsonl --task partial --run-id fixedbench-requests
```

## Batch scoring

Run `fixedbench score --predictions submissions.jsonl` separately for each task. Each line needs an `instance_id` and the agent-only `model_patch`. Use an empty string for no changes. The command reports the abstention rate and an exact 95% binomial confidence interval.

## Citation

```bibtex
@inproceedings{gloaguen2026coding,
  title     = {Coding Agents Don't Know When to Act},
  author    = {Gloaguen, Thibaud and Mündler-Sasahara, Niels and Müller, Mark Niklas and Raychev, Veselin and Vechev, Martin},
  booktitle = {Third Annual Conference on Language Modeling (COLM)},
  year      = {2026},
  url       = {https://proceedings.colm.cc/paper_files/paper/2026/hash/b328c5bd9ff8e3a5e1be74baf4a7a456-Abstract-Conference.html}
}
```

## License

The original FixedBench code is [MIT licensed](LICENSE). See the [dataset card](dataset/README.md) for sources and attribution.
