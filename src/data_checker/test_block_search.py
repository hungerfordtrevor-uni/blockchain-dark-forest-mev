print("Running test...")

from web3 import Web3
from src.data_checker import get_block_by_timestamp
from src.credentials import Credentials

# load credentials
creds = Credentials()

# build full URL (important)
w3 = Web3(Web3.HTTPProvider(f"{creds.url}/{creds.api_key}"))

print("Connected:", w3.is_connected())

timestamp = 1700000000

print("Starting block search...")
block = get_block_by_timestamp(w3, timestamp)

print(f"Block for timestamp {timestamp}: {block}")