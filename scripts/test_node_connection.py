from web3 import Web3
# Importing Web3 which lets us talk to Ethereum nodes (like Alchemy)

from src.config import get_alchemy_url, timestamp_to_datetime
# get_alchemy_url() -> returns our RPC endpoint (with API key)
# timestamp_to_datetime() -> converts block timestamp into readable time

def mask_rpc_url(url: str) -> str:
    # I don't want to accidentally print my API key in logs
    # So this function hides everything after /v2/

    if "/v2/" in url:
        base = url.split("/v2/")[0]
        # Split the URL at /v2/ and keep the first part
        return base + "/v2/KEY-HIDDEN"
        # Replace the API key with something safe
    return url
    # If it doesn't contain /v2/, just return the original URL

def main():
    # Get RPC URL from config file
    rpc_url = get_alchemy_url()

    print("\n=== RPC Connection Attempt ===")
    print("Connecting to:", mask_rpc_url(rpc_url))
    # Print masked version so API key is not exposed

    # Create Web3 connection using HTTP provider
    w3 = Web3(Web3.HTTPProvider(rpc_url))

    # Check if connection works
    print("Connected:", w3.is_connected())

    if not w3.is_connected():
        print("❌ Connection failed.")
        return
        # If connection fails, stop program

    # Print network info
    chain_id = w3.eth.chain_id
    # chain_id tells us which network we're on (e.g. Sepolia, Mainnet)

    # Map known chain IDs to human-readable names
    NETWORK_NAMES = {
        1: "Ethereum Mainnet",
        11155111: "Sepolia Testnet",
        5: "Goerli Testnet (deprecated)",
        137: "Polygon Mainnet",
        80001: "Polygon Mumbai Testnet",
    }

    network_name = NETWORK_NAMES.get(chain_id, "Unknown Network")

    print("Chain ID:", chain_id)
    print("Network:", network_name)

    # Safety check – only allow Sepolia
    EXPECTED_CHAIN_ID = 11155111

    if chain_id != EXPECTED_CHAIN_ID:
        print("❌ Wrong network detected!")
        print("Expected Sepolia (11155111) but connected to:", chain_id)
        print("Stopping execution for safety.")
        return

    # Get latest block number
    latest = w3.eth.block_number

    # Fetch the full block including all transactions
    block = w3.eth.get_block(latest, full_transactions=True)

    print("\n=== Block Info ===")
    print("Latest block:", latest)

    # Convert raw timestamp into readable datetime
    print("Timestamp:", timestamp_to_datetime(block.timestamp))

    # Show how many transactions are inside this block
    print("Transactions in block:", len(block.transactions))

if __name__ == "__main__":
    # This makes sure main() runs only if this file is executed directly
    main()
