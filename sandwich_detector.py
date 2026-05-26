import sqlite3
import pandas as pd
import os
from datetime import datetime


def export_to_csv(df: pd.DataFrame, output_dir: str = 'exports') -> str:
    """
    Exports the detected attacks DataFrame to a timestamped CSV file.
    Creates the output directory if it does not exist.
    """
    if df.empty:
        print("[*] Export skipped: No data provided.")
        return ""

    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{output_dir}/sandwich_attacks_{timestamp}.csv"

    df.to_csv(filename, index=False)
    print(f"[✓] Export successful: {len(df)} records saved to {filename}")

    return filename


def detect_sandwich_attacks(db_path: str = 'mev_data.db', export_csv: bool = False) -> pd.DataFrame:
    """
    Scans the local SQLite database for potential MEV sandwich attacks.
    Identifies directional squeeze patterns by tracking explicit token flows
    (Token A -> Token B -> Token A) within a single block and liquidity pool.
    """
    print("[*] Connecting to MEV database...")
    conn = sqlite3.connect(db_path)

    # Refactored query to use token_in/token_out and swap_index
    query = """
        SELECT swap_id, tx_hash, block_number, swap_index, pair_address, sender, token_in, token_out, base_value, base_value_type
        FROM swaps
        ORDER BY block_number ASC, swap_index ASC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()

    print(f"[*] Loaded {len(df)} swaps. Analyzing transaction sequences...")

    attacks = []
    grouped = df.groupby(['block_number', 'pair_address'])

    for (block, pair), group in grouped:
        if len(group) < 3:
            continue

        group = group.reset_index(drop=True)

        for i in range(len(group) - 2):
            s1, s2, s3 = group.iloc[i], group.iloc[i+1], group.iloc[i+2]

            # REFACTORED LOGIC: Extract explicit token flows for auditability
            attacker_frontrun_in = s1['token_in']
            attacker_frontrun_out = s1['token_out']

            victim_in = s2['token_in']
            victim_out = s2['token_out']

            attacker_backrun_in = s3['token_in']
            attacker_backrun_out = s3['token_out']

            # 1. Front-run and Victim must be buying the same token (Token B) with the same token (Token A)
            frontrun_match = (attacker_frontrun_in == victim_in) and (
                attacker_frontrun_out == victim_out)

            # 2. Back-run must strictly reverse the flow (Selling Token B back to Token A)
            backrun_match = (attacker_backrun_in == attacker_frontrun_out) and (
                attacker_backrun_out == attacker_frontrun_in)

            is_sandwich_pattern = frontrun_match and backrun_match

            if is_sandwich_pattern:
                # The attacker must match on ends, with a different victim in the middle
                if s1['sender'] == s3['sender'] and s1['sender'] != s2['sender']:

                    # Ensure uniform base values to prevent pricing calculation errors
                    if s1['base_value_type'] == s2['base_value_type'] == s3['base_value_type'] and pd.notna(s1['base_value_type']):

                        attacks.append({
                            'block_number': block,
                            'pair_address': pair,
                            'attacker': s1['sender'],
                            'victim': s2['sender'],
                            'frontrun_tx': s1['tx_hash'],
                            'victim_tx': s2['tx_hash'],
                            'backrun_tx': s3['tx_hash'],
                            'token_type': s1['base_value_type'],
                            'pattern': f"{str(attacker_frontrun_in)[:4]}->{str(attacker_frontrun_out)[:4]} squeeze"
                        })

    results_df = pd.DataFrame(attacks)

    if results_df.empty:
        print("[✓] Scan complete. No clean sandwich attacks detected in this dataset.")
    else:
        print(
            f"[!] ALERT: Detected {len(results_df)} potential sandwich attacks!\n")
        print(results_df.to_string(index=False))

        if export_csv:
            print("\n[*] Exporting results to CSV...")
            export_to_csv(results_df)

    return results_df


if __name__ == "__main__":
    detect_sandwich_attacks()
