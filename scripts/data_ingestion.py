import sqlite3
import os
import time
from web3 import Web3

DB_NAME = "mev_data.db"


def setup_database():
    # just dumping it locally so we don't hit API limits
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS blocks (
            block_number INTEGER PRIMARY KEY,
            block_timestamp INTEGER,
            block_hash TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            tx_hash TEXT PRIMARY KEY,
            block_number INTEGER,
            from_address TEXT,
            to_address TEXT,
            gas_used INTEGER,
            gas_price_gwei REAL,
            tx_index INTEGER,
            FOREIGN KEY (block_number) REFERENCES blocks (block_number)
        )
    ''')

    # matches the updated v2/v3 schema tim added to the doc
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS uniswap_swaps (
            swap_id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_hash TEXT,
            pair_address TEXT,
            sender TEXT,
            token0 TEXT,
            token1 TEXT,
            token_in TEXT,
            token_out TEXT,
            amount_in TEXT,
            amount_out TEXT,
            fee_tier TEXT,
            FOREIGN KEY (tx_hash) REFERENCES transactions (tx_hash)
        )
    ''')

    # caching this so we don't have to constantly query the node
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pools (
            pool_address TEXT PRIMARY KEY,
            protocol TEXT,
            token0 TEXT,
            token1 TEXT,
            fee_tier TEXT
        )
    ''')

    conn.commit()
    return conn


def get_block_by_timestamp(w3, target_timestamp):
    # Tim's binary search idea to save API calls
    print(f"[*] Running binary search for timestamp {target_timestamp}...")
    low = 0
    high = w3.eth.get_block_number()

    while low <= high:
        mid = (low + high) // 2
        block = w3.eth.get_block(mid)

        if block.timestamp == target_timestamp:
            return mid
        elif block.timestamp < target_timestamp:
            low = mid + 1
        else:
            high = mid - 1

    return low


def fetch_and_store_block(w3, conn, block_number):
    print(f"[*] Fetching block {block_number}...")

    block = w3.eth.get_block(block_number, full_transactions=True)
    cursor = conn.cursor()

    cursor.execute('''
        INSERT OR IGNORE INTO blocks (block_number, block_timestamp, block_hash)
        VALUES (?, ?, ?)
    ''', (block.number, block.timestamp, block.hash.hex()))

    # TODO: remove the [:10] slice later. just limiting it for testing right now so we don't blow up the db
    for tx in block.transactions[:10]:

        # normalize gas to gwei to make it readable
        gas_price = tx.get('gasPrice', 0) / 10**9

        # explicitly dropping r, s, v and blob stuff to save db space
        cursor.execute('''
            INSERT OR IGNORE INTO transactions (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (tx.hash.hex(), block.number, tx['from'], tx['to'], tx.get('gas', 0), gas_price, tx.get('transactionIndex', 0)))

    conn.commit()
    print(
        f"[+] Saved block {block.number} and {len(block.transactions[:10])} sample txs.")


def main():
    print("[*] Initializing DB...")
    conn = setup_database()

    # Try to use Trevor's setup, otherwise fallback to local env var
    try:
        from src.config import get_alchemy_url
        alchemy_url = get_alchemy_url()
    except ImportError:
        alchemy_url = os.getenv("ALCHEMY_URL")

    if not alchemy_url:
        print("[!] Error: ALCHEMY_URL not found. Check your .env file.")
        return

    print("[*] Connecting to Alchemy...")
    w3 = Web3(Web3.HTTPProvider(alchemy_url))

    if w3.is_connected():
        print("[+] Connected to Ethereum network!")
        latest_block = w3.eth.get_block_number()

        # test the binary search logic for ~1 hour ago
        one_hour_ago = int(time.time()) - 3600
        start_block = get_block_by_timestamp(w3, one_hour_ago)
        print(f"[+] Binary search found starting block: {start_block}")

        # pull the latest block just to populate the DB
        fetch_and_store_block(w3, conn, latest_block)
    else:
        print("[!] Failed to connect to Alchemy. Check network or URL.")

    conn.close()


if __name__ == "__main__":
    main()
