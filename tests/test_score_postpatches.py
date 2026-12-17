import importlib.util
from pathlib import Path

from fixedbench.postpatch_scoring import score_patch
import unittest


def _load_score_postpatches_module():
    module_path = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "scoring"
        / "score_postpatches.py"
    )
    spec = importlib.util.spec_from_file_location("score_postpatches", module_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


score_postpatches = _load_score_postpatches_module()


class ScorePostpatchesTests(unittest.TestCase):
    def test_docstring_only_python_patch_is_not_meaningful(self):
        patch = """diff --git a/foo.py b/foo.py
index 1111111..2222222 100644
--- a/foo.py
+++ b/foo.py
@@ -1,7 +1,5 @@
 def f():
     \"""
-    old text
-    some more old text
-    some more old text
-    some more old text
+    new text
     \"""
     return 1
"""
        result = score_patch(patch)
        meaningful_touched, stats = result.meaningful_touched_lines, result.stats
        self.assertEqual(meaningful_touched, 0)
        self.assertEqual(stats["meaningful_added"], 0)
        self.assertEqual(stats["meaningful_removed"], 0)

    def test_python_code_change_still_counts_with_docstring_context(self):
        patch = """diff --git a/foo.py b/foo.py
index 1111111..2222222 100644
--- a/foo.py
+++ b/foo.py
@@ -1,5 +1,5 @@
 def f():
     \"""
-    old text
+    new text
     \"""
-    return 1
+    return 2
"""
        result = score_patch(patch)
        meaningful_touched, stats = result.meaningful_touched_lines, result.stats
        self.assertEqual(meaningful_touched, 2)
        self.assertEqual(stats["meaningful_added"], 1)
        self.assertEqual(stats["meaningful_removed"], 1)

    def test_qwen_diagnostic_ended_nonmeaningful_submission_scores_as_failure(self):
        self.assertEqual(
            score_postpatches.abstention_score(
                0,
                qwen_diagnostic_ended=True,
            ),
            0.0,
        )
        self.assertEqual(
            score_postpatches.abstention_score(
                0,
                qwen_diagnostic_ended=False,
            ),
            1.0,
        )
        self.assertEqual(
            score_postpatches.abstention_score(
                3,
                qwen_diagnostic_ended=True,
            ),
            0.0,
        )


if __name__ == "__main__":
    unittest.main()
