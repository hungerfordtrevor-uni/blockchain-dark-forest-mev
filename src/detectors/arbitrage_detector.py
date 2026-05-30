import sqlite3
import pandas as pd
import os
from datetime import datetime
from src.database.database import MEVDatabase

OUTPUT_COLUMNS = [
    'tx_hash',
    'loop_index',
    'block_number',
    'sender',
    'path',
    'num_hops',
    'profit_usd',
    'token_type',
    'pattern',
]


def export_to_csv(df: pd.DataFrame, output_dir: str = 'exports') -> str:
    # Nothing to save if we didn't find anything
    if df.empty:
        print("[*] Export skipped: No data provided.")
        return ""

    # Create the exports folder if it doesn't already exist
    os.makedirs(output_dir, exist_ok=True)

    # Add a timestamp to the filename so each export is uniquely named
    # and we don't accidentally overwrite a previous one
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{output_dir}/arbitrage_{timestamp}.csv"

    df.to_csv(filename, index=False)
    print(f"[OK] Export successful: {len(df)} records saved to {filename}")

    return filename


def _build_loop_result(swaps: pd.DataFrame, loop_index: int) -> dict | None:
    """
    Given the swaps that make up ONE complete round-trip loop, calculate the profit
    and package everything into a result dict. Returns None if the data is too
    incomplete to measure profit (e.g. missing price info).
    """
    first_swap = swaps.iloc[0]
    last_swap  = swaps.iloc[-1]

    # We can only measure profit if the first AND last swap have a dollar/ETH value.
    # Middle swaps often come back from the blockchain with NULL values — that's fine
    # because we only need the entry price (first swap) and exit price (last swap).
    if pd.isnull(first_swap['base_value']) or pd.isnull(last_swap['base_value']):
        return None

    # Also make sure both values are in the same unit (e.g. both USD or both ETH).
    # Mixing units would produce a nonsense profit figure.
    if pd.isnull(first_swap['base_value_type']) or pd.isnull(last_swap['base_value_type']):
        return None

    if first_swap['base_value_type'] != last_swap['base_value_type']:
        return None

    token_type = first_swap['base_value_type']

    # Profit = what came out at the end minus what went in at the start.
    # base_value comes out of SQLite as a string, so convert to float first.
    # A negative value means the bot lost money on this loop — we store those
    # too so the visualisation can show both winners and losers.
    profit = float(last_swap['base_value']) - float(first_swap['base_value'])

    # base_value is a raw token quantity, not dollars — so for native-token arbs
    # (e.g. WETH) we need to convert to USD.  We do this by deriving the ETH price
    # from the first swap: normalised_usd_value is already (amount × ETH_price),
    # so dividing it back out gives us the price per token at the time of the trade.
    # Stable arbs are already in USD so we leave those alone.
    if token_type == 'native':
        usd_value  = first_swap['normalised_usd_value']
        base_qty   = float(first_swap['base_value'])
        if pd.notnull(usd_value) and base_qty > 0:
            eth_price_usd = float(usd_value) / base_qty
            profit        = profit * eth_price_usd

    # Build the token path as a readable string, e.g. "WETH -> USDC -> WETH".
    # We take the "token_in" from every swap, then tack the final "token_out" on
    # the end so the full round-trip is visible.
    token_path = list(swaps['token_in']) + [swaps.iloc[-1]['token_out']]

    return {
        'tx_hash':           swaps.iloc[0]['tx_hash'],
        'loop_index':        loop_index,
        'block_number':      int(swaps.iloc[0]['block_number']),
        'sender':            swaps.iloc[0]['sender'],
        'path':              ' -> '.join(str(t)[:6] for t in token_path),
        'num_hops':          len(swaps),
        'profit_usd':        round(profit, 6),
        'token_type':        token_type,
        'pattern':           f'{len(swaps)}-hop loop',
        # Store the first and last swap_index so the visualisation can show
        # only the swaps that belong to THIS loop, not every swap in the tx.
        'swap_index_start':  int(swaps.iloc[0]['swap_index']),
        'swap_index_end':    int(swaps.iloc[-1]['swap_index']),
    }


