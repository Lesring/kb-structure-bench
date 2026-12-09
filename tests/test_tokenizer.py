import unittest
from pathlib import Path

from kbbench.tokenizer import TOKENIZER_ZIP_SHA256, OfficialTokenizer, default_tokenizer_dir

DIR = default_tokenizer_dir(Path(__file__).resolve().parents[1] / "data" / "tokenizers")


@unittest.skipUnless((DIR / "tokenizer.json").is_file(), "official tokenizer zip is not installed")
class OfficialTokenizerTest(unittest.TestCase):
    def test_hello_and_no_bos(self):
        tok = OfficialTokenizer(DIR)
        self.assertEqual(tok.count("Hello!"), 2)
        self.assertEqual(TOKENIZER_ZIP_SHA256, "e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495")
        longer = tok.count("Hello!")
        prefix = tok.truncate("Hello! world", 2)
        self.assertLessEqual(tok.count(prefix), 2)
        self.assertEqual(longer, 2)


if __name__ == "__main__":
    unittest.main()
