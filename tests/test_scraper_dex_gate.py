import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from eth_abi.abi import encode

from src.dexConfig import DEX_CONFIG
import src.scraper.scraper as scraper
from src.scraper.scraper import fetch_and_store_swaps_for_block
from src.transformers.uniswap_v3 import Q96


class Topic:
    def __init__(self, value: str):
        self.value = value

    def hex(self):
        return self.value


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

    def test_inserts_decoded_uniswap_v3_swap_for_existing_pool(self):
        config_path = self.write_config(
            "allowed-dexes:\n"
            "  - uniswap\n"
        )

        tx_hash = MagicMock()
        tx_hash.hex.return_value = "0xtx"

        pool_contract = MagicMock()
        pool_contract.functions.token0.return_value.call.return_value = "0x0000000000000000000000000000000000000002"
        pool_contract.functions.token1.return_value.call.return_value = "0x0000000000000000000000000000000000000003"
        pool_contract.functions.fee.return_value.call.return_value = 500

        w3 = MagicMock()
        w3.eth.chain_id = 1
        w3.to_checksum_address.side_effect = lambda address: address
        w3.eth.contract.return_value = pool_contract
        w3.eth.get_transaction_receipt.return_value = {
            "logs": [
                {
                    "address": "0x0000000000000000000000000000000000000001",
                    "topics": [
                        Topic(DEX_CONFIG["uniswap_v3"]["Keccak"]),
                        Topic("0x" + "0" * 24 + "0000000000000000000000000000000000000004"),
                        Topic("0x" + "0" * 24 + "0000000000000000000000000000000000000005"),
                    ],
                    "data": encode(
                        ['int256', 'int256', 'uint160', 'uint128', 'int24'],
                        [100, -90, Q96, 2, 3],
                    ),
                }
            ],
            "transactionHash": tx_hash,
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

        with (
            patch("src.scraper.scraper.cache_token_symbol"),
            patch("src.transformers.uniswap_v3.get_token_decimals", return_value=0),
        ):
            swaps_found = fetch_and_store_swaps_for_block(w3, conn, 12345, config_path)

        self.assertEqual(swaps_found, 1)
        conn.insert_swap.assert_called_once_with(
            tx_hash="0xtx",
            pair_address="0x0000000000000000000000000000000000000001",
            sender="0x0000000000000000000000000000000000000004",
            to_address="0x0000000000000000000000000000000000000005",
            token0="0x0000000000000000000000000000000000000002",
            token1="0x0000000000000000000000000000000000000003",
            token_in="0x0000000000000000000000000000000000000002",
            token_out="0x0000000000000000000000000000000000000003",
            amount_in="100",
            amount_out="90",
            fee_tier="500",
            protocol="uniswap_v3",
            direction="right",
            price_token1_per_token0="1",
            price_token0_per_token1="1",
        )


if __name__ == "__main__":
    unittest.main()
