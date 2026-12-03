"""Check the guide fields without making network requests."""

from unittest import TestCase, main
from unittest.mock import patch

import check


class GuideTest(TestCase):
    def test_both_guides_link_to_repository_files(self):
        readme = (check.ROOT / "README.md").read_text(encoding="utf-8")
        draft = (check.FOLDER / "DRAFT.md").read_text(encoding="utf-8")
        with patch.object(check, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.status = 200
            for name in ("Codelab", "Video guide"):
                with self.subTest(name=name):
                    before, body = draft.split(f"## {name}\n", 1)
                    field, *rest = body.split("\n## ", 1)
                    remainder = "\n## " + rest[0] if rest else ""
                    self.assertTrue(any(check.local_file(target) for _, target in check.LINK.findall(field)))
                    self.assertIn(f"{name}: link to a file in this repository",
                                  check.check(before + f"## {name}\n\npending\n" + remainder, readme))
            self.assertEqual(check.check(draft, readme), [])


if __name__ == "__main__":
    main()
