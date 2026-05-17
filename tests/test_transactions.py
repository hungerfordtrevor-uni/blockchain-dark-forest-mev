import sqlite3
from src.database.database import MEVDatabase
from src.transformers.value_normaliser import (
    normalise_transaction_swaps,
    calculate_transaction_usd_total,
)

# Connect to the SQLite database
conn = sqlite3.connect("mev_data.db")
db = MEVDatabase()

# Return rows as dictionaries instead of tuples
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

# Example transaction hash containing multiple swaps
tx_hash = "7876e4e6062356ce5427fdca55d530764503c515b30a04021c7d1c12b361e24f"

# Retrieve all swaps belonging to the transaction
cursor.execute(
    """
    SELECT *
    FROM swaps
    WHERE tx_hash = ?
    """,
    (tx_hash,)
)

# Convert SQLite rows into normal Python dictionaries
rows = cursor.fetchall()

swaps = [dict(row) for row in rows]

# Display original swap data from database
print("RAW SWAPS")

for swap in swaps:
    print(
        f"{swap['base_value_type']} | "
        f"base_value={swap['base_value']} | "
        f"token_in={swap['token_in']} | "
        f"token_out={swap['token_out']}"
    )

print()

# Normalise native swap values into USD where possible
normalised = normalise_transaction_swaps(swaps)

# Write normalised values back into database
for swap in normalised:
    db.update_swap_normalisation(
        swap_id=swap["swap_id"],
        normalised_usd_value=swap.get("normalised_usd_value"),
        normalisation_status=swap.get("normalisation_status", "unknown")
    )

# Display swaps after value normalisation
print("NORMALISED SWAPS")

for swap in normalised:
    print(
        f"{swap['base_value_type']} | "
        f"base_value={swap['base_value']} | "
        f"normalised={swap.get('normalised_usd_value')} | "
        f"status={swap.get('normalisation_status')}"
    )

print()

# Calculate total USD value across all swaps in transaction
total = calculate_transaction_usd_total(normalised)

# Display final aggregated transaction value
print("TOTAL USD VALUE")
print(total)