from src.transformers.value_normaliser import group_swaps_by_transaction
from src.transformers.value_normaliser import has_stable_and_native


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


def test_has_stable_and_native_true():

    swaps = [
        {"base_value_type": "stable"},
        {"base_value_type": "native"},
    ]

    assert has_stable_and_native(swaps) is True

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


if __name__ == "__main__":
    test_group_swaps_by_transaction()
    test_has_stable_and_native_true()
    test_has_stable_and_native_transaction_example()
    print("All tests passed")