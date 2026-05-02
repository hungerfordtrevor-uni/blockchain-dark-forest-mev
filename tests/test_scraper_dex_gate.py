import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.dexConfig import DEX_CONFIG
import src.scraper.scraper as scraper
from src.scraper.scraper import fetch_and_store_swaps_for_block


class TestScraperDexGate(unittest.TestCase):
    def write_config(self, contents: str) -> str:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        config_path = Path(temp_dir.name) / "config.yaml"
        config_path.write_text(contents, encoding="utf-8")
        return str(config_path)

    def test_skips_swap_processing_when_uniswap_v2_not_allowed(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - sushiswap\n"
        )

        w3 = MagicMock()
        conn = MagicMock()

        swaps_found = fetch_and_store_swaps_for_block(w3, conn, 12345, config_path)

        self.assertEqual(swaps_found, 0)
        conn.get_transactions_for_block.assert_not_called()
        w3.eth.get_transaction_receipt.assert_not_called()

    def test_skips_factory_lookup_when_protocol_has_no_factories_for_chain(self):
        scraper._unsupported_chain_warnings.clear()
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        topic = MagicMock()
        topic.hex.return_value = DEX_CONFIG["uniswap_v2"]["Keccak"]

        w3 = MagicMock()
        w3.eth.chain_id = 11155111
        w3.eth.get_transaction_receipt.return_value = {
            "logs": [
                {
                    "address": "0x0000000000000000000000000000000000000001",
                    "topics": [topic, MagicMock(), MagicMock()],
                }
            ],
            "transactionHash": MagicMock(),
        }

        conn = MagicMock()
        conn.get_transactions_for_block.return_value = ["0xabc"]
        conn.get_pool.return_value = {
            "exists": False,
            "pool_address": "",
            "protocol": "",
            "fee_tier": "",
        }

        swaps_found = fetch_and_store_swaps_for_block(w3, conn, 12345, config_path)

        self.assertEqual(swaps_found, 0)
        w3.eth.contract.assert_not_called()
        conn.insert_pool.assert_not_called()
        conn.insert_swap.assert_not_called()

    def test_only_prints_missing_chain_warning_once(self):
        scraper._unsupported_chain_warnings.clear()
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        topic = MagicMock()
        topic.hex.return_value = DEX_CONFIG["uniswap_v2"]["Keccak"]

        w3 = MagicMock()
        w3.eth.chain_id = 11155111
        w3.eth.get_transaction_receipt.return_value = {
            "logs": [
                {
                    "address": "0x0000000000000000000000000000000000000001",
                    "topics": [topic, MagicMock(), MagicMock()],
                }
            ],
            "transactionHash": MagicMock(),
        }

        conn = MagicMock()
        conn.get_transactions_for_block.return_value = ["0xabc"]
        conn.get_pool.return_value = {
            "exists": False,
            "pool_address": "",
            "protocol": "",
            "fee_tier": "",
        }

        with patch("builtins.print") as mock_print:
            fetch_and_store_swaps_for_block(w3, conn, 12345, config_path)
            fetch_and_store_swaps_for_block(w3, conn, 12346, config_path)

        mock_print.assert_called_once_with(
            "[!] Skipping uniswap_v2 on chain 11155111: no factories configured for this chain."
        )

    def test_caches_symbols_for_existing_pool_tokens(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        w3 = MagicMock()
        w3.eth.chain_id = 1
        w3.eth.get_transaction_receipt.return_value = {
            "logs": [
                {
                    "address": "0x0000000000000000000000000000000000000001",
                    "topics": [MagicMock(), MagicMock(), MagicMock()],
                }
            ],
            "transactionHash": MagicMock(),
        }

        conn = MagicMock()
        conn.get_transactions_for_block.return_value = ["0xabc"]
        conn.get_pool.return_value = {
            "exists": True,
            "pool_address": "0x0000000000000000000000000000000000000001",
            "protocol": "uniswap_v3",
            "token0": "0x0000000000000000000000000000000000000002",
            "token1": "0x0000000000000000000000000000000000000003",
            "fee_tier": "500",
        }

        with patch("src.scraper.scraper.cache_token_symbol") as mock_cache:
            with patch.dict(
                "src.scraper.scraper.DEX_CONFIG",
                {"uniswap_v3": {**DEX_CONFIG["uniswap_v3"], "Parser": MagicMock(return_value=None)}},
            ):
                swaps_found = fetch_and_store_swaps_for_block(w3, conn, 12345, config_path)

        self.assertEqual(swaps_found, 0)
        mock_cache.assert_any_call(w3, conn, "0x0000000000000000000000000000000000000002")
        mock_cache.assert_any_call(w3, conn, "0x0000000000000000000000000000000000000003")
        self.assertEqual(mock_cache.call_count, 2)


if __name__ == "__main__":
    unittest.main()
