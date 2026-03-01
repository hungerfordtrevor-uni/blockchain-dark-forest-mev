# scripts/test_node_connection.py

from web3 import Web3
from src.config import get_alchemy_url


def main() -> None:
    alchemy_url = get_alchemy_url()

    w3 = Web3(Web3.HTTPProvider(alchemy_url))

    print("Connected:", w3.is_connected())
    if w3.is_connected():
        print("Latest block:", w3.eth.block_number)


if __name__ == "__main__":
    main()