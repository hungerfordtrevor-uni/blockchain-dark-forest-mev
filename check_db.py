import sqlite3
import pandas as pd

conn = sqlite3.connect("mev_data.db")

print("=== TABLES ===")
tables = pd.read_sql_query("SELECT name FROM sqlite_master WHERE type='table'", conn)
print(tables.to_string())

print("\n=== arbitrage_events ===")
try:
    df = pd.read_sql_query("SELECT * FROM arbitrage_events", conn)
    print(df.to_string())
except Exception as e:
    print(f"Error: {e}")

conn.close()
