from datetime import datetime, timedelta
import random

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

timestamp = 1700000000

print("\n--- Testing single block lookup ---")
print("Starting block search...")

block = get_block_by_timestamp(w3, timestamp)

print(f"Block for timestamp {timestamp}: {block}")

# verify timestamp match
block_data = w3.eth.get_block(block)

block_date = datetime.fromtimestamp(block_data.timestamp)

print(f"Block timestamp: {block_data.timestamp}")
print(f"Readable date: {block_date.strftime('%d-%m-%Y %H:%M:%S')}")


# Test 2: Random range search

print("\n--- Testing random block ranges ---")

start_base = datetime(2022, 1, 1)

test_ranges = []

# generate 3 random date ranges
for _ in range(3):

    random_days = random.randint(0, 700)

    start_date = start_base + timedelta(days=random_days)

    # random range between 1 and 3 days
    end_date = start_date + timedelta(days=random.randint(1, 3))

    test_ranges.append((start_date, end_date))


for start_date, end_date in test_ranges:

    print("\n--- Testing block range ---")

    print(
        f"Input: "
        f"{start_date.strftime('%d-%m-%Y')} "
        f"to "
        f"{end_date.strftime('%d-%m-%Y')}"
    )

    start_block, end_block = get_block_range_for_dates(
        w3,
        start_date,
        end_date
    )

    # fetch block data
    start_block_data = w3.eth.get_block(start_block)
    end_block_data = w3.eth.get_block(end_block)

    # convert timestamps into readable dates
    start_date_str = datetime.fromtimestamp(
        start_block_data.timestamp
    ).strftime("%d-%m-%Y %H:%M:%S")

    end_date_str = datetime.fromtimestamp(
        end_block_data.timestamp
    ).strftime("%d-%m-%Y %H:%M:%S")

    print(f"Start block: {start_block} ({start_date_str})")
    print(f"End block:   {end_block} ({end_date_str})")

    # sanity check
    if start_block < end_block:
        print("Range looks valid")
    else:
        print("Range is incorrect")