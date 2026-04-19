#!/usr/bin/env python3

import argparse
import sys
from datetime import datetime
import src.database as db
from web3 import Web3

def parse_args():
    parser = argparse.ArgumentParser(
        prog="mev-detector",
        description=(
            "CLI tool for analysing, detecting and visualising "
            "Maximal Extractable Value (MEV) activity on Etherium-compatible blockchains"
        ),
    )
    #Date-based options
    parser.add_argument(
        "--date-from",
        type=str,
        help="Start date for analysis (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--date-to",
        type=str,
        help="End date for analysis (YYYY-MM-DD)",
    )

    # Month-based shorthand options
    parser.add_argument(
        "--month",
        type=str,
        help="Single month to analyse (YYYY-MM)",
    )
    parser.add_argument(
        "--month-from",
        type=str,
        help="Start month for analysis (YYYY-MM)",
    )
    parser.add_argument(
        "--month-to",
        type=str,
        help="End month for analysis (YYYY-MM)",
    )

    # Behaviour flags
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Export detected MEV events as CSV",
    )
    parser.add_argument(
        "--refresh-data",
        action="store_true",
        help="Force re-fetching blockchain data even if cached locally",
    )

    return parser.parse_args()


def validate_args(args):
    """
    Validates argument combinations and formats.
    Exits with error message on invalid input.
    """
    def parse_date(value, fmt):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            print(f"❌ Invalid date format: {value} (expected {fmt})")
            sys.exit(1)

    # Full date range
    if args.date_from or args.date_to:
        if not (args.date_from and args.date_to):
            print("❌ Both --date-from and --date-to must be provided together.")
            sys.exit(1)

        start = parse_date(args.date_from, "%Y-%m-%d")
        end = parse_date(args.date_to, "%Y-%m-%d")

        if start > end:
            print("❌ --date-from must be earlier than --date-to.")
            sys.exit(1)

    # Month Validation
    if args.month:
        parse_date(args.month, "%Y-%m")

    if args.month_from or args.month_to:
        if not (args.month_from and args.month_to):
            print("❌ Both --month-from and --month-to must be provided together.")
            sys.exit(1)

        start = parse_date(args.month_from, "%Y-%m")
        end = parse_date(args.month_to, "%Y-%m")

        if start > end:
            print("❌ month-from must be earlier than --month-to.")
            sys.exit(1)

    # Mutually exclusive time selection modes
    time_modes = sum(
        bool(x)
        for x in [
            args.date_from,
            args.month,
            args.month_from,
        ]
    )

    if time_modes > 1:
        print(
            "❌ Please specify only one time selection mode:\n"
            "   - --date-from / --date-to\n"
            "   - --month\n"
            "   - --month-from / --month-to"
        )
        sys.exit(1)

def main():
    args = parse_args()
    validate_args(args)

    # Sprint 1 behaviour: just echo configuration
    print("\n=== MEV Detector Configuration ===")

    if args.date_from:
        print(f"Date range: {args.date_from} → {args.date_to}")
    elif args.month:
        print(f"Month: {args.month}")
    elif args.month_from:
        print(f"Month range: {args.month_from} → {args.month_to}")
    else:
        print("⚠️ No date range specified (will default later?)")

    print(f"Export CSV: {'Yes' if args.export_csv else 'No'}")
    print(f"Refresh data: {'Yes' if args.refresh_data else 'No'}")

    print("\n[ :) ] CLI arguments parsed successfully.")
    print("[ :| ] Data extraction and analysis will be triggered in later sprints.\n")

    # Parse the input dates

    # Load the database
    conn = db.setup_database()

    ## TEMP TEST CODE FOR SCRUM-76 - hashed out for now
    #from web3 import Web3
    #w3 = Web3(Web3.HTTPProvider("https://eth-sepolia.g.alchemy.com/v2/{use actual token here to test}}"))
    #if not w3.is_connected():
    #    print("[!] Failed to connect to Web3")
    #    return
    #latest_block = w3.eth.block_number
    #print(f"Latest block: {latest_block}")
    ##test_block = latest_block
    #test_block = 10642737
    #print(f"[*] Running temporary test on block {test_block}")
    #db.fetch_and_store_block(w3, conn, test_block)
    #db.fetch_and_store_swaps_for_block(w3, conn, test_block)
    #conn.close()

    # Check database for date range 

    # If not complete / missing, request data for date range

    # conduct MEV detection (should return pandas dataframes)

    # convert dataframes to visualizations

    # if --export-csv flag passed in, also export to csv

if __name__ == "__main__":
    main()
