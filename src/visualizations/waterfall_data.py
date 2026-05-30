import sqlite3
from src.database.database import DB_NAME
from src.visualizations.db_queries import get_all_arbitrage_events, get_token_flows_for_tx


def build_waterfall_data(event: dict, flows: list[dict]) -> dict:
    # Turn the raw DB rows into a list of bars for the waterfall chart.
    # Each flow row becomes one bar sized by the USD value of capital moving
    # through it (amount × price), NOT usd_net — because usd_net is zero for
    # pass-through tokens where the same amount goes in and out.
    # The final bar is always the net profit in green.

    bars = []

    if flows:
        seen_tokens = set()

        # Step 1 — find the token that actually changed hands the most in USD
        # terms.  We pick by the net difference (amount_in minus amount_out),
        # NOT by gross volume — a token that flows in and out equally (like a
        # flash-loan pass-through) has zero net change and is not interesting.
        capital_flows = [
            f for f in flows
            if f["amount_in"] > 0.01 and f["amount_out"] > 0.01
            and abs(f["amount_in"] - f["amount_out"]) > 0.0001   # skip pure pass-throughs
            and f.get("usd_price") is not None
        ]
        main_flow = max(
            capital_flows,
            key=lambda f: abs(f["amount_in"] - f["amount_out"]) * f["usd_price"]
        ) if capital_flows else None

        if main_flow:
            symbol  = main_flow["token_symbol"] or "?"
            usd_in  = main_flow["amount_in"]  * main_flow["usd_price"]
            usd_out = main_flow["amount_out"] * main_flow["usd_price"]
            seen_tokens.add(symbol)

            # Show how much capital went IN to the trade
            bars.append({
                "label":      f"{symbol}\nin",
                "value":      usd_in,
                "type":       "in",
                "is_revisit": False,
            })
            # Show how much came back OUT — the gap between in and out is
            # the loss/gain on this leg, visible as a height difference
            bars.append({
                "label":      f"{symbol}\nout",
                "value":      usd_out,
                "type":       "out",
                "is_revisit": False,
            })

        # Step 1.5 — add a "through" bar for each intermediate pass-through token.
        # These are tokens that only moved pool-to-pool (backfilled from swap data),
        # so amount_in ≈ amount_out and usd_net ≈ 0.  Showing them here is what
        # makes the bar count match num_hops in arbitrage_events.
        for flow in flows:
            symbol    = flow["token_symbol"] or "?"
            usd_price = flow.get("usd_price")
            if symbol in seen_tokens or usd_price is None:
                continue
            # Pass-through: both sides moved a real amount
            if flow["amount_in"] > 0.01 and flow["amount_out"] > 0.01:
                seen_tokens.add(symbol)
                bars.append({
                    "label":      f"{symbol}\nthrough",
                    "value":      flow["amount_in"] * usd_price,
                    "type":       "through",
                    "is_revisit": False,
                })

        # Step 2 — add a bar for every token where there was a real net gain
        # (usd_net > 0).  These are the profit sources — skip pure pass-throughs
        # where the same amount went in and out (usd_net == 0).
        for flow in flows:
            symbol  = flow["token_symbol"] or "?"
            usd_net = flow["usd_net"]

            # Skip the main leg (already shown above) and pass-throughs
            if symbol in seen_tokens or not usd_net or usd_net <= 0.01:
                continue

            is_revisit = symbol in seen_tokens
            seen_tokens.add(symbol)

            bars.append({
                "label":      f"{symbol}\ngain",
                "value":      usd_net,
                "type":       "in",        # net positive — colour it blue
                "is_revisit": is_revisit,
            })

    else:
        # No flow data in the DB — fall back to path labels with a rough
        # capital estimate so the chart still renders something useful.
        hop_labels = [h.strip() for h in event["path"].split("->")]
        capital    = abs(event["profit_usd"]) * 10
        seen_tokens = set()
        for label in hop_labels:
            is_revisit = label in seen_tokens
            seen_tokens.add(label)
            bars.append({
                "label":      f"{label}\nin",
                "value":      capital,
                "type":       "in",
                "is_revisit": is_revisit,
            })

    # Always add the profit bar last — this is the punchline of the chart.
    bars.append({
        "label":      "Net\nProfit",
        "value":      abs(event["profit_usd"]),
        "type":       "profit",
        "is_revisit": False,
    })

    return {
        "bars":  bars,
        "event": event,
    }


def _is_revisit(token_label: str, existing_bars: list[dict]) -> bool:
    # Check whether this token has already appeared in a previous bar.
    # If it has, we flag it so the chart can highlight it in orange —
    # making loops immediately visible to the viewer.
    seen_tokens = {b["label"].split("\n")[-1].replace(" in", "").replace(" out", "").strip()
                   for b in existing_bars}
    token_clean = token_label.strip()
    return token_clean in seen_tokens


def load_waterfall_data_for_tx(tx_hash: str) -> dict | None:
    # Convenience one-liner: open the DB, find the event, build the bar data.
    conn = sqlite3.connect(DB_NAME)
    try:
        events = get_all_arbitrage_events(conn)
        match  = next((e for e in events if e["tx_hash"] == tx_hash), None)
        if match is None:
            return None
        flows = get_token_flows_for_tx(conn, tx_hash)
        return build_waterfall_data(match, flows)
    finally:
        conn.close()
