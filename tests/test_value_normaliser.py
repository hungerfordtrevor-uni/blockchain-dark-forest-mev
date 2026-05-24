from src.transformers.value_normaliser import group_swaps_by_transaction
from src.transformers.value_normaliser import has_stable_and_native
from src.transformers.value_normaliser import infer_weth_price_from_swap
from src.transformers.value_normaliser import normalise_native_swap
from src.transformers.value_normaliser import normalise_transaction_swaps
from src.transformers.value_normaliser import calculate_transaction_usd_total

# Test grouping swaps by transaction hash
def test_group_swaps_by_transaction():

    swaps = [

        {"tx_hash": "abc", "value": 1},
        {"tx_hash": "abc", "value": 2},
        {"tx_hash": "xyz", "value": 3},

    ]

    grouped = group_swaps_by_transaction(swaps)

    assert len(grouped) == 2
    assert len(grouped["abc"]) == 2
    assert len(grouped["xyz"]) == 1

# Test detecting both stable and native swaps
def test_has_stable_and_native_true():

    swaps = [
        {"base_value_type": "stable"},
        {"base_value_type": "native"},
    ]

    assert has_stable_and_native(swaps) is True

# Test mixed transaction example
def test_has_stable_and_native_transaction_example():

    swaps = [
        {
            "tx_hash": "tx1",
            "base_value_type": "native",
            "base_value": 0.5,
            "token_in_symbol": "POWR",
            "token_out_symbol": "WETH",

        },

        {
            "tx_hash": "tx1",
            "base_value_type": "stable",
            "base_value": 1000,
            "token_in_symbol": "WETH",
            "token_out_symbol": "USDC",

        }

    ]

    assert has_stable_and_native(swaps) is True

# Test WETH/USD price inference from stable swap
def test_infer_weth_price_from_swap():

    swap = {
        "base_value_type": "stable",
        "base_value": "1000",

        "token_in": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        "token_out": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",

        "amount_in": "1000",
        "amount_out": "0.5",
    }

    price = infer_weth_price_from_swap(swap)

    assert price == 2000

# Test converting native ETH/WETH value into USD
def test_normalise_native_swap():

    swap = {
        "base_value_type": "native",
        "base_value": "0.5",
    }

    weth_price = 2000
    usd_value = normalise_native_swap(swap, weth_price)

    assert usd_value == 1000

# Test transaction-level normalisation
def test_normalise_transaction_swaps():

    swaps = [

        {
            "tx_hash": "tx1",
            "base_value_type": "stable",
            "base_value": "1000",
            "token_in": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
            "token_out": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
            "amount_in": "1000",
            "amount_out": "0.5",

        },

        {
            "tx_hash": "tx1",
            "base_value_type": "native",
            "base_value": "0.25",
            "token_in": "POWR",
            "token_out": "WETH",
        }
    ]

    result = normalise_transaction_swaps(swaps)
    native_swap = result[1]

    assert native_swap["normalised_usd_value"] == 500


# Test total USD aggregation across swaps
def test_calculate_transaction_usd_total():

    swaps = [

        {
            "base_value_type": "stable",
            "base_value": "1000",
        },

        {
            "base_value_type": "native",
            "normalised_usd_value": 500,
        }
    ]

    total = calculate_transaction_usd_total(swaps)

    assert total == 1500


# Test unresolved transaction handling
def test_normalise_transaction_swaps_unresolved():

    swaps = [
        {
            "tx_hash": "tx1",
            "base_value_type": "native",
            "base_value": "0.5",
            "token_in": "POWR",
            "token_out": "ARB",
        }
    ]

    result = normalise_transaction_swaps(swaps)
    assert result[0]["normalisation_status"] == "unresolved"


if __name__ == "__main__":

    test_group_swaps_by_transaction()
    test_has_stable_and_native_true()
    test_has_stable_and_native_transaction_example()
    test_infer_weth_price_from_swap()
    test_normalise_native_swap()
    test_normalise_transaction_swaps()
    test_calculate_transaction_usd_total()
    test_normalise_transaction_swaps_unresolved()

    print("All tests passed")