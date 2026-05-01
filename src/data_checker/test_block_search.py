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

print("\n--- Testing block range ---")
start_date = datetime(2023, 11, 14)
end_date = datetime(2023, 11, 15)
start_block, end_block = get_block_range_for_dates(w3, start_date, end_date)

print(f"Start block: {start_block}")
print(f"End block: {end_block}")

# sanity check
if start_block < end_block:
    print("Range looks valid")

else:

    print("Range is incorrect")

# verify timestamps match range
start_block_data = w3.eth.get_block(start_block)
end_block_data = w3.eth.get_block(end_block)

print(f"Start block timestamp: {start_block_data.timestamp}")
print(f"End block timestamp: {end_block_data.timestamp}")