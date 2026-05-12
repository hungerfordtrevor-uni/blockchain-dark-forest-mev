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