from web3 import Web3
from src.config import get_alchemy_url, timestamp_to_datetime


def main() -> None:
    alchemy_url = get_alchemy_url()
    w3 = Web3(Web3.HTTPProvider(alchemy_url))

    print("Connected:", w3.is_connected())

    if w3.is_connected():
        latest_block_number = w3.eth.block_number

        latest_block = w3.eth.get_block(latest_block_number)
        previous_block = w3.eth.get_block(latest_block_number - 1)

        latest_time = timestamp_to_datetime(latest_block.timestamp)
        previous_time = timestamp_to_datetime(previous_block.timestamp)

        print("Latest block:", latest_block_number)
        print("Previous block:", latest_block_number - 1)
        print("Time window covered:")
        print(previous_time, "→", latest_time)


if __name__ == "__main__":
    main()