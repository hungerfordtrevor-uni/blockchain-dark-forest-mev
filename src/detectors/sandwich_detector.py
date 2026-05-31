import os
from datetime import datetime

import pandas as pd
from src.database.database import MEVDatabase


def detect_sandwich_attacks(db_path: str = 'mev_data.db', export_csv: bool = False) -> pd.DataFrame:
    """
    Scans the local SQLite database for potential MEV sandwich attacks.
    Identifies directional squeeze patterns (Token A -> Token B -> Token A)
    within a single block and liquidity pool, and saves the results directly
    to the database for visualization.
    """
    print("[*] Connecting to MEV database for Sandwich Detection...")

    # Instantiate our custom database handler
    db = MEVDatabase(db_path)

    # We use pandas to read the data because it is highly optimized for the
    # complex grouping and shifting operations we need to do next.
    query = """
        SELECT swap_id, tx_hash, block_number, swap_index, pair_address, sender,
               token_in, token_out, amount_in, amount_out, base_value, base_value_type
        FROM swaps
        ORDER BY block_number ASC, swap_index ASC
    """
    df = pd.read_sql_query(query, db.conn)

    print(f"[*] Loaded {len(df)} swaps. Analyzing transaction sequences...")

    attacks = []

    # Sandwich attacks happen within the same block and the same liquidity pool.
    # Grouping by these two columns isolates the exact environments where attacks occur.
    grouped = df.groupby(['block_number', 'pair_address'])

    for (block, pair), group in grouped:
        # A sandwich attack requires exactly 3 transactions: Frontrun, Victim, Backrun.
        # If a block/pool combination has fewer than 3 swaps, an attack is impossible here.
        if len(group) < 3:
            continue

        # Reset index so we can safely iterate using integer positions (i, i+1, i+2)
        group = group.reset_index(drop=True)

        # Slide a 3-transaction window across the group to find the attack pattern
        for i in range(len(group) - 2):
            s1 = group.iloc[i]     # Potential Frontrun
            s2 = group.iloc[i+1]   # Potential Victim
            s3 = group.iloc[i+2]   # Potential Backrun

            # Extract explicit token flows to track the directional squeeze
            attacker_frontrun_in = s1['token_in']
            attacker_frontrun_out = s1['token_out']

            victim_in = s2['token_in']
            victim_out = s2['token_out']

            attacker_backrun_in = s3['token_in']
            attacker_backrun_out = s3['token_out']

            # Condition 1: The Frontrun and Victim must be moving the market in the same direction.
            # Both are buying the same output token using the same input token.
            frontrun_match = (attacker_frontrun_in == victim_in) and (
                attacker_frontrun_out == victim_out)

            # Condition 2: The Backrun must strictly reverse the flow.
            # The attacker sells the token they just bought, back into the original token for a profit.
            backrun_match = (attacker_backrun_in == attacker_frontrun_out) and (
                attacker_backrun_out == attacker_frontrun_in)

            is_sandwich_pattern = frontrun_match and backrun_match

            if is_sandwich_pattern:
                # Condition 3: The attacker must control both the first and third transactions,
                # and the victim must be a different entity caught in the middle.
                if s1['sender'] == s3['sender'] and s1['sender'] != s2['sender']:

                    # Condition 4: Ensure uniform base values. If the pricing units (e.g., USD vs ETH)
                    # don't match, we can't accurately calculate profit later in the pipeline.
                    if s1['base_value_type'] == s2['base_value_type'] == s3['base_value_type'] and pd.notna(s1['base_value_type']):

                        attacks.append({
                            'block_number': int(block),
                            'pair_address': pair,
                            'attacker': s1['sender'],
                            'victim': s2['sender'],
                            'frontrun_tx': s1['tx_hash'],
                            'victim_tx': s2['tx_hash'],
                            'backrun_tx': s3['tx_hash'],
                            'token_type': s1['base_value_type'],
                            'pattern': f"{str(attacker_frontrun_in)[:4]}->{str(attacker_frontrun_out)[:4]} squeeze",
                            # Capture the victim's raw token amounts so the Sankey can show
                            # true slippage rather than approximating from base_value.
                            'victim_amount_in': str(s2['amount_in']) if pd.notna(s2['amount_in']) else None,
                            'victim_amount_out': str(s2['amount_out']) if pd.notna(s2['amount_out']) else None,
                        })

    results_df = pd.DataFrame(attacks)

    if results_df.empty:
        print("[✓] Scan complete. No clean sandwich attacks detected in this dataset.")
    else:
        print(
            f"[!] ALERT: Detected {len(results_df)} potential sandwich attacks!")

        # Save results directly to the database using our new MEVDatabase method
        print("[*] Saving results to database...")
        db.insert_sandwich_events(attacks)
        print(
            f"[✓] {len(attacks)} sandwich event(s) successfully saved to database.")

        if export_csv:
            print("\n[*] Exporting results to CSV...")
            os.makedirs('exports', exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            csv_path = os.path.join('exports', f'sandwich_events_{timestamp}.csv')
            results_df.to_csv(csv_path, index=False)
            print(f"[✓] Exported to {csv_path}")

    # Always close the database connection to prevent locking issues
    db.close()

    return results_df


if __name__ == "__main__":
    detect_sandwich_attacks()
