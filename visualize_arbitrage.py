"""
Entry point for the arbitrage waterfall visualisation.

Usage:
    # Save a page showing the top 10 most profitable events with a dropdown
    python visualize_arbitrage.py --save output.html

    # Show a specific transaction by hash
    python visualize_arbitrage.py --tx 0xabc123... --save output.html

    # Change how many top events appear in the dropdown (default: 10)
    python visualize_arbitrage.py --top 20 --save output.html
"""

import argparse
import sqlite3

from src.database.database import DB_NAME
from src.visualizations.db_queries import get_all_arbitrage_events, get_token_flows_for_tx
from src.visualizations.waterfall_data import build_waterfall_data
from src.visualizations.waterfall_chart import show_waterfall, save_waterfall_html, save_top10_html


def main():
    parser = argparse.ArgumentParser(description="Visualise arbitrage events as waterfall charts.")
    parser.add_argument("--tx",   type=str,           help="Single transaction hash to visualise")
    parser.add_argument("--save", type=str,           help="Output HTML file path")
    parser.add_argument("--top",  type=int, default=10, help="Number of top events to include in the dropdown (default: 10)")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_NAME)

    try:
        events = get_all_arbitrage_events(conn)

        if not events:
            print("No arbitrage events found in the database. Run the arbitrage detector first.")
            return

        if args.tx:
            # Single-transaction mode — show just the one event
            event = next((e for e in events if e["tx_hash"] == args.tx), None)
            if event is None:
                print(f"Transaction {args.tx} not found in arbitrage_events.")
                return

            print(f"  Pattern  : {event['pattern']}")
            print(f"  Path     : {event['path']}")
            print(f"  Profit   : ${event['profit_usd']:,.2f}")
            print(f"  Etherscan: https://etherscan.io/tx/{event['tx_hash']}")

            flows          = get_token_flows_for_tx(conn, event["tx_hash"])
            waterfall_data = build_waterfall_data(event, flows)

            if args.save:
                save_waterfall_html(waterfall_data, args.save)
            else:
                show_waterfall(waterfall_data)

        else:
            # Top-N mode — build a dropdown page with the most profitable events
            top_events = events[:args.top]
            print(f"Building top-{len(top_events)} events page...")

            waterfall_data_list = []
            for i, event in enumerate(top_events):
                print(f"  [{i+1}/{len(top_events)}] {event['tx_hash'][:16]}... ${event['profit_usd']:,.2f}")
                flows = get_token_flows_for_tx(conn, event["tx_hash"])
                waterfall_data_list.append(build_waterfall_data(event, flows))

            output = args.save or "arbitrage_top10.html"
            save_top10_html(waterfall_data_list, output)

    finally:
        # Always close the DB connection cleanly
        conn.close()


if __name__ == "__main__":
    main()
