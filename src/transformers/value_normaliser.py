def group_swaps_by_transaction(swaps):
    """
    Group swaps by transaction hash.
    """
    grouped = {}

    for swap in swaps:
        tx_hash = swap["tx_hash"]

        if tx_hash not in grouped:
            grouped[tx_hash] = []

        grouped[tx_hash].append(swap)

    return grouped

def has_stable_and_native(swaps):

    """
    Check whether a transaction contains both
    stable and native value types.
    Can we infer USD pricing from transaction data?
    ARGS:
    Needed to detect:
    transactions containing USD references and ETH references
    """

    has_stable = False
    has_native = False

    for swap in swaps:

        if swap["base_value_type"] == "stable":
            has_stable = True

        if swap["base_value_type"] == "native":
            has_native = True

    return has_stable and has_native