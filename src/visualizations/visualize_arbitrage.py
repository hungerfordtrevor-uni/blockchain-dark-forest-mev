"""
Entry point for the arbitrage flow diagram visualisation.

Usage:
    # Save a page showing the top 10 most profitable events with a dropdown
    python -m src.visualizations.visualize_arbitrage --save output.html

    # Show a specific transaction by hash
    python -m src.visualizations.visualize_arbitrage --tx 0xabc123... --save output.html

    # Change how many top events appear in the dropdown (default: 10)
    python -m src.visualizations.visualize_arbitrage --top 20 --save output.html
"""

import argparse
import sqlite3

from src.database.database import DB_NAME
from src.visualizations.db_queries import get_all_arbitrage_events, get_swap_hops_for_tx
from src.visualizations.flow_diagram import build_flow_card_html
from src.visualizations.chart import show_waterfall, save_waterfall_html, save_top10_html


def save_arbitrage_html(output_path: str = "arbitrage_top10.html") -> None:
    """Build flow cards for all arbitrage events and save to an HTML file."""
    conn = sqlite3.connect(DB_NAME)
    try:
        events = get_all_arbitrage_events(conn)
        if not events:
            print("[!] No arbitrage events found — skipping visualisation.")
            return

        print(f"[*] Building flow diagrams for {len(events)} arbitrage event(s)...")
        flow_cards = []
        for i, event in enumerate(events):
            print(f"  [{i+1}/{len(events)}] {event['tx_hash'][:16]}... ${event['profit_usd']:,.2f}")
            hops = get_swap_hops_for_tx(conn, event["tx_hash"],
                       event.get("swap_index_start"), event.get("swap_index_end"))
            flow_cards.append({"html": build_flow_card_html(event, hops), "event": event})

        save_top10_html(flow_cards, output_path)
        print(f"[✓] Saved arbitrage visualisation -> {output_path}")
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Visualise arbitrage events as hop-by-hop flow diagrams.")
    parser.add_argument("--tx",   type=str,             help="Single transaction hash to visualise")
    parser.add_argument("--save", type=str,             help="Output HTML file path")
    parser.add_argument("--top",  type=int, default=10, help="Number of top events in the dropdown (default: 10)")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_NAME)

    try:
        events = get_all_arbitrage_events(conn)

        if not events:
            print("No arbitrage events found in the database. Run the arbitrage detector first.")
            return

        if args.tx:
            # Single-transaction mode — build and show/save one card
            event = next((e for e in events if e["tx_hash"] == args.tx), None)
            if event is None:
                print(f"Transaction {args.tx} not found in arbitrage_events.")
                return

            print(f"  Pattern  : {event['pattern']}")
            print(f"  Path     : {event['path']}")
            print(f"  Profit   : ${event['profit_usd']:,.2f}")
            print(f"  Etherscan: https://etherscan.io/tx/{event['tx_hash']}")

            hops      = get_swap_hops_for_tx(conn, event["tx_hash"],
                            event.get("swap_index_start"), event.get("swap_index_end"))
            flow_card = {"html": build_flow_card_html(event, hops), "event": event}

            if args.save:
                save_waterfall_html(flow_card, args.save)
            else:
                show_waterfall(flow_card)

        else:
            # Build cards for ALL events so the hop filter has enough to pick
            # the top 10 per hop count client-side.  --top is ignored here
            # because filtering happens in the browser, not in Python.
            print(f"Building {len(events)} event cards...")

            flow_cards = []
            for i, event in enumerate(events):
                print(f"  [{i+1}/{len(events)}] {event['tx_hash'][:16]}... ${event['profit_usd']:,.2f}")
                hops = get_swap_hops_for_tx(conn, event["tx_hash"],
                           event.get("swap_index_start"), event.get("swap_index_end"))
                flow_cards.append({"html": build_flow_card_html(event, hops), "event": event})

            output = args.save or "arbitrage_top10.html"
            save_top10_html(flow_cards, output)

    finally:
        # Always close the DB connection cleanly
        conn.close()


if __name__ == "__main__":
    main()
