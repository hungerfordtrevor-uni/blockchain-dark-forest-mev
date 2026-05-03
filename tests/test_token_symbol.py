import unittest
from unittest.mock import MagicMock, patch

from src.scraper.scraper import (
    cache_token_symbol,
)
from src.tokens import (
    ERC20_DECIMALS_ABI,
    ERC20_SYMBOL_ABI,
    get_token_decimals,
    get_token_symbol,
)


class TestTokenSymbol(unittest.TestCase):
    def test_returns_symbol_from_erc20_contract(self):
        token_address = "0x0000000000000000000000000000000000000001"
        checksum_address = "0x0000000000000000000000000000000000000001"

        token_contract = MagicMock()
        token_contract.functions.symbol.return_value.call.return_value = "WETH"

        w3 = MagicMock()
        w3.to_checksum_address.return_value = checksum_address
        w3.eth.contract.return_value = token_contract

        symbol = get_token_symbol(w3, token_address)

        self.assertEqual(symbol, "WETH")
        w3.to_checksum_address.assert_called_once_with(token_address)
        w3.eth.contract.assert_called_once_with(
            address=checksum_address,
            abi=ERC20_SYMBOL_ABI,
        )

    def test_strips_symbol_whitespace(self):
        token_contract = MagicMock()
        token_contract.functions.symbol.return_value.call.return_value = "  USDC  "

        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.return_value = token_contract

        self.assertEqual(
            get_token_symbol(w3, "0x0000000000000000000000000000000000000001"),
            "USDC",
        )

    def test_returns_none_when_contract_call_fails(self):
        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.side_effect = Exception("contract lookup failed")

        self.assertIsNone(
            get_token_symbol(w3, "0x0000000000000000000000000000000000000001")
        )

    def test_returns_none_for_empty_symbol(self):
        token_contract = MagicMock()
        token_contract.functions.symbol.return_value.call.return_value = "   "

        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.return_value = token_contract

        self.assertIsNone(
            get_token_symbol(w3, "0x0000000000000000000000000000000000000001")
        )

    def test_returns_none_for_non_string_symbol(self):
        token_contract = MagicMock()
        token_contract.functions.symbol.return_value.call.return_value = b"WETH"

        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.return_value = token_contract

        self.assertIsNone(
            get_token_symbol(w3, "0x0000000000000000000000000000000000000001")
        )

    def test_returns_decimals_from_erc20_contract(self):
        token_address = "0x0000000000000000000000000000000000000001"
        checksum_address = "0x0000000000000000000000000000000000000001"

        token_contract = MagicMock()
        token_contract.functions.decimals.return_value.call.return_value = 18

        w3 = MagicMock()
        w3.to_checksum_address.return_value = checksum_address
        w3.eth.contract.return_value = token_contract

        decimals = get_token_decimals(w3, token_address)

        self.assertEqual(decimals, 18)
        w3.to_checksum_address.assert_called_once_with(token_address)
        w3.eth.contract.assert_called_once_with(
            address=checksum_address,
            abi=ERC20_DECIMALS_ABI,
        )

    def test_returns_none_when_decimals_call_fails(self):
        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.side_effect = Exception("contract lookup failed")

        self.assertIsNone(
            get_token_decimals(w3, "0x0000000000000000000000000000000000000001")
        )

    def test_returns_none_for_invalid_decimals(self):
        token_contract = MagicMock()
        token_contract.functions.decimals.return_value.call.return_value = "18"

        w3 = MagicMock()
        w3.to_checksum_address.return_value = "0x0000000000000000000000000000000000000001"
        w3.eth.contract.return_value = token_contract

        self.assertIsNone(
            get_token_decimals(w3, "0x0000000000000000000000000000000000000001")
        )

    def test_cache_token_symbol_inserts_resolved_symbol(self):
        token_address = "0x0000000000000000000000000000000000000001"
        w3 = MagicMock()
        conn = MagicMock()

        with (
            patch("src.scraper.scraper.get_token_symbol", return_value="DAI"),
            patch("src.scraper.scraper.get_token_decimals", return_value=18),
        ):
            symbol = cache_token_symbol(w3, conn, token_address)

        self.assertEqual(symbol, "DAI")
        conn.insert_token.assert_called_once_with(token_address, "DAI", 18, 0)

    def test_cache_token_symbol_uses_zero_when_decimals_missing(self):
        token_address = "0x0000000000000000000000000000000000000001"
        w3 = MagicMock()
        conn = MagicMock()

        with (
            patch("src.scraper.scraper.get_token_symbol", return_value="DAI"),
            patch("src.scraper.scraper.get_token_decimals", return_value=None),
        ):
            symbol = cache_token_symbol(w3, conn, token_address)

        self.assertEqual(symbol, "DAI")
        conn.insert_token.assert_called_once_with(token_address, "DAI", 0, 0)

    def test_cache_token_symbol_skips_insert_when_symbol_missing(self):
        token_address = "0x0000000000000000000000000000000000000001"
        w3 = MagicMock()
        conn = MagicMock()

        with patch("src.scraper.scraper.get_token_symbol", return_value=None):
            symbol = cache_token_symbol(w3, conn, token_address)

        self.assertIsNone(symbol)
        conn.insert_token.assert_not_called()


if __name__ == "__main__":
    unittest.main()
