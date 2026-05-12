import tempfile
import unittest
from pathlib import Path

from src.parsers.config_parsers import is_dex_allowed, normalize_dex_name


class TestIsDexAllowed(unittest.TestCase):
    def write_config(self, contents: str) -> str:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        config_path = Path(temp_dir.name) / "config.yaml"
        config_path.write_text(contents, encoding="utf-8")
        return str(config_path)

    def test_returns_true_for_allowed_dex(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
            "  - sushiswap\n"
        )

        self.assertTrue(is_dex_allowed("uniswap", config_path))

    def test_returns_false_for_disallowed_dex(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        self.assertFalse(is_dex_allowed("balancer", config_path))

    def test_returns_false_when_allowlist_missing(self):
        config_path = self.write_config("credentials: []\n")

        self.assertFalse(is_dex_allowed("uniswap", config_path))

    def test_returns_false_for_invalid_allowlist_shape(self):
        config_path = self.write_config("allowed-dexes: uniswap\n")

        self.assertFalse(is_dex_allowed("uniswap", config_path))

    def test_matches_case_insensitively(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - UniSwap\n"
        )

        self.assertTrue(is_dex_allowed("uniswap", config_path))

    def test_matches_uniswap_aliases(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        self.assertTrue(is_dex_allowed("Uniswap V2", config_path))
        self.assertTrue(is_dex_allowed("uniswapv2", config_path))
        self.assertTrue(is_dex_allowed("uniswap_v2", config_path))
        self.assertTrue(is_dex_allowed("uniswap_v3", config_path))

    def test_normalize_dex_name_collapses_aliases(self):
        self.assertEqual(normalize_dex_name("  UniSwap   V2 "), "uniswap")
        self.assertEqual(normalize_dex_name("sushi"), "sushiswap")


if __name__ == "__main__":
    unittest.main()
