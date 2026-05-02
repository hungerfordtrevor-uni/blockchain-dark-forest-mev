import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from src.dexConfig import DEX_CONFIG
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


if __name__ == "__main__":
    unittest.main()
