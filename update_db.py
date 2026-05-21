import sqlite3

conn = sqlite3.connect("mev_data.db")
cursor = conn.cursor()

try:
    cursor.execute("""
        ALTER TABLE swaps
        ADD COLUMN normalised_usd_value REAL
    """)
    print("Added normalised_usd_value")

except Exception as e:
    print(e)

try:
    cursor.execute("""
        ALTER TABLE swaps
        ADD COLUMN normalisation_status TEXT
    """)
    print("Added normalisation_status")

except Exception as e:
    print(e)

conn.commit()
conn.close()

print("Database update complete.")