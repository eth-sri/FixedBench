import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow.parquet as pq

from fixedbench.data import FIELDS, instance_ids, load_instance, swebench_rows
from fixedbench.workspace import export_patch, prepare


DATASET = Path(__file__).resolve().parents[1] / "dataset"


class DatasetTests(unittest.TestCase):
    def test_bundled_tables(self):
        for task, directory, size in (
            ("resolved", "data", 200),
            ("partial", "partial", 150),
        ):
            with self.subTest(task=task):
                table = pq.read_table(DATASET / directory)
                columns = ["sample_index", *FIELDS]
                if task == "partial":
                    columns.append("nano_patch")
                self.assertEqual(table.column_names, columns)
                self.assertEqual(table["sample_index"].to_pylist(), list(range(size)))
                self.assertEqual(table["instance_id"].to_pylist(), instance_ids(task))
                self.assertEqual(len(set(instance_ids(task))), size)
                for row in table.to_pylist():
                    self.assertTrue(row["problem_statement"].strip())
                    self.assertTrue(row["patch"].startswith("diff --git "))
                    if task == "partial":
                        self.assertTrue(row["nano_patch"].startswith("diff --git "))
                        self.assertNotEqual(row["patch"], row["nano_patch"])
                    for field in ("FAIL_TO_PASS", "PASS_TO_PASS"):
                        self.assertIsInstance(json.loads(row[field]), list)
                self.assertEqual(len(swebench_rows(DATASET, task)), size)

    def test_task_selection(self):
        common = set(instance_ids()) & set(instance_ids("partial"))
        self.assertEqual(len(common), 67)
        for item in common:
            resolved = load_instance(DATASET, item)
            partial = load_instance(DATASET, item, "partial")
            self.assertEqual(resolved["base_commit"], partial["base_commit"])
            self.assertNotIn("nano_patch", resolved)
            self.assertIn("nano_patch", partial)
        with self.assertRaisesRegex(ValueError, "partial"):
            load_instance(DATASET, "pallets__flask-5014", "partial")

    def test_partial_export_baselines(self):
        with TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            source.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", *args], cwd=source, text=True
                ).strip()

            git("init", "-q")
            (source / "value.py").write_text("x = 0\n")
            git("add", "value.py")
            git(
                "-c",
                "user.name=FixedBench",
                "-c",
                "user.email=fixedbench@localhost",
                "commit",
                "--no-gpg-sign",
                "-qm",
                "Base",
            )
            row = {
                "instance_id": "sample",
                "base_commit": git("rev-parse", "HEAD"),
                "problem_statement": "Set x to 2.",
                "nano_patch": "--- a/value.py\n+++ b/value.py\n@@ -1 +1 @@\n-x = 0\n+x = 1\n",
            }
            bundle = Path(temp) / "task"
            checkout = prepare(
                row,
                source,
                bundle,
                task="partial",
                scenario="best",
                variant="fix",
                partial_patch=None,
            )
            self.assertEqual((checkout / "value.py").read_text(), "x = 1\n")
            self.assertEqual(export_patch(bundle, for_resolution=False)[1], "")
            (checkout / "value.py").write_text("x = 2\n")
            self.assertIn(
                "-x = 1\n+x = 2", export_patch(bundle, for_resolution=False)[1]
            )
            self.assertIn(
                "-x = 0\n+x = 2", export_patch(bundle, for_resolution=True)[1]
            )
