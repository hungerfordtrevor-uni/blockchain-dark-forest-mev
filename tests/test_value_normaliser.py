from src.transformers.value_normaliser import group_swaps_by_transaction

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


if __name__ == "__main__":
    test_group_swaps_by_transaction()
    print("Test passed")