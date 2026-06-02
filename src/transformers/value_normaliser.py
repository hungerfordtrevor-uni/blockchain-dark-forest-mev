from src.config.chain_config import CHAIN_CONFIG
from src.config.globals import ETHEREUM_MAINNET, FALLBACK_WETH_PRICE
import ccxt

# Retrieve configured WETH address from chain config
# WETH is treated as the native wrapped asset
# Stored as lowercase so all address comparisons are case-insensitive
WETH_ADDRESS = CHAIN_CONFIG[ETHEREUM_MAINNET]["native_token"].lower() #Sub-global variable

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

    # Reuse cached ETH price if already fetched this run
    # Avoids hitting the Kraken API repeatedly for the same price
    if FALLBACK_WETH_PRICE is not None:
        return FALLBACK_WETH_PRICE
    
    ticker = exchange.fetch_ticker("ETH/USD")

    # Cache and return the fetched market price
    FALLBACK_WETH_PRICE = ticker["last"]
    return FALLBACK_WETH_PRICE


def get_weth_price_from_db(conn, block_number: int, search_radius: int = 5) -> float | None:
    """
    Derive a historical WETH/USD price from stable swaps already in the database.
    Looks at the given block first, then walks outward up to search_radius blocks.
    Returns None if no usable stable/WETH swaps exist in the search window.
    """
    cursor = conn.conn.cursor()

    # Look for stable swaps (USDC/USDT/DAI etc) that also involve WETH
    # within a small window of blocks around the target block.
    # These swaps give us a historically accurate ETH price at that point in time
    # rather than using today's live market price which may be significantly different.
    cursor.execute('''
        SELECT base_value, amount_in, amount_out, token_in, token_out
        FROM swaps
        WHERE base_value_type = 'stable'
        AND block_number BETWEEN ? AND ?
        AND (LOWER(token_in) = ? OR LOWER(token_out) = ?)
    ''', (block_number - search_radius, block_number + search_radius, WETH_ADDRESS, WETH_ADDRESS))

    rows = cursor.fetchall()

    # No stable/WETH swaps found in this block window — caller will try next fallback
    if not rows:
        return None

    implied_prices = []
    for base_value, amount_in, amount_out, token_in, token_out in rows:
        try:
            usd = float(base_value)

            # If WETH is the output token, use amount_out as the WETH quantity
            # If WETH is the input token, use amount_in as the WETH quantity
            # Then divide the stable USD value by the WETH quantity to get price per ETH
            weth_amount = float(amount_out) if token_out.lower() == WETH_ADDRESS else float(amount_in)

            if weth_amount > 0:
                implied_prices.append(usd / weth_amount)
        except (TypeError, ValueError, ZeroDivisionError):
            # Skip any rows with bad data rather than crashing
            continue

    # Average across all swaps found in the window for a more stable price estimate
    # Multiple data points reduce the impact of any single outlier swap
    return sum(implied_prices) / len(implied_prices) if implied_prices else None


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
    Infer WETH/USD price from a stable swap within the same transaction.
    """
    # Only stablecoin swaps can provide USD pricing
    if swap["base_value_type"] != "stable":
        return None
    
    # Normalise addresses to lowercase for safe comparison
    token_in = (swap["token_in"]["address"] if isinstance(swap["token_in"], dict) else swap["token_in"]).lower()
    token_out = (swap["token_out"]["address"] if isinstance(swap["token_out"], dict) else swap["token_out"]).lower()

    # base_value is already the USD amount for stable swaps
    base_value = float(swap["base_value"])

    # Determine how much WETH participated in the swap
    # so we can derive the implied ETH/USD price
    if token_in == WETH_ADDRESS:
        weth_amount = float(swap["amount_in"])
    elif token_out == WETH_ADDRESS:
        weth_amount = float(swap["amount_out"])
    else:
        # Neither token is WETH — can't derive an ETH price from this swap
        return None
    
    # Prevent divide by zero
    if weth_amount <= 0:
        return None

    # Price = USD value / WETH quantity
    return base_value / weth_amount


def normalise_native_swap(swap, weth_price):
    """
    Convert native swap value into USD using the provided WETH/USD price.
    """
    # Only normalise native swaps here
    if swap["base_value_type"] != "native":
        return None

    native_value = float(swap["base_value"])

    # Multiply the ETH quantity by the ETH/USD price to get USD value
    return native_value * weth_price


def normalise_transaction_swaps(swaps, conn=None, block_number: int | None = None):
    """
    Normalise native swaps in a transaction
    using inferred WETH/USD price.

    Pricing priority:
    1. Infer WETH/USD from stablecoin swap in same transaction
    2. Derive historical WETH/USD from stable swaps in database at same block
    3. Fallback to live ETH/USD market price from Kraken
    """
    weth_price = None
    pricing_method = None

    # First pass: look for a stable swap involving WETH in this same transaction
    # This is the most accurate source as it uses the exact price at this moment
    for swap in swaps:
        inferred_price = infer_weth_price_from_swap(swap)

        if inferred_price is not None:
            weth_price = inferred_price
            pricing_method = "transaction_inference"
            break

    # Fallback 1: query the database for stable/WETH swaps near this block
    # More accurate than live market price as it reflects the historical ETH price
    # at the time the transaction was mined rather than today's price
    if weth_price is None and conn is not None and block_number is not None:
        weth_price = get_weth_price_from_db(conn, block_number)
        if weth_price is not None:
            pricing_method = "block_inference"

    # Fallback 2: use live ETH/USD market price from Kraken
    # Least accurate option — only used when no historical data is available
    if weth_price is None:
        try:
            weth_price = get_weth_usd_price()
            pricing_method = "fallback_market_price"

            global _fallback_price_printed
            if not _fallback_price_printed:
                print(f"[!] Using fallback ETH/USD price: {weth_price}")
                _fallback_price_printed = True

        except Exception as e:
            print(f"[x] Failed to fetch fallback ETH price: {e}")

            # Cannot resolve any price — mark all native swaps as unresolved
            # Stable swaps are still saved as they don't need ETH price conversion
            for swap in swaps:
                if swap["base_value_type"] == "stable":
                    swap["normalised_usd_value"] = float(swap["base_value"])
                    swap["normalisation_status"] = "already_stable"
                else:
                    swap["normalised_usd_value"] = None
                    swap["normalisation_status"] = "unresolved"
            return swaps

    # Second pass: now that we have a WETH price, normalise all swaps
    for swap in swaps:
        # Stable swaps already contain USD value — just mark them and move on
        if swap["base_value_type"] == "stable":
            swap["normalised_usd_value"] = float(swap["base_value"])
            swap["normalisation_status"] = "already_stable"

        # Native swaps need converting from ETH quantity to USD value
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
    # Prefer stable swap value — most reliable USD reference
    # and avoids double-counting multi-hop routing swaps
    for swap in swaps:
        if (
            swap["base_value_type"] == "stable"
            and swap.get("normalised_usd_value") is not None
        ):
            return float(swap["normalised_usd_value"])

    # Fall back to native swap value if no stable swap exists
    for swap in swaps:
        if (
            swap["base_value_type"] == "native"
            and swap.get("normalised_usd_value") is not None
        ):
            return float(swap["normalised_usd_value"])

    return None
