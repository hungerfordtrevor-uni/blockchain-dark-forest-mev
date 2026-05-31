import sqlite3


def get_all_arbitrage_events(conn: sqlite3.Connection) -> list[dict]:
    # Pull every detected arbitrage event out of the database so we can
    # show them in the visualisation picker, sorted by biggest profit first.
    cursor = conn.cursor()
    cursor.execute('''
        SELECT ae.tx_hash, ae.block_number, ae.sender, ae.path, ae.num_hops,
               ae.profit_usd, ae.token_type, ae.pattern,
               ae.swap_index_start, ae.swap_index_end,
               b.block_timestamp
        FROM arbitrage_events ae
        LEFT JOIN blocks b ON b.block_number = ae.block_number
        ORDER BY ae.profit_usd DESC
    ''')
    rows = cursor.fetchall()

    return [
        {
            "tx_hash":           row[0],
            "block_number":      row[1],
            "sender":            row[2],
            "path":              row[3],
            "num_hops":          row[4],
            "profit_usd":        row[5],
            "token_type":        row[6],
            "pattern":           row[7],
            "swap_index_start":  row[8],
            "swap_index_end":    row[9],
            "block_timestamp":   row[10],
        }
        for row in rows
    ]


def get_swap_hops_for_tx(
    conn: sqlite3.Connection,
    tx_hash: str,
    swap_index_start: int | None = None,
    swap_index_end:   int | None = None,
) -> list[dict]:
    # For a single transaction, fetch each individual swap in execution order.
    # swap_index_start / swap_index_end narrow the results to just the swaps
    # that belong to one detected loop — without these, a tx with two back-to-back
    # loops would show all swaps from both loops mixed together.
    cursor = conn.cursor()

    # First build a symbol lookup so we can show "WETH" instead of "0xC02a..."
    # We pull this from transaction_token_flows which already has the symbols resolved.
    cursor.execute('''
        SELECT DISTINCT token_address, token_symbol
        FROM transaction_token_flows
        WHERE tx_hash = ? AND token_symbol IS NOT NULL
    ''', (tx_hash,))
    symbol_map = {row[0].lower(): row[1] for row in cursor.fetchall()}

    # If we have a known swap range for this loop, filter to only those swaps.
    # Otherwise fall back to all swaps in the transaction.
    if swap_index_start is not None and swap_index_end is not None:
        cursor.execute('''
            SELECT swap_index, token_in, token_out, amount_in, amount_out, protocol
            FROM swaps
            WHERE tx_hash = ?
              AND swap_index >= ? AND swap_index <= ?
            ORDER BY swap_index ASC
        ''', (tx_hash, swap_index_start, swap_index_end))
    else:
        cursor.execute('''
            SELECT swap_index, token_in, token_out, amount_in, amount_out, protocol
            FROM swaps
            WHERE tx_hash = ?
            ORDER BY swap_index ASC
        ''', (tx_hash,))
    rows = cursor.fetchall()

    hops = []
    for row in rows:
        swap_index, token_in, token_out, amount_in, amount_out, protocol = row
        # Fall back to a shortened address if no symbol found in the lookup
        in_sym  = symbol_map.get(token_in.lower(),  token_in[:6]  + "...")
        out_sym = symbol_map.get(token_out.lower(), token_out[:6] + "...")
        hops.append({
            "swap_index":       swap_index,
            "token_in_symbol":  in_sym,
            "token_out_symbol": out_sym,
            "amount_in":        float(amount_in)  if amount_in  else 0.0,
            "amount_out":       float(amount_out) if amount_out else 0.0,
            # protocol is the exchange name (e.g. "uniswap_v2") — cleaned up for display
            "protocol":         (protocol or "Unknown DEX").replace("_", " ").title(),
        })

    return hops