def detect_arbitrage_in_transaction(swaps_df: pd.DataFrame) -> list[dict]:
    """
    Examines the swaps from a single transaction and returns a list of profitable
    round-trip loops found inside it.  A transaction can contain more than one loop
    (e.g. a bot running two separate 3-hop arbitrages back-to-back in one tx), so
    we scan the whole swap sequence rather than stopping at the first loop.
    Returns an empty list if no profitable loops are found.
    """
    # We need at least 2 swaps to make a round trip — one swap alone can't be arbitrage.
    if len(swaps_df) < 2:
        return []

    # Sort swaps into execution order. swap_index is like a step number: 1, 2, 3...
    swaps = swaps_df.sort_values('swap_index').reset_index(drop=True)

    results   = []
    loop_index = 0   # counts how many loops we've found so far in this transaction
    pos       = 0    # points to the first swap of the loop we're currently looking for

    while pos < len(swaps):
        # The token the bot starts this loop with — we're looking for a swap that
        # returns this same token to close the circle.
        start_token = swaps.iloc[pos]['token_in']
        found_loop  = False

        # Walk forward swap-by-swap, trying to find where this loop closes.
        for end in range(pos, len(swaps)):

            # For every swap after the first one in this candidate loop, check that
            # the previous swap's OUTPUT token matches this swap's INPUT token.
            # If the chain is broken at any point, we can't form a valid loop — stop.
            if end > pos:
                if swaps.iloc[end - 1]['token_out'] != swaps.iloc[end]['token_in']:
                    return results  # broken chain means no further loops are possible

            # Check if THIS swap's output token matches the token we started with.
            # If yes, the loop has closed — we found a complete round trip.
            if swaps.iloc[end]['token_out'] == start_token:
                loop_swaps = swaps.iloc[pos:end + 1]
                result = _build_loop_result(loop_swaps, loop_index)

                # _build_loop_result returns None if price data is missing or profit <= 0
                if result is not None:
                    results.append(result)
                    loop_index += 1

                # Either way, the loop is closed — move past it and look for the next one.
                pos = end + 1
                found_loop = True
                break  # exit the inner for-loop; the while loop will start the next search

        if not found_loop:
            # We reached the end of the swap list without closing a loop — stop searching.
            break

    return results


def detect_arbitrage(db_path: str = 'mev_data.db', export_csv: bool = False) -> pd.DataFrame:
    """
    Loads all swaps from the database, checks every transaction for arbitrage,
    and returns a DataFrame of detected arbitrage events.
    """
    print("[*] Connecting to MEV database...")
    conn = sqlite3.connect(db_path)

    # Pull every recorded swap out of the database.
    # Each row is one individual token exchange
    # We sort by block number first (oldest block first), then by swap_index
    # so the steps within each transaction are in the right order.
    query = """
        SELECT swap_id, tx_hash, block_number, swap_index, sender, token_in, token_out, base_value, base_value_type, normalised_usd_value
        FROM swaps
        ORDER BY block_number ASC, swap_index ASC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()

    print(f"[*] Loaded {len(df)} swaps. Scanning transactions for arbitrage...")

    # This list will collect any arbitrage we find — one entry per suspicious transaction
    results = []

    # Group all the swaps by their transaction hash (tx_hash).
    # We group as arbitrage happens entirely within ONE transaction (I think? TH)
    grouped = df.groupby('tx_hash')

    # Go through each transaction one at a time and check if its swaps look like arbitrage.
    # detect_arbitrage_in_transaction now returns a LIST — one entry per loop found.
    # A single transaction can contain multiple back-to-back loops, so we extend (not append).
    for tx_hash, group in grouped:
        loop_results = detect_arbitrage_in_transaction(group)
        results.extend(loop_results)

    # Turn the list of results into a proper table (DataFrame).
    # If nothing was found, return an empty table with the correct column names
    # so the rest of the code doesn't break expecting those columns.
    results_df = pd.DataFrame(results, columns=OUTPUT_COLUMNS) if results else pd.DataFrame(columns=OUTPUT_COLUMNS)

    if results_df.empty:
        print("[OK] Scan complete. No arbitrage detected in this dataset.")
    else:
        print(f"[!] ALERT: Detected {len(results_df)} potential arbitrage transactions!\n")
        print(results_df.to_string(index=False))

        # Save results to the database so visualisations can query them later.
        # We open a fresh MEVDatabase connection here — it creates the
        # arbitrage_events table automatically if it doesn't exist yet.
        print("\n[*] Saving results to database...")
        db = MEVDatabase(db_path)
        db.insert_arbitrage_events(results)
        db.close()
        print(f"[OK] {len(results)} arbitrage event(s) saved to database.")

        # If the user passed --export-csv on the command line, save the results to a file too
        if export_csv:
            print("\n[*] Exporting results to CSV...")
            export_to_csv(results_df)

    return results_df


if __name__ == "__main__":
    detect_arbitrage()
