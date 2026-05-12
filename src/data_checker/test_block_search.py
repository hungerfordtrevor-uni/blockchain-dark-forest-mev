from datetime import datetime
from web3 import Web3

from src.credentials import Credentials
from src.data_checker import get_block_by_timestamp, get_block_range_for_dates

print("Running test...")

# load credentials
creds = Credentials()

# build Web3 connection
w3 = Web3(Web3.HTTPProvider(creds.url))

print("Connected:", w3.is_connected())

if not w3.is_connected():
    raise Exception("Web3 connection failed")

# Test 1: Single timestamp search

timestamp = 1700000000  # example timestamp

print("\n--- Testing single block lookup ---")
print("Starting block search...")

block = get_block_by_timestamp(w3, timestamp)
print(f"Block for timestamp {timestamp}: {block}")

# verify timestamp match
block_data = w3.eth.get_block(block)
print(f"Block timestamp: {block_data.timestamp}")


# Test 2: Range search (SCRUM-73)

test_ranges = [
    (datetime(2023, 11, 14), datetime(2023, 11, 15)),
    (datetime(2023, 1, 1), datetime(2023, 1, 2)),
    (datetime(2022, 6, 1), datetime(2022, 6, 3)),
]

for start_date, end_date in test_ranges:
    print("\n--- Testing block range ---")
    print(f"Input: {start_date.strftime('%d-%m-%Y')} to {end_date.strftime('%d-%m-%Y')}")

    start_block, end_block = get_block_range_for_dates(w3, start_date, end_date)

    # convert timestamps to readable dates (no timezone shown)
    start_block_data = w3.eth.get_block(start_block)
    end_block_data = w3.eth.get_block(end_block)

    start_date_str = datetime.fromtimestamp(start_block_data.timestamp).strftime("%d-%m-%Y")
    end_date_str = datetime.fromtimestamp(end_block_data.timestamp).strftime("%d-%m-%Y")

    print(f"Start block: {start_block} ({start_date_str})")
    print(f"End block:   {end_block} ({end_date_str})")

    # sanity check
    if start_block < end_block:
        print("Range looks valid")
    else:
        print("Range is incorrect")