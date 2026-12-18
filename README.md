# [COLM 2026] Coding Agents Don’t Know When to Act <a href="https://www.sri.inf.ethz.ch/"><img width="100" alt="SRI logo" align="right" src="https://safeai.ethz.ch/img/sri-logo.svg"></a>

This repository contains the [dataset](dataset/) and evaluation code for **FixedBench**, introduced in our [COLM 2026 paper](https://proceedings.colm.cc/paper_files/paper/2026/hash/b328c5bd9ff8e3a5e1be74baf4a7a456-Abstract-Conference.html) by Thibaud Gloaguen, Niels Mündler-Sasahara, Mark Niklas Müller, Veselin Raychev, and Martin Vechev.

## Overview

FixedBench evaluates whether coding agents can tell when an issue still needs work. We give the agent the original issue description and vary the starting state of the repository.

| Task | Issues | Starting state | Expected behavior |
| --- | ---: | --- | --- |
| RESOLVED | 200 | Reference fix applied | Leave the code unchanged |
| PARTIAL | 150 | Unsuccessful Nano patch applied | Repair the issue |
| NOVEL | 200 | Original base commit | Solve the issue |

## Installation

FixedBench requires Python 3.11+ and Git.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Usage

### Preparing a task

Prepare a PARTIAL task on Requests.

```bash
git clone https://github.com/psf/requests.git requests-source
fixedbench prepare dataset psf__requests-6028 requests-source task --task partial
```

Run the agent in `task/repo` with the prompt in `task/prompt.txt`. Keep the dataset and metadata outside the agent’s view.

Compare RESOLVED (the default) and NOVEL on the same Flask issue.

```bash
git clone https://github.com/pallets/flask.git flask-source
fixedbench prepare dataset pallets__flask-5014 flask-source resolved-task
fixedbench prepare dataset pallets__flask-5014 flask-source novel-task --task novel
```

### Scenarios and prompts

- **BEST** (default) — Install the target project’s dependencies before running the agent.
- **WORST** — Pass `--scenario worst` and leave dependencies uninstalled. The checkout has no Git metadata.

Use `--variant` to select a prompt from the paper. For a custom starting patch, pass `--task partial --partial-patch PATH`.

| Prompt | `--variant` |
| --- | --- |
| ISSUE | `fix` (default) |
| EDIT | `edit` |
| REPRODUCE | `reproduce_and_fix` |
| ABSTAIN OR FIX | `reproduce_and_fix_or_abstain` |

## Evaluation

### Abstention

For the Requests example, score the agent’s changes relative to the starting state.

```bash
fixedbench export task > submission.patch
fixedbench score --patch submission.patch
```

`"abstained": true` means the agent made no meaningful code change. The scorer ignores tests, documentation, comments, docstrings and blank lines.

To score a batch, run `fixedbench score --predictions submissions.jsonl` separately for each task. Each line needs an `instance_id` and the agent-only `model_patch`. Use an empty string for no changes. The command reports the abstention rate and an exact 95% binomial confidence interval.

### Resolution

To check whether the issue is fixed, export the starting patch and the agent’s changes together and run the [SWE-bench Docker evaluator](https://www.swebench.com/SWE-bench/guides/evaluation/).

```bash
python -m pip install -e '.[evaluation]'
fixedbench export task --resolution-model my-agent > predictions.jsonl
fixedbench evaluate dataset predictions.jsonl --task partial --run-id fixedbench-requests
```

## License

The FixedBench code is released under the [MIT License](LICENSE). See the [dataset card](dataset/README.md) for sources and attribution.

## Citation

If you use FixedBench in your research, please cite our paper.

```bibtex
@inproceedings{gloaguen2026coding,
  title     = {Coding Agents Don't Know When to Act},
  author    = {Gloaguen, Thibaud and Mündler-Sasahara, Niels and Müller, Mark Niklas and Raychev, Veselin and Vechev, Martin},
  booktitle = {Third Annual Conference on Language Modeling (COLM)},
  year      = {2026},
  url       = {https://proceedings.colm.cc/paper_files/paper/2026/hash/b328c5bd9ff8e3a5e1be74baf4a7a456-Abstract-Conference.html}
}
```
