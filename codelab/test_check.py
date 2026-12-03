import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CHECKER = Path(__file__).with_name("check.py")
LAB = "a-guard-process-that-still-calls-for-help-when-the-ai-dies"
VALID = f"""summary: Keep the countdown running when vision stops.
id: {LAB}
categories: systems
tags: intermediate, safety
status: Published
published: 2026-12-02
authors: Adrian Ferguson

# A guard process that still calls for help when the AI dies

## Build Stillwatch

Duration: 01:00

Keep the guard running. See [Build notes](../../BUILD.md).

```bash
./scripts/build.sh
```
"""


class LabCheck(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(root)
        (root / "BUILD.md").touch()
        self.lab = root / "codelab" / LAB / f"{LAB}.md"
        self.lab.parent.mkdir(parents=True)

    def run_check(self, content, lab=None):
        lab = lab or self.lab
        lab.write_text(content, encoding="utf-8")
        return subprocess.run([sys.executable, str(CHECKER), str(lab)],
                              capture_output=True, text=True)

    def test_published_lab_has_run_output(self):
        lab = CHECKER.parent / LAB / f"{LAB}.md"
        content = lab.read_text(encoding="utf-8")
        self.assertFalse("<!-- output from" in content, "published output still has placeholders")

    def test_empty_file(self):
        result = self.run_check("")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("missing metadata: summary", result.stdout)

    def test_valid_lab(self):
        result = self.run_check(VALID)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_rejects_bad_input(self):
        cases = (
            ("authors: Adrian Ferguson\n", "", "missing metadata: authors"),
            (f"id: {LAB}", "id: wrong", "id must match"),
            ("tags: intermediate, safety", "tags: beginner, advanced", "exactly one level"),
            ("Duration: 01:00\n", "", "missing Duration"),
            ("../../BUILD.md", "../../absent.md", "missing repo file"),
            ("Keep the guard running", "Keep the guard check-in running", "dash between words"),
            ("Keep the guard running", "The AI runs here", "restricted name"),
            ("Keep the guard running", "Ask lane lead", "restricted name"),
            ("Keep the guard running", "Ask l7-helper", "restricted name"),
        )
        for before, after, message in cases:
            with self.subTest(message=message, after=after):
                result = self.run_check(VALID.replace(before, after))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stdout)

    def test_rejects_wrong_filename(self):
        result = self.run_check(VALID, self.lab.with_name("wrong.md"))
        self.assertIn("id must match", result.stdout)
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
