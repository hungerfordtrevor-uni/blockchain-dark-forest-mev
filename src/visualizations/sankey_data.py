import sqlite3
from src.database.database import DB_NAME


def get_all_arbitrage_events(conn: sqlite3.Connection) -> list[dict]:
    # Pull every detected arbitrage event out of the database so we can
    # show them in the visualisation picker.
    cursor = conn.cursor()
    cursor.execute('''
        SELECT tx_hash, block_number, sender, path, num_hops, profit_usd, token_type, pattern
        FROM arbitrage_events
        ORDER BY profit_usd DESC
    ''')
    rows = cursor.fetchall()

    return [
        {
            "tx_hash":      row[0],
            "block_number": row[1],
            "sender":       row[2],
            "path":         row[3],   # comma-separated token symbols, e.g. "WETH > USDC > WETH"
            "num_hops":     row[4],
            "profit_usd":   row[5],
            "token_type":   row[6],
            "pattern":      row[7],
        }
        for row in rows
    ]


def get_token_flows_for_tx(conn: sqlite3.Connection, tx_hash: str) -> list[dict]:
    # For a single transaction, fetch how much of each token moved in and out
    # at each address involved.  This is the raw material for the Sankey flows.
    cursor = conn.cursor()
    cursor.execute('''
        SELECT address, token_symbol, amount_in, amount_out, usd_net
        FROM transaction_token_flows
        WHERE tx_hash = ?
        ORDER BY id ASC
    ''', (tx_hash,))
    rows = cursor.fetchall()

    return [
        {
            "address":      row[0],
            "token_symbol": row[1],
            "amount_in":    float(row[2]) if row[2] is not None else 0.0,
            "amount_out":   float(row[3]) if row[3] is not None else 0.0,
            # usd_net is negative when money left this address, positive when it arrived
            "usd_net":      float(row[4]) if row[4] is not None else 0.0,
        }
        for row in rows
    ]


def build_sankey_data(event: dict, flows: list[dict]) -> dict:
    # Turn the raw database rows into the node/link format that Plotly's
    # Sankey chart expects.  Each unique token+address pair becomes a node,
    # and each transfer between two of those nodes becomes a link whose
    # thickness represents USD value.

    # Parse the token path stored as "WETH > USDC > WETH" into a list of steps
    hop_labels = [h.strip() for h in event["path"].split(">")]

    # Build a deduplicated list of node labels — these become the columns in
    # the diagram.  We use the hop index to distinguish the same token
    # appearing at the start and end (e.g. WETH in, WETH out).
    node_labels = []
    for i, label in enumerate(hop_labels):
        # Suffix repeated tokens with their position so the start and end
        # nodes look distinct even when the token is the same.
        display = label if i == 0 else f"{label} ({i})"
        node_labels.append(display)

    # Build the links: each consecutive pair of nodes in the hop path gets
    # one link.  The width of that link is the USD profit_usd divided evenly
    # across hops — a rough proxy until per-hop USD values are available.
    num_links = len(hop_labels) - 1
    value_per_hop = abs(event["profit_usd"]) / num_links if num_links > 0 else abs(event["profit_usd"])

    sources = []
    targets = []
    values  = []
    link_labels = []

    for i in range(num_links):
        sources.append(i)
        targets.append(i + 1)
        values.append(value_per_hop)
        link_labels.append(f"${value_per_hop:,.2f}")

    return {
        "node_labels": node_labels,
        "sources":     sources,
        "targets":     targets,
        "values":      values,
        "link_labels": link_labels,
        # Pass through the event metadata so the chart layer can display it
        "event":       event,
    }


def load_sankey_data_for_tx(tx_hash: str) -> dict | None:
    # Convenience function: open the database, find the event, and return
    # everything the chart needs in one call.
    conn = sqlite3.connect(DB_NAME)
    try:
        events = get_all_arbitrage_events(conn)
        match = next((e for e in events if e["tx_hash"] == tx_hash), None)
        if match is None:
            return None

        flows = get_token_flows_for_tx(conn, tx_hash)
        return build_sankey_data(match, flows)
    finally:
        conn.close()
