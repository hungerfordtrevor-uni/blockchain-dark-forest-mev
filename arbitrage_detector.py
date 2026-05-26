import sqlite3
import pandas as pd
import os
from datetime import datetime
from src.database.database import MEVDatabase

OUTPUT_COLUMNS = [
    'tx_hash',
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
    print(f"[✓] Export successful: {len(df)} records saved to {filename}")

    return filename


def detect_arbitrage_in_transaction(swaps_df: pd.DataFrame) -> dict | None:
    """
    Examines the swaps from a single transaction and returns a result dict
    if they form a profitable round-trip loop, otherwise returns None.
    """
    # We need at least 2 swaps to make a round trip — a single swap can't be arbitrage
    if len(swaps_df) < 2:
        return None

    # Put the swaps in the order they actually happened inside the transaction.
    # swap_index is like the step number: step 1, step 2, step 3...
    swaps = swaps_df.sort_values('swap_index').reset_index(drop=True)

    # Walk through each consecutive pair of swaps and check they connect.
    # the tooken coming OUT of step 1 must be the same token going IN to step 2.
    # bail out if not
    for i in range(len(swaps) - 1):
        if swaps.iloc[i]['token_out'] != swaps.iloc[i + 1]['token_in']:
            # The chain is broken — these swaps don't form a clean path
            return None

    # Build the full token route as a readable list.
    # We take the "token_in" from every swap, then tack on the final "token_out"
    # at the end so the list shows the complete journey.
    # Example: ['WETH', 'USDC', 'WETH']
    token_path = list(swaps['token_in']) + [swaps.iloc[-1]['token_out']]

    # THE KEY ARBITRAGE CHECK: did the bot end up with the same token it started with?
    # token_path[0] is the token the bot put IN at the very start.
    # token_path[-1] is the token the bot got OUT at the very end.
    if token_path[0] != token_path[-1]:
        return None

    # If we got here, the swaps form a clean closed loop.

    # Before calculating profit, we only need the FIRST and LAST swap to have a value.
    # Middle swaps often come back from the blockchain with NULL values — that's fine
    # because we never use them in the profit maths. We only compare what went in
    # (first swap) vs what came out (last swap).
    first_swap = swaps.iloc[0]
    last_swap  = swaps.iloc[-1]

    if pd.isnull(first_swap['base_value']) or pd.isnull(last_swap['base_value']):
        return None

    # Also check that the first and last swap are measured in the same unit.
    # e.g. both "native" (ETH) or both "stable" (USD). Comparing different units
    # would give a meaningless profit number.
    if pd.isnull(first_swap['base_value_type']) or pd.isnull(last_swap['base_value_type']):
        return None

    if first_swap['base_value_type'] != last_swap['base_value_type']:
        return None

    token_type = first_swap['base_value_type']

    # Calculate profit: how much more did the bot get out vs what it put in?
    # base_value comes out of SQLite as a string, so we convert to float first.
    profit = float(last_swap['base_value']) - float(first_swap['base_value'])

    if profit <= 0:
        return None

    # Build the final result with everything filled in.
    return {
        'tx_hash':      swaps.iloc[0]['tx_hash'],
        'block_number': int(swaps.iloc[0]['block_number']),
        'sender':       swaps.iloc[0]['sender'],
        'path':         ' -> '.join(str(t)[:6] for t in token_path),
        'num_hops':     len(swaps),
        'profit_usd':   round(profit, 6),
        'token_type':   token_type,
        'pattern':      f'{len(swaps)}-hop loop',
    }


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
        SELECT swap_id, tx_hash, block_number, swap_index, sender, token_in, token_out, base_value, base_value_type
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

    # Go through each transaction one at a time and check if its swaps look like arbitrage
    for tx_hash, group in grouped:
        result = detect_arbitrage_in_transaction(group)

        # detect_arbitrage_in_transaction returns None if it's not arbitrage,
        # or a result dict if it is — only keep the hits
        if result is not None:
            results.append(result)

    # Turn the list of results into a proper table (DataFrame).
    # If nothing was found, return an empty table with the correct column names
    # so the rest of the code doesn't break expecting those columns.
    results_df = pd.DataFrame(results, columns=OUTPUT_COLUMNS) if results else pd.DataFrame(columns=OUTPUT_COLUMNS)

    if results_df.empty:
        print("[✓] Scan complete. No arbitrage detected in this dataset.")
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
        print(f"[✓] {len(results)} arbitrage event(s) saved to database.")

        # If the user passed --export-csv on the command line, save the results to a file too
        if export_csv:
            print("\n[*] Exporting results to CSV...")
            export_to_csv(results_df)

    return results_df


if __name__ == "__main__":
    detect_arbitrage()
