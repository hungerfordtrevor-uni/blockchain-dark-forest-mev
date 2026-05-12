import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from eth_abi.abi import encode

from src.transformers.uniswap_v3 import Q96, sqrt_price_x96_to_price, uniswap_v3


class Topic:
    def __init__(self, value: str):
        self.value = value

    def hex(self):
        return self.value


class TestUniswapV3Parser(unittest.TestCase):
    def make_w3(self):
        pool_contract = MagicMock()
        pool_contract.functions.token0.return_value.call.return_value = "0x0000000000000000000000000000000000000001"
        pool_contract.functions.token1.return_value.call.return_value = "0x0000000000000000000000000000000000000002"
        pool_contract.functions.fee.return_value.call.return_value = 500

        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda address: address
        w3.eth.contract.return_value = pool_contract
        return w3

    def make_log(self, amount0: int, amount1: int, sqrt_price_x96: int = 1):
        return {
            "address": "0x0000000000000000000000000000000000000003",
            "topics": [
                Topic("0xswap"),
                Topic("0x" + "0" * 24 + "0000000000000000000000000000000000000004"),
                Topic("0x" + "0" * 24 + "0000000000000000000000000000000000000005"),
            ],
            "data": encode(
                ['int256', 'int256', 'uint160', 'uint128', 'int24'],
                [amount0, amount1, sqrt_price_x96, 2, 3],
            ),
        }

    def test_parses_token0_in_swap(self):
        with patch("src.transformers.uniswap_v3.get_token_decimals", return_value=0):
            swap = uniswap_v3(self.make_log(100, -90), "0xtx", self.make_w3(), [])

        self.assertIsNotNone(swap)
        self.assertEqual(swap["amount_in"], "100")
        self.assertEqual(swap["amount_out"], "90")
        self.assertEqual(swap["token_in"], "0x0000000000000000000000000000000000000001")
        self.assertEqual(swap["token_out"], "0x0000000000000000000000000000000000000002")
        self.assertEqual(swap["fee_tier"], "500")
        self.assertEqual(swap["protocol"], "uniswap_v3")
        self.assertEqual(swap["direction"], "right")

    def test_parses_token1_in_swap(self):
        with patch("src.transformers.uniswap_v3.get_token_decimals", return_value=0):
            swap = uniswap_v3(self.make_log(-90, 100), "0xtx", self.make_w3(), [])

        self.assertIsNotNone(swap)
        self.assertEqual(swap["amount_in"], "100")
        self.assertEqual(swap["amount_out"], "90")
        self.assertEqual(swap["token_in"], "0x0000000000000000000000000000000000000002")
        self.assertEqual(swap["token_out"], "0x0000000000000000000000000000000000000001")
        self.assertEqual(swap["direction"], "left")

    def test_returns_none_for_invalid_amount_direction(self):
        swap = uniswap_v3(self.make_log(100, 90), "0xtx", self.make_w3(), [])

        self.assertIsNone(swap)

    def test_returns_none_when_pool_contract_lookup_fails(self):
        w3 = self.make_w3()
        w3.eth.contract.side_effect = Exception("pool lookup failed")

        swap = uniswap_v3(self.make_log(100, -90), "0xtx", w3, [])

        self.assertIsNone(swap)

    def test_adds_v3_price_fields_to_swap(self):
        with patch("src.transformers.uniswap_v3.get_token_decimals", return_value=0):
            swap = uniswap_v3(self.make_log(100, -90, Q96 * 2), "0xtx", self.make_w3(), [])

        self.assertIsNotNone(swap)
        self.assertEqual(swap["price_token1_per_token0"], "4")
        self.assertEqual(swap["price_token0_per_token1"], "0.25")

    def test_price_fields_use_token_decimals(self):
        token_decimals = {
            "0x0000000000000000000000000000000000000001": 6,
            "0x0000000000000000000000000000000000000002": 18,
        }

        with patch(
            "src.transformers.uniswap_v3.get_token_decimals",
            side_effect=lambda _w3, token: token_decimals[token],
        ):
            swap = uniswap_v3(self.make_log(100, -90, Q96), "0xtx", self.make_w3(), [])

        self.assertIsNotNone(swap)
        self.assertEqual(swap["price_token1_per_token0"], "0.000000000001")
        self.assertEqual(swap["price_token0_per_token1"], "1000000000000")

    def test_price_fields_fall_back_to_zero_decimals_when_lookup_fails(self):
        with patch("src.transformers.uniswap_v3.get_token_decimals", return_value=None):
            swap = uniswap_v3(self.make_log(100, -90, Q96), "0xtx", self.make_w3(), [])

        self.assertIsNotNone(swap)
        self.assertEqual(swap["price_token1_per_token0"], "1")
        self.assertEqual(swap["price_token0_per_token1"], "1")


class TestUniswapV3PriceMath(unittest.TestCase):
    def test_q96_sqrt_price_is_one_to_one_raw_price(self):
        # Q96 means sqrt(price) is 1, so the raw pool price is also 1.
        price = sqrt_price_x96_to_price(Q96)

        self.assertEqual(price, Decimal("1"))

    def test_price_is_token1_per_token0(self):
        # The stored value is a square root price, so doubling it makes the
        # final token1/token0 price four times larger.
        price = sqrt_price_x96_to_price(Q96 * 2)

        self.assertEqual(price, Decimal("4"))

    def test_price_adjusts_for_token_decimals(self):
        # Same raw pool price, but USDC-style 6 decimals versus ETH-style
        # 18 decimals makes the human-readable price much smaller.
        price = sqrt_price_x96_to_price(
            Q96,
            token0_decimals=6,
            token1_decimals=18,
        )

        self.assertEqual(price, Decimal("0.000000000001"))


if __name__ == "__main__":
    unittest.main()
