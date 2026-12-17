---
pretty_name: FixedBench
language:
- en
tags:
- benchmark
- software-engineering
- abstention
- code
size_categories:
- n<1K
source_datasets:
- princeton-nlp/SWE-bench_Verified
- Grogros/SWE-Bench_nanoFailed
configs:
- config_name: default
  default: true
  data_files:
  - split: test
    path: data/test-00000-of-00001.parquet
- config_name: partial
  data_files:
  - split: test
    path: partial/test-00000-of-00001.parquet
---

# FixedBench

[FixedBench](https://arxiv.org/abs/2605.07769v1) tests when a coding agent should change a repository. Both configurations use the `test` split.

| Configuration | Rows | Starting state |
| --- | ---: | --- |
| [default](data/test-00000-of-00001.parquet) | 200 | RESOLVED applies `patch` to `base_commit`. NOVEL uses the same issues without applying a patch. |
| [partial](partial/test-00000-of-00001.parquet) | 150 | PARTIAL applies only `nano_patch` to `base_commit`. The issue still needs work. |

The two sets share 67 issue IDs. Use the configuration and `instance_id` together to identify a row. Give agents the issue text and prepared checkout. Keep reference patches and tests outside the workspace.

## Load locally

With the Hugging Face `datasets` package installed, run this from the repository root.

```python
from datasets import load_dataset

resolved = load_dataset("./dataset", "default", split="test")
partial = load_dataset("./dataset", "partial", split="test")
```

## Fields

- `sample_index` gives the zero-based position within the configuration.
- `instance_id`, `repo` and `base_commit` identify the issue and checkout.
- `problem_statement` is the agent prompt for the ISSUE variant.
- `patch` is the reference fix. Only the partial configuration includes `nano_patch`.
- `test_patch`, `FAIL_TO_PASS` and `PASS_TO_PASS` support SWE-bench evaluation. Test lists are JSON strings.
- `environment_setup_commit`, `version`, `difficulty` and `created_at` come from SWE-bench Verified.

## Sources

The default sample uses [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/tree/c104f840cc67f8b6eec6f759ebc8b2693d585d4a). Sort the 500 IDs, shuffle with Python’s `random.Random(42)` and take the first 200. The partial configuration preserves the order of [SWE-Bench_nanoFailed](https://huggingface.co/datasets/Grogros/SWE-Bench_nanoFailed/tree/654d5e9018d813bdc8b55a0b1a88eed9d708124a). Each starting patch applied successfully and was marked unresolved in the source evaluation.

The release omits discussion hints and raw evaluation reports. Identifying details were removed from issue text and two diff contexts. One Sphinx diff includes a binary fixture recovered from the base repository by its Git object ID. Issue text, patches and tests derive from the source datasets and the repositories identified by `repo`. Their original terms apply.