def get_all_sandwich_events(conn: sqlite3.Connection) -> list[dict]:
    # Pull every detected sandwich attack from the database so we can show
    # them in the visualisation picker, sorted by most recent block first.
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, block_number, pair_address, attacker, victim,
               frontrun_tx, victim_tx, backrun_tx, token_type, pattern
        FROM sandwich_events
        ORDER BY block_number DESC
    ''')
    rows = cursor.fetchall()

    return [
        {
            "id":           row[0],
            "block_number": row[1],
            "pair_address": row[2],
            "attacker":     row[3],
            "victim":       row[4],
            "frontrun_tx":  row[5],
            "victim_tx":    row[6],
            "backrun_tx":   row[7],
            "token_type":   row[8],
            "pattern":      row[9],
        }
        for row in rows
    ]


def get_sandwich_financials(conn: sqlite3.Connection, event: dict) -> dict:
    # For one sandwich attack, look up the three individual swap transactions
    # and calculate the key money numbers:
    #   - victim_in:      how much the victim put into the trade (in USD)
    #   - victim_out:     how much the victim got back out (in USD)
    #   - victim_loss:    the difference — what the attack cost them
    #   - attacker_profit: how much the attacker made by squeezing either side
    #
    # We use base_value from the swaps table, which is already normalised to
    # a consistent unit (USD or ETH) so the numbers are directly comparable.
    cursor = conn.cursor()

    def fetch_swap_value(tx_hash: str) -> float | None:
        # For a given transaction hash, get the base_value of the first swap
        # that belongs to it.  base_value is the normalised dollar/ETH amount
        # stored by the scraper — it's the closest thing we have to "how much
        # was this swap worth" without needing live price data.
        cursor.execute('''
            SELECT base_value FROM swaps
            WHERE tx_hash = ?
            ORDER BY swap_index ASC
            LIMIT 1
        ''', (tx_hash,))
        row = cursor.fetchone()
        return float(row[0]) if row and row[0] is not None else None

    frontrun_val = fetch_swap_value(event["frontrun_tx"])
    victim_val   = fetch_swap_value(event["victim_tx"])
    backrun_val  = fetch_swap_value(event["backrun_tx"])

    # The attacker's profit is the difference between what they got back on the
    # backrun and what they spent on the frontrun.  If either value is missing
    # we can't calculate it, so we return None to signal "no data available".
    if frontrun_val is not None and backrun_val is not None:
        attacker_profit = backrun_val - frontrun_val
    else:
        attacker_profit = None

    # The victim loss is the gap between what they put in and what they got out.
    # A positive number means they received less than they paid — which is the
    # whole point of the attack.
    if victim_val is not None and backrun_val is not None:
        # We approximate victim_out as what the backrun collected, since the
        # attacker's backrun captures the slippage the victim was forced to eat.
        victim_loss = victim_val - backrun_val if backrun_val < victim_val else 0.0
    else:
        victim_loss = None

    return {
        "frontrun_value":  frontrun_val,
        "victim_value":    victim_val,
        "backrun_value":   backrun_val,
        "attacker_profit": attacker_profit,
        "victim_loss":     victim_loss,
        "token_type":      event["token_type"],
    }


def get_token_flows_for_tx(conn: sqlite3.Connection, tx_hash: str) -> list[dict]:
    # For a single transaction, fetch how much of each token moved in and out
    # at each address involved.  This is the raw material for the waterfall bars.
    cursor = conn.cursor()
    cursor.execute('''
        SELECT address, token_symbol, amount_in, amount_out, usd_net, usd_price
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
            # usd_net is only non-zero where there's an actual gain or loss —
            # pass-through tokens (same amount in and out) will be zero here.
            "usd_net":      float(row[4]) if row[4] is not None else 0.0,
            # usd_price lets us convert raw token quantities into dollar values.
            # None is kept as None so callers can distinguish "no price available"
            # from a genuine $1 price (which would be a coincidence, not a default).
            "usd_price":    float(row[5]) if row[5] is not None else None,
        }
        for row in rows
    ]
