from src.dexConfig.chain_config import CHAIN_CONFIG
import ccxt

ETHEREUM_MAINNET = 1
FALLBACK_WETH_PRICE = None

# Retrieve configured WETH address from chain config
# WETH is treated as the native wrapped asset
WETH_ADDRESS = CHAIN_CONFIG[ETHEREUM_MAINNET]["native_token"].lower()

# Initialise Kraken exchange connection once
# This avoids repeatedly reconnecting during processing
exchange = ccxt.kraken()

# Tracks whether we've already told the user we fell back to market pricing this
# run — no need to repeat it for every single block/transaction.
_fallback_price_printed = False


def get_weth_usd_price():
    """
    Fetch current ETH/USD market price from Kraken.
    WETH maintains a 1:1 peg with ETH,
    so ETH/USD pricing can safely be used
    as fallback WETH/USD pricing.
    Returns:
        float: Current ETH/USD market price
    """
    global FALLBACK_WETH_PRICE

    # Reuse cached ETH price if already fetched
    if FALLBACK_WETH_PRICE is not None:
        return FALLBACK_WETH_PRICE
    
    ticker = exchange.fetch_ticker("ETH/USD")

    # Cache fetched market price
    FALLBACK_WETH_PRICE = ticker["last"]
    # Return cached market price
    return FALLBACK_WETH_PRICE

def group_swaps_by_transaction(swaps):
    """
    Group swaps by transaction hash.

    This allows all swaps belonging to the same
    transaction to be analysed together.
    """
    grouped = {}

    for swap in swaps:
        tx_hash = swap["tx_hash"]

        # Create transaction group if it does not exist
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

    # Only stablecoin swaps can provide USD pricing
    if swap["base_value_type"] != "stable":
        return None
    
    # Normalise addresses to lowercase for safe comparison.
    token_in = swap["token_in"].lower()
    token_out = swap["token_out"].lower()

    # Stable USD value already calculated
    base_value = float(swap["base_value"])

    # Determine how much WETH participated in the swap
    if token_in == WETH_ADDRESS:
        weth_amount = float(swap["amount_in"])
 
    elif token_out == WETH_ADDRESS:
        weth_amount = float(swap["amount_out"])

    else:
        # No WETH involved in this stable swap
        return None
    
    # Prevent divide by zero
    if weth_amount <= 0:
        return None

    # Infer ETH/USD price
    return base_value / weth_amount

def normalise_native_swap(swap, weth_price):

    """
    Convert native swap value into USD.
    """

    # Only normalise native swaps here
    if swap["base_value_type"] != "native":

        return None

    native_value = float(swap["base_value"])

    return native_value * weth_price

def normalise_transaction_swaps(swaps):

    """
    Normalise native swaps in a transaction
    using inferred WETH/USD price.

    Pricing priority:
    1. Infer WETH/USD from stablecoin swap
    2. Fallback to live ETH/USD market price
    """
    weth_price = None
    pricing_method = None

    # first pass:
    # locate a stable swap involving WETH
    # to infer WETH/USD pricing
    for swap in swaps:
        inferred_price = infer_weth_price_from_swap(swap)

        if inferred_price is not None:
            weth_price = inferred_price

            # Transaction-level pricing inference succeeded
            pricing_method = "transaction_inference"
            break

    # fallback: cannot infer price
    # Use live market ETH/USD pricing
    if weth_price is None:

        try:
            weth_price = get_weth_usd_price()
            pricing_method = "fallback_market_price"

            global _fallback_price_printed
            if not _fallback_price_printed:
                print(f"[!] Using fallback ETH/USD price: {weth_price}")
                _fallback_price_printed = True

        except Exception as e:
            print(
                f"[x] Failed to fetch fallback ETH price: {e}"
            )

            # Cannot resolve native swap values — Mark unresolved swaps
            for swap in swaps:

                # Stable swaps are already USD-valued
                if swap["base_value_type"] == "stable":
                    swap["normalised_usd_value"] = float(swap["base_value"])
                    swap["normalisation_status"] = "already_stable"

                else:
                    swap["normalised_usd_value"] = None
                    swap["normalisation_status"] = "unresolved"
            return swaps

    # second pass:
    # convert native swap values into USD
    # using inferred WETH price
    for swap in swaps:
        # Stable swaps already contain USD value
        if swap["base_value_type"] == "stable":
            swap["normalised_usd_value"] = float(swap["base_value"])
            swap["normalisation_status"] = "already_stable"

        # Convert native values into USD
        elif swap["base_value_type"] == "native":
            swap["normalised_usd_value"] = normalise_native_swap(swap, weth_price)
            swap["normalisation_status"] = pricing_method

    return swaps

def calculate_transaction_usd_value(swaps):
    """
    Calculate representative USD value for a transaction.

    Prefers stable swap values where available to avoid
    double-counting intermediate routing swaps.
    """
    # Prefer stable swap value — most reliable USD reference.
    for swap in swaps:
        if (
            swap["base_value_type"] == "stable"
            and swap.get("normalised_usd_value") is not None
        ):
            return float(swap["normalised_usd_value"])
 
    # Fall back to native swap value if no stable swap exists.
    for swap in swaps:
        if (
            swap["base_value_type"] == "native"
            and swap.get("normalised_usd_value") is not None
        ):
            return float(swap["normalised_usd_value"])
 
    return None
 