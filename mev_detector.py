#!/usr/bin/env python3

import argparse
import datetime
import os
import sys
import webbrowser
import dateutil as du
import src.database as db
import src.parsers as parse
import src.scraper as sc
from src.parsers.date_parsers import parse_date
from web3 import Web3
from src.credentials import Credentials
from src.detectors.sandwich_detector import detect_sandwich_attacks
from src.detectors.arbitrage_detector import detect_arbitrage
from src.visualizations.visualize_sandwich import save_sandwich_html
from src.visualizations.visualize_arbitrage import save_arbitrage_html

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
    parser.add_argument(
        "--max-blocks",
        type=int,
        help="Maximum number of blocks to process from the selected range",
    )

    return parser.parse_args()


def validate_args(args) -> str:
    """
    Validates argument combinations and formats.
    Print error message on invalid input.
    Exit if no valid dates passed in.
    """

    # Check if a valid date range was passed in. Only exit if no valid dates were included.
    # If multiple were included, use the most precise. Date_from > month_from > month
    valid_dates = ""

    # Full date range
    if args.date_from or args.date_to:
        # Ensure both dates are supplied and both are valid
        if not (args.date_from and args.date_to) or not (parse.is_date_valid(args.date_from, "%Y-%m-%d") and parse.is_date_valid(args.date_to, "%Y-%m-%d")):
            print("❌ Both --date-from and --date-to must be provided together and must be valid in the format YYYY-MM-DD.")
        else:
            start = parse.parse_date(args.date_from, "%Y-%m-%d")
            end = parse.parse_date(args.date_to, "%Y-%m-%d")

            if start > end:
                print("❌ --date-from must be earlier than --date-to.")
            else:
                valid_dates = "date_from"

    # Month range
    if (args.month_from or args.month_to) and valid_dates == "":
        # Ensure both dates are supplied and both are valid
        if not (args.month_from and args.month_to) or not (parse.is_date_valid(args.month_from, "%Y-%m") and parse.is_date_valid(args.month_to, "%Y-%m")):
            print("❌ Both --month-from and --month-to must be provided together and must be valid in the format YYYY-MM.")
        else:
            start = parse.parse_date(args.month_from, "%Y-%m")
            end = parse.parse_date(args.month_to, "%Y-%m")

            if start > end:
                print("❌ --month-from must be earlier than --month-to.")
            else:
                valid_dates = "month_from"

    # Month Validation
    if args.month and valid_dates == "":
        if not parse.is_date_valid(args.month, "%Y-%m"):
            print("❌ --month must be in a valid format YYYY-MM.")
        else:
            valid_dates = "month"

    if valid_dates == "":
        print(
            "❌ Please specify at least one valid time selection mode:\n"
            "   - --date-from / --date-to\n"
            "   - --month\n"
            "   - --month-from / --month-to"
        )
        sys.exit(1)

    if args.max_blocks is not None and args.max_blocks <= 0:
        print("--max-blocks must be greater than 0.")
        sys.exit(1)

    return valid_dates


def process_requested_block_data(
    w3,
    conn,
    start_timestamp: int,
    end_timestamp: int,
    start_block: int,
    end_block: int,
    refresh_data: bool = False,
    max_blocks: int | None = None,
):
    """
    SCRUM-75: Process only missing blocks unless the user requests a refresh.
    """
    requested_end_block = end_block
    if max_blocks is not None:
        requested_end_block = min(end_block, start_block + max_blocks - 1)

    data_check = conn.check_block_data_complete(
        start_timestamp,
        end_timestamp,
        expected_start_block=start_block,
        expected_end_block=requested_end_block,
    )
    if data_check["complete"] and not refresh_data:
        print(
            "[+] Database already contains the complete requested block range "
            f"({data_check['stored_block_count']} blocks)."
        )
        return False

    if not data_check["complete"]:
        missing_count = len(data_check["missing_blocks"])
        print(
            "[*] Database is missing requested block data: "
            f"{data_check['stored_block_count']}/"
            f"{data_check['expected_block_count']} blocks stored."
        )
        if missing_count:
            preview = data_check["missing_blocks"][:10]
            suffix = "..." if missing_count > len(preview) else ""
            print(f"[*] Missing blocks ({missing_count}): {preview}{suffix}")

    if refresh_data:
        sc.process_block_range(w3, conn, start_block, end_block, max_blocks=max_blocks)
    else:
        sc.process_blocks(w3, conn, data_check["missing_blocks"])

    return True


def main():
    args = parse_args()
    datetype = validate_args(args)

    # Sprint 1 behaviour: just echo configuration
    print("\n=== MEV Detector Configuration ===")

    # Initialize variables.
    start_date = datetime.datetime.now()
    end_date = datetime.datetime.now()

    match datetype:
        case "date_from":
            print(f"Date range: {args.date_from} → {args.date_to}")
            start_date = parse_date(args.date_from, "%Y-%m-%d")
            end_date = parse_date(args.date_to, "%Y-%m-%d") 
        case "month_from":
            print(f"Month range: {args.month_from} → {args.month_to}")
            start_date = parse_date(args.month_from, "%Y-%m")
            end_date = parse_date(args.month_to, "%Y-%m") 
        case "month":
            print(f"Month: {args.month}")
            start_date = parse_date(args.month, "%Y-%m")
            end_date = start_date+du.relativedelta.relativedelta(months=+1)
    
    print(f"Start date: {start_date}")
    print(f"End date: {end_date}")

    print(f"Export CSV: {'Yes' if args.export_csv else 'No'}")
    print(f"Refresh data: {'Yes' if args.refresh_data else 'No'}")
    print(f"Max blocks: {args.max_blocks if args.max_blocks is not None else 'All'}")

    print("\n[*] CLI arguments parsed successfully.")
    print("[*] Starting data extraction and analysis...\n")

    # Load the database
    conn = db.MEVDatabase()

    # A known block with a swap is test_block = 10642737, if needed


    try:
        creds = Credentials()
    except Exception as e:
        print(f"[!] Failed to load credentials: {e}")
        conn.close()
        return

    print(f"[*] Using provider: {creds.provider}")

    w3 = Web3(Web3.HTTPProvider(creds.url+creds.api_key))

    if not w3.is_connected():
        print("[!] Failed to connect to Web3")
        conn.close()
        return

    latest_block = w3.eth.block_number

    # Convert the chosen dates into Unix timestamps
    start_timestamp = int(start_date.timestamp())
    end_timestamp = int(end_date.timestamp())

    print(f"[*] Finding block range for {start_date} to {end_date}...")

    start_block = sc.get_block_by_timestamp(w3, start_timestamp)
    end_block = sc.get_block_by_timestamp(w3, end_timestamp)

    lag = latest_block - end_block
    print(f"[*] Start block: {start_block}")
    print(f"[*] End block:   {end_block} ({lag:,} blocks behind chain tip)")

    if start_block > end_block:
        print("[!] Start block is after end block. Nothing to process.")
        conn.close()
        return

    processed_blocks = process_requested_block_data(
        w3,
        conn,
        start_timestamp,
        end_timestamp,
        start_block,
        end_block,
        refresh_data=args.refresh_data,
        max_blocks=args.max_blocks,
    )

    conn.close()
    if processed_blocks:
        print("[+] Finished processing requested date range.")

    print("\n[*] Running sandwich attack detection...")
    detect_sandwich_attacks(export_csv=args.export_csv)

    print("\n[*] Running arbitrage detection...")
    detect_arbitrage(export_csv=args.export_csv)

    # After detection is done, generate both visualisations and open them.
    sandwich_path = "sandwich_attacks.html"
    arbitrage_path = "arbitrage_top10.html"

    print("\n[*] Generating sandwich attack visualisation...")
    save_sandwich_html(output_path=sandwich_path)
    print(f"[✓] Sandwich visualisation saved -> {sandwich_path}")

    print("\n[*] Generating arbitrage visualisation...")
    save_arbitrage_html(output_path=arbitrage_path)

    # Open both HTML files in the default browser.
    for path in (sandwich_path, arbitrage_path):
        if os.path.exists(path):
            webbrowser.open(os.path.abspath(path))

if __name__ == "__main__":
    main()
