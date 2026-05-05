import sqlite3
import pandas as pd


def detect_sandwich_attacks(db_path='mev_data.db'):
    print("[*] Connecting to database...")
    conn = sqlite3.connect(db_path)

    # 1. Pull the data, ordering strictly by block and the order the swaps occurred
    query = """
        SELECT swap_id, tx_hash, block_number, swap_index, pair_address, sender, direction, base_value, base_value_type
        FROM swaps
        ORDER BY block_number ASC, swap_index ASC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()

    print(f"[*] Loaded {len(df)} swaps. Hunting for sandwiches...")

    sandwich_attacks = []

    # 2. Group the data by block and liquidity pool
    grouped = df.groupby(['block_number', 'pair_address'])

    for (block, pair), group in grouped:
        # A sandwich requires at least 3 swaps in the same pool in the same block
        if len(group) < 3:
            continue

        # Reset index so we can iterate cleanly through the sequence
        group = group.reset_index(drop=True)

        # 3. Scan a sliding window of 3 swaps
        for i in range(len(group) - 2):
            swap1 = group.iloc[i]     # Potential Front-run
            swap2 = group.iloc[i+1]   # Potential Victim
            swap3 = group.iloc[i+2]   # Potential Back-run

            # Check for the directional squeeze (Left-Left-Right OR Right-Right-Left)
            dirs = (swap1['direction'], swap2['direction'], swap3['direction'])
            is_llr = dirs == ('left', 'left', 'right')
            is_rrl = dirs == ('right', 'right', 'left')

            if is_llr or is_rrl:
                # The attacker must be the same on swap 1 and 3. The victim (swap 2) must be different.
                if swap1['sender'] == swap3['sender'] and swap1['sender'] != swap2['sender']:

                    # 4. The 'Tim Check': Ensure base values exist so we can calculate profit later
                    if swap1['base_value_type'] == swap2['base_value_type'] == swap3['base_value_type'] and pd.notna(swap1['base_value_type']):

                        sandwich_attacks.append({
                            'block_number': block,
                            'pair_address': pair,
                            'attacker_sender': swap1['sender'],
                            'victim_sender': swap2['sender'],
                            'frontrun_tx': swap1['tx_hash'],
                            'victim_tx': swap2['tx_hash'],
                            'backrun_tx': swap3['tx_hash'],
                            'base_value_type': swap1['base_value_type'],
                            'pattern': f"{dirs[0]}-{dirs[1]}-{dirs[2]}"
                        })

    # 5. Output the results
    results_df = pd.DataFrame(sandwich_attacks)

    if results_df.empty:
        print("[!] No clean sandwich attacks found in the current dataset.")
        print("[!] This might be due to NULL base_values or limited scraped blocks.")
    else:
        print(f"[+] Found {len(results_df)} potential sandwich attacks!")
        print(results_df.head())

    return results_df


if __name__ == "__main__":
    detect_sandwich_attacks()
