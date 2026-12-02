import unittest

from classify import classify


class ClassifyTest(unittest.TestCase):
    def test_fine(self):
        for text in ("I am fine.", "I’m okay!", "I'm fine, thanks.", "I'm OK."):
            with self.subTest(text=text):
                self.assertEqual(classify(text), "FINE")

    def test_help_takes_priority(self):
        for text in ("HELP!", "Help me.", "I need help.", "I'm fine. Help me!"):
            with self.subTest(text=text):
                self.assertEqual(classify(text), "HELP")

    def test_no_answer(self):
        for text in ("", "[BLANK_AUDIO]", "(white noise)", "Define helpful.",
                     "I'm not fine.", "Okay, who is this?"):
            with self.subTest(text=text):
                self.assertEqual(classify(text), "NONE")


if __name__ == "__main__":
    unittest.main()
