from collections import defaultdict
from src.database.database import MEVDatabase


def compute_transaction_flows(
    receipt: dict,
    bot_address: str,
    conn: MEVDatabase,
) -> dict:
    """
    Scan all ERC-20 Transfer logs in a receipt to compute
    net token flows for a given address (the MEV bot/router).
    
    Returns a dict ready to pass to conn.insert_transaction_flows().
    """
    flows = dict()

    return flows
