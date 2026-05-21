from src.dexConfig.chain_config import CHAIN_CONFIG

ETHEREUM_MAINNET = 1

WETH_ADDRESS = CHAIN_CONFIG[ETHEREUM_MAINNET]["native_token"]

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

def infer_weth_price_from_swap(swap):

    """
    Infer WETH/USD price from a stable swap.
    """

    if swap["base_value_type"] != "stable":
        return None

    base_value = float(swap["base_value"])

    if swap["token_in"] == WETH_ADDRESS:
        weth_amount = float(swap["amount_in"])

    elif swap["token_out"] == WETH_ADDRESS:
        weth_amount = float(swap["amount_out"])

    else:
        return None

    if weth_amount == 0:
        return None

    return base_value / weth_amount

def normalise_native_swap(swap, weth_price):

    """

    Convert native swap value into USD.

    """

    if swap["base_value_type"] != "native":

        return None

    native_value = float(swap["base_value"])

    return native_value * weth_price

def normalise_transaction_swaps(swaps):

    """
    Normalise native swaps in a transaction
    using inferred WETH/USD price.
    """
    weth_price = None

    # first pass:
    # locate a stable swap involving WETH
    # to infer WETH/USD pricing
    for swap in swaps:
        inferred_price = infer_weth_price_from_swap(swap)
        if inferred_price is not None:
            weth_price = inferred_price
            break

    # cannot infer price
    if weth_price is None:
        for swap in swaps:
            # Stable swaps are already USD-valued
            if swap["base_value_type"] == "stable":
                swap["normalised_usd_value"] = float(
                    swap["base_value"]
                )
                swap["normalisation_status"] = "already_stable"

            # Native swaps still unresolved
            else:
                swap["normalised_usd_value"] = None
                swap["normalisation_status"] = "unresolved"
        return swaps

    # second pass:
    # convert native swap values into USD
    # using inferred WETH price
    for swap in swaps:
        if swap["base_value_type"] == "native":
            swap["normalised_usd_value"] = normalise_native_swap(
                swap,
                weth_price
            )
            swap["normalisation_status"] = "normalised"

    return swaps

def calculate_transaction_usd_total(swaps):
    """
    Calculate total USD value across all swaps
    within a transaction after normalisation.
    """

    total = 0

    for swap in swaps:
        if swap["base_value_type"] == "stable":
            total += float(swap["base_value"])

        elif swap.get("normalised_usd_value") is not None:
            total += float(swap["normalised_usd_value"])

    return total