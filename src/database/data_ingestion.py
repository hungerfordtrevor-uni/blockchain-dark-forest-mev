import sqlite3
import os
import time
from web3 import Web3
from eth_abi import decode

# This is the unique identifier (hash) for the Uniswap V2 Swap event.
# We generate it by hashing the event signature.
# Later, we compare this against log.topics[0] to detect swap events.
UNISWAP_V2_SWAP_TOPIC = Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()

UNISWAP_V2_PAIR_ABI = [
    {
        "constant": True,
        "inputs": [],
        "name": "token0",
        "outputs": [{"name": "", "type": "address"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "constant": True,
        "inputs": [],
        "name": "token1",
        "outputs": [{"name": "", "type": "address"}],
        "stateMutability": "view",
        "type": "function"
    }
]

DB_NAME = "mev_data.db"


def get_pair_tokens(w3, pair_address):
    pair_contract = w3.eth.contract(address=pair_address, abi=UNISWAP_V2_PAIR_ABI)
    token0 = pair_contract.functions.token0().call()
    token1 = pair_contract.functions.token1().call()
    return token0, token1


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
            log_index INTEGER,
            pair_address TEXT,
            sender TEXT,
            to_address TEXT,
            token0 TEXT,
            token1 TEXT,
            token_in TEXT,
            token_out TEXT,
            amount0_in TEXT,
            amount1_in TEXT,
            amount0_out TEXT,
            amount1_out TEXT,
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


def print_block_progress(current, total, block_number, width=40):
    """
    Print a single-line overall CLI progress bar for blocks.
    """
    percent = current / total
    filled = int(width * percent)
    bar = "#" * filled + "-" * (width - filled)

    print(
        f"\r[+] Blocks |{bar}| {current}/{total} ({percent * 100:5.1f}%) | Current block: {block_number}",
        end="",
        flush=True
    )


def fetch_and_store_block(w3, conn, block_number):
    block = w3.eth.get_block(block_number, full_transactions=True)
    cursor = conn.cursor()

    cursor.execute('''
        INSERT OR IGNORE INTO blocks (block_number, block_timestamp, block_hash)
        VALUES (?, ?, ?)
    ''', (block.number, block.timestamp, block.hash.hex()))

    # TODO: remove the [:50] limit later if you want the whole block
    sample_txs = block.transactions[:10]

    for tx in sample_txs:
        # normalize gas to gwei to make it readable
        gas_price = tx.get('gasPrice', 0) / 10**9

        # explicitly dropping r, s, v and blob stuff to save db space
        cursor.execute('''
            INSERT OR IGNORE INTO transactions (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            tx.hash.hex(),
            block.number,
            tx['from'],
            tx['to'],
            tx.get('gas', 0),
            gas_price,
            tx.get('transactionIndex', 0)
        ))

    conn.commit()


def get_transactions_for_block(conn, block_number):
    cursor = conn.cursor()

    cursor.execute('''
        SELECT tx_hash
        FROM transactions
        WHERE block_number = ?
        ORDER BY tx_index ASC
    ''', (block_number,))

    rows = cursor.fetchall()
    tx_hashes = [row[0] for row in rows]

    if not tx_hashes:
        print(f"\n[!] No stored transactions found for block {block_number}")

    return tx_hashes


def fetch_and_store_swaps_for_block(w3, conn, block_number):
    """
    For a given block:
    - Get all stored transactions from the database
    - Fetch each transaction's receipt from the blockchain
    - Inspect logs to find Uniswap V2 swap events
    - Decode swap values and store them in the database
    """
    tx_hashes = get_transactions_for_block(conn, block_number)
    cursor = conn.cursor()

    if not tx_hashes:
        return 0

    swaps_found = 0

    for tx_hash in tx_hashes:
        try:
            receipt = w3.eth.get_transaction_receipt(tx_hash)
        except Exception as e:
            print(f"\n[!] Failed to fetch receipt for tx {tx_hash}: {e}")
            continue

        for log in receipt.logs:
            if not log.topics:
                continue

            if log.topics[0].hex() != UNISWAP_V2_SWAP_TOPIC:
                continue

            print(f"\n[+] Found swap log in tx {tx_hash}")

            if len(log.topics) < 3:
                print(f"[!] Swap log in tx {tx_hash} did not have enough topics")
                continue

            try:
                decoded = decode(
                    ['uint256', 'uint256', 'uint256', 'uint256'],
                    bytes(log.data)
                )

                amount0_in, amount1_in, amount0_out, amount1_out = decoded

                amount_in = amount0_in if amount0_in > 0 else amount1_in
                amount_out = amount0_out if amount0_out > 0 else amount1_out

                token0, token1 = get_pair_tokens(w3, log.address)

                token_in = token0 if amount0_in > 0 else token1
                token_out = token0 if amount0_out > 0 else token1

                sender = Web3.to_checksum_address('0x' + log.topics[1].hex()[-40:])
                to_address = Web3.to_checksum_address('0x' + log.topics[2].hex()[-40:])

                cursor.execute('''
                    INSERT OR IGNORE INTO uniswap_swaps (
                        tx_hash,
                        log_index,
                        pair_address,
                        sender,
                        to_address,
                        token0,
                        token1,
                        token_in,
                        token_out,
                        amount0_in,
                        amount1_in,
                        amount0_out,
                        amount1_out,
                        amount_in,
                        amount_out,
                        fee_tier
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    tx_hash,
                    log.logIndex,
                    log.address,
                    sender,
                    to_address,
                    token0,
                    token1,
                    token_in,
                    token_out,
                    str(amount0_in),
                    str(amount1_in),
                    str(amount0_out),
                    str(amount1_out),
                    str(amount_in),
                    str(amount_out),
                    'v2'
                ))

                swaps_found += 1

            except Exception as e:
                print(f"\n[!] Failed to decode swap log in tx {tx_hash}: {e}")
                continue

    conn.commit()
    return swaps_found


def process_block_range(w3, conn, start_block, end_block):
    """
    Process a range of blocks and show one overall CLI progress bar.
    """
    total_blocks = end_block - start_block + 1
    total_swaps_found = 0

    for i, block_number in enumerate(range(start_block, end_block + 1), start=1):
        fetch_and_store_block(w3, conn, block_number)
        swaps_found = fetch_and_store_swaps_for_block(w3, conn, block_number)
        total_swaps_found += swaps_found

        print_block_progress(i, total_blocks, block_number)

    print()  # move to next line after progress bar finishes
    print(f"[+] Finished processing {total_blocks} blocks. Total swaps found: {total_swaps_found}")
