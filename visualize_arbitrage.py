"""
Entry point for the arbitrage Sankey visualisation.

Usage:
    # Show the most profitable arbitrage event found in the DB
    python visualize_arbitrage.py

    # Show a specific transaction by hash
    python visualize_arbitrage.py --tx 0xabc123...

    # Save to an HTML file instead of opening the browser
    python visualize_arbitrage.py --save output.html
"""

import argparse
import sqlite3

from src.database.database import DB_NAME
from src.visualizations.sankey_data import get_all_arbitrage_events, build_sankey_data, get_token_flows_for_tx
from src.visualizations.sankey_chart import show_sankey, save_sankey_html


def main():
    parser = argparse.ArgumentParser(description="Visualise an arbitrage event as a Sankey diagram.")
    parser.add_argument("--tx",   type=str, help="Transaction hash to visualise (default: most profitable in DB)")
    parser.add_argument("--save", type=str, help="Save the chart to this HTML file instead of opening the browser")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_NAME)

    try:
        # Grab all events so we can either pick one by hash or default to the top result
        events = get_all_arbitrage_events(conn)

        if not events:
            print("No arbitrage events found in the database. Run the arbitrage detector first.")
            return

        if args.tx:
            # Find the specific transaction the user asked for
            event = next((e for e in events if e["tx_hash"] == args.tx), None)
            if event is None:
                print(f"Transaction {args.tx} not found in arbitrage_events.")
                return
        else:
            # Default to the single most profitable event — good for a quick look
            event = events[0]
            print(f"No --tx supplied. Showing most profitable event: {event['tx_hash']}")

        print(f"  Pattern  : {event['pattern']}")
        print(f"  Path     : {event['path']}")
        print(f"  Profit   : ${event['profit_usd']:,.2f}")
        print(f"  Etherscan: https://etherscan.io/tx/{event['tx_hash']}")

        # Pull the per-hop token flow data for this transaction
        flows = get_token_flows_for_tx(conn, event["tx_hash"])

        # Shape everything into the format the chart expects
        sankey_data = build_sankey_data(event, flows)

    finally:
        # Always close the DB connection, even if something goes wrong above
        conn.close()

    if args.save:
        save_sankey_html(sankey_data, args.save)
    else:
        # Open the interactive chart straight in the default browser
        show_sankey(sankey_data)


if __name__ == "__main__":
    main()
