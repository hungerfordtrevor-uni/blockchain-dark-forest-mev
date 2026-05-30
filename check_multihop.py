import sqlite3
import pandas as pd

# Find transactions with 3+ swaps that AREN'T in our arbitrage_events table
# — these are the candidates that got filtered out
conn = sqlite3.connect("mev_data.db")

query = """
    SELECT tx_hash, COUNT(*) as swap_count
    FROM swaps
    GROUP BY tx_hash
    HAVING COUNT(*) >= 3
    ORDER BY swap_count DESC
    LIMIT 20
"""
candidates = pd.read_sql_query(query, conn)
print("=== Transactions with 3+ swaps ===")
print(candidates.to_string())

# Now show the full swap detail for the first one
if not candidates.empty:
    sample_tx = candidates.iloc[0]['tx_hash']
    print(f"\n=== Swap detail for {sample_tx} ===")
    detail = pd.read_sql_query("""
        SELECT swap_index, sender, token_in, token_out, base_value, base_value_type
        FROM swaps WHERE tx_hash = ?
        ORDER BY swap_index ASC
    """, conn, params=(sample_tx,))
    print(detail.to_string())

conn.close()
