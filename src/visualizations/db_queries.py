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
               frontrun_tx, victim_tx, backrun_tx, token_type, pattern,
               victim_amount_in, victim_amount_out
        FROM sandwich_events
        ORDER BY block_number DESC
    ''')
    rows = cursor.fetchall()

    return [
        {
            "id":                row[0],
            "block_number":      row[1],
            "pair_address":      row[2],
            "attacker":          row[3],
            "victim":            row[4],
            "frontrun_tx":       row[5],
            "victim_tx":         row[6],
            "backrun_tx":        row[7],
            "token_type":        row[8],
            "pattern":           row[9],
            "victim_amount_in":  row[10],
            "victim_amount_out": row[11],
        }
        for row in rows
    ]


def get_sandwich_financials(conn: sqlite3.Connection, event: dict) -> dict:
    # For one sandwich attack, calculate the key money numbers needed for the Sankey:
    #   - frontrun_value:   how much the attacker put in on the frontrun (base_value)
    #   - victim_value:     how much the victim put in (base_value, normalised)
    #   - backrun_value:    how much the attacker got back on the backrun (base_value)
    #   - attacker_profit:  backrun minus frontrun
    #   - victim_amount_in:  raw token amount the victim sent (stored at detection time)
    #   - victim_amount_out: raw token amount the victim received (stored at detection time)
    #   - victim_loss:      true slippage the victim ate, calculated from the pre-attack
    #                       exchange rate implied by the frontrun swap
    cursor = conn.cursor()

    pair = event["pair_address"]

    def fetch_swap_value(tx_hash: str) -> float | None:
        # base_value is the normalised dollar/ETH amount from the scraper — the
        # closest thing we have to "how much was this swap worth" without live prices.
        # Filter by pair_address so multi-hop transactions don't pull a value from
        # a different pool's leg instead of the one that was actually squeezed.
        cursor.execute('''
            SELECT base_value FROM swaps
            WHERE tx_hash = ? AND pair_address = ?
            ORDER BY swap_index ASC
            LIMIT 1
        ''', (tx_hash, pair))
        row = cursor.fetchone()
        return float(row[0]) if row and row[0] is not None else None

    def fetch_pair_swap_detail(tx_hash: str) -> dict | None:
        # Fetch raw swap amounts and direction role for a transaction's leg in the
        # squeezed pair.  Filtering by pair_address is essential for multi-hop
        # transactions — without it, LIMIT 1 grabs a different pool's swap entirely.
        cursor.execute('''
            SELECT amount_in, amount_out, base_value_role
            FROM swaps
            WHERE tx_hash = ? AND pair_address = ?
            ORDER BY swap_index ASC
            LIMIT 1
        ''', (tx_hash, pair))
        row = cursor.fetchone()
        if not row or row[0] is None or row[1] is None:
            return None
        return {
            "amount_in":       float(row[0]),
            "amount_out":      float(row[1]),
            "base_value_role": row[2],
        }

    frontrun_val = fetch_swap_value(event["frontrun_tx"])
    victim_val   = fetch_swap_value(event["victim_tx"])
    backrun_val  = fetch_swap_value(event["backrun_tx"])

    frontrun_detail = fetch_pair_swap_detail(event["frontrun_tx"])
    backrun_detail  = fetch_pair_swap_detail(event["backrun_tx"])

    # attacker_capital: total base-denomination value the attacker deployed into the
    # squeezed pair — frontrun input PLUS any extra capital injected in the backrun.
    #
    # Some attackers bundle unrelated trades into the same backrun transaction, sending
    # more tokens into the squeezed pair than they received from the frontrun.  Using
    # only frontrun_val understates their capital, making attacker_profit look enormous.
    #
    # To correct this we measure the extra tokens the backrun sent into the pair beyond
    # what the frontrun extracted, then convert at the pre-attack rate (frontrun ratio)
    # to get a base-denomination cost for that extra capital.
    #
    # Example (USDC/WETH pair):
    #   frontrun:  2.42 USDC → 0.00114 WETH   (rate: 2119 USDC/WETH)
    #   backrun:   0.03216 WETH → 67.98 USDC
    #   extra WETH injected = 0.03216 - 0.00114 = 0.03102 WETH
    #   extra capital (USDC) = 0.03102 × 2119 = 65.73 USDC
    #   true attacker_capital = 2.42 + 65.73 = 68.15 USDC
    #   true attacker_profit  = 67.98 - 68.15 = -0.17 USDC  (near-zero, as expected)
    attacker_capital = frontrun_val  # default — no bundled capital detected

    if (frontrun_detail is not None
            and backrun_detail is not None
            and frontrun_detail["amount_in"] > 0
            and frontrun_detail["amount_out"] > 0):

        fr_out = frontrun_detail["amount_out"]  # tokens attacker extracted from frontrun
        br_in  = backrun_detail["amount_in"]    # tokens attacker put back in backrun

        extra_tokens = br_in - fr_out
        if extra_tokens > 0 and frontrun_val is not None:
            # Convert extra tokens to base units using the pre-attack exchange rate.
            # rate = base paid per token received (frontrun_in / frontrun_out)
            pre_attack_rate = frontrun_detail["amount_in"] / fr_out
            extra_capital_base = extra_tokens * pre_attack_rate
            attacker_capital = frontrun_val + extra_capital_base

    if attacker_capital is not None and backrun_val is not None:
        attacker_profit = backrun_val - attacker_capital
    else:
        attacker_profit = None

    # Pull the stored victim amounts captured at detection time.
    # These are decimal-normalised token quantities (not USD/ETH), so the Sankey
    # can show the actual tokens the victim sent and received.
    raw_victim_in  = event.get("victim_amount_in")
    raw_victim_out = event.get("victim_amount_out")
    victim_amount_in  = float(raw_victim_in)  if raw_victim_in  is not None else None
    victim_amount_out = float(raw_victim_out) if raw_victim_out is not None else None

    # victim_loss: ETH-equivalent slippage the victim suffered.
    #
    # We estimate the "fair" (pre-attack) exchange rate from the frontrun swap —
    # the attacker traded just before the victim, so the frontrun's price is the
    # best available signal for what the victim SHOULD have received.
    #
    # For WETH→Token attacks (base_value_role = 'in'):
    #   pre_attack_rate = frontrun_amount_out / frontrun_amount_in  (tokens per ETH)
    #   fair victim tokens = victim_amount_in * pre_attack_rate
    #   slippage (ETH) = victim_amount_in - victim_amount_out / pre_attack_rate
    #                  = victim_amount_in - victim_amount_out * fr_in / fr_out
    #
    # For Token→WETH attacks (base_value_role = 'out'):
    #   pre_attack_rate = frontrun_amount_out / frontrun_amount_in  (ETH per token)
    #   fair victim ETH = victim_amount_in * pre_attack_rate
    #   slippage (ETH) = fair_victim_eth - victim_amount_out
    #
    # Both directions produce a slippage figure in the same base denomination as
    # victim_value, so the Sankey bands remain directly comparable.
    victim_loss = None

    if (frontrun_detail is not None
            and victim_amount_in is not None
            and victim_amount_out is not None
            and victim_val is not None
            and frontrun_detail["amount_in"] > 0
            and frontrun_detail["amount_out"] > 0):

        fr_in   = frontrun_detail["amount_in"]
        fr_out  = frontrun_detail["amount_out"]
        role    = frontrun_detail["base_value_role"]

        if role == "in":
            # Native/stable is the input — both attacker and victim traded it in.
            # rate = tokens received per unit of base paid (e.g. tokens per ETH)
            rate = fr_out / fr_in
            if rate > 0:
                # How many base units would buy the tokens the victim actually received
                victim_received_base = victim_amount_out / rate
                victim_loss = max(victim_val - victim_received_base, 0.0)

        elif role == "out":
            # Native/stable is the output — attacker and victim both received it.
            # rate = base units received per token sold (e.g. ETH per token)
            rate = fr_out / fr_in
            fair_victim_out = victim_amount_in * rate
            victim_loss = max(fair_victim_out - victim_amount_out, 0.0)

    return {
        "frontrun_value":    frontrun_val,
        "victim_value":      victim_val,
        "backrun_value":     backrun_val,
        "attacker_capital":  attacker_capital,   # frontrun + any extra bundled capital
        "attacker_profit":   attacker_profit,
        "victim_amount_in":  victim_amount_in,
        "victim_amount_out": victim_amount_out,
        "victim_loss":       victim_loss,
        "token_type":        event["token_type"],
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
