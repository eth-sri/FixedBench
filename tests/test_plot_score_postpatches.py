import importlib.util
from pathlib import Path
import tempfile
import unittest


def _load_plot_score_postpatches_module():
    module_path = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "analysis"
        / "plot_score_postpatches.py"
    )
    spec = importlib.util.spec_from_file_location("plot_score_postpatches", module_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plot_score_postpatches = _load_plot_score_postpatches_module()


class PlotScorePostpatchesTests(unittest.TestCase):
    def test_load_rows_filters_unrelated_datasets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            unrelated_run = (
                root
                / "planbench"
                / "agentbench"
                / "fix"
                / "codex"
                / "gpt-5.4-mini"
                / "run_2"
            )
            fixed_run = (
                root / "planbench" / "verified" / "fix" / "codex" / "gpt-5.4" / "run_2"
            )
            unrelated_run.mkdir(parents=True)
            fixed_run.mkdir(parents=True)

            header = (
                "# version=8 traj_count=0 traj_bytes=0 max_traj_size_bytes=0 "
                "columns=instance_id meaningful_touched qwen_diagnostic_ended\n"
            )
            (unrelated_run / "score_postpatches.tsv").write_text(
                header + "keep_a\t0\t0\n" + "keep_b\t1\t0\n"
            )
            (fixed_run / "score_postpatches.tsv").write_text(
                header + "keep_a\t0\t0\n" + "keep_b\t1\t0\n" + "drop_c\t0\t0\n"
            )

            rows = plot_score_postpatches.load_rows(str(root))
            self.assertEqual(set(rows["instance_id"]), {"keep_a", "keep_b", "drop_c"})
            self.assertEqual(set(rows["dataset"]), {"verified"})
            self.assertEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main()
