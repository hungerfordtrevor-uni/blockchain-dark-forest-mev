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


def fetch_and_store_block(w3, conn, block_number):
    print(f"[*] Fetching block {block_number}...")

    block = w3.eth.get_block(block_number, full_transactions=True)
    cursor = conn.cursor()

    cursor.execute('''
        INSERT OR IGNORE INTO blocks (block_number, block_timestamp, block_hash)
        VALUES (?, ?, ?)
    ''', (block.number, block.timestamp, block.hash.hex()))

    # TODO: remove the [:10] slice later. just limiting it for testing right now so we don't blow up the db
    sample_txs = block.transactions[:50]

    for tx in sample_txs:

        # normalize gas to gwei to make it readable
        gas_price = tx.get('gasPrice', 0) / 10**9

        # explicitly dropping r, s, v and blob stuff to save db space
        cursor.execute('''
            INSERT OR IGNORE INTO transactions (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (tx.hash.hex(), block.number, tx['from'], tx['to'], tx.get('gas', 0), gas_price, tx.get('transactionIndex', 0)))

    conn.commit()
    print(f"[+] Saved block {block.number} and {len(sample_txs)} sample txs.")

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
        print(f"[!] No stored transactions found for block {block_number}")

    return tx_hashes

def fetch_and_store_swaps_for_block(w3, conn, block_number):
    """
    For a given block:
    - Get all stored transactions from the database
    - Fetch each transaction's receipt from the blockchain
    - Inspect logs to find Uniswap V2 swap events
    - Decode swap values and store them in the database
    """
    print(f"[*] Checking stored transactions for swaps in block {block_number}...")

    # Get transaction hashes for this block from our local database
    tx_hashes = get_transactions_for_block(conn, block_number)

    print(f"Expected Uniswap V2 swap topic: {UNISWAP_V2_SWAP_TOPIC}")
    print(f"Stored tx count for block {block_number}: {len(tx_hashes)}")

    cursor = conn.cursor()

    # If no transactions are found, exit early
    if not tx_hashes:
        print(f"[!] No stored transactions found for block {block_number}")
        return

    swaps_found = 0  # counter for how many swaps we detect

    # Loop through each transaction in the block
    for tx_hash in tx_hashes:

        # Fetch the transaction receipt from the blockchain
        # The receipt contains logs (events emitted by smart contracts)
        # print(f"[*] Checking for recipts in transaction {tx_hash}...")
        try:
            receipt = w3.eth.get_transaction_receipt(tx_hash)
        except Exception as e:
            print(f"[!] Failed to fetch receipt for tx {tx_hash}: {e}")
            continue  # skip this transaction if it fails

        # Each receipt can contain multiple logs (events)
        for log in receipt.logs:

            # If the log has no topics, we cannot identify the event type
            if not log.topics:
                continue

            # topics[0] contains the event signature hash
            # We compare it to the Uniswap V2 Swap event hash
            if log.topics[0].hex() != UNISWAP_V2_SWAP_TOPIC:
                continue  # not a swap event, skip

            print(f"[+] Found swap log in tx {tx_hash}")

            if len(log.topics) < 3:
                print(f"[!] Swap log in tx {tx_hash} did not have enough topics")
                continue

            # If we reach here, we have found a swap log
            try:
                # The log.data field contains encoded values:
                # amount0In, amount1In, amount0Out, amount1Out
                # We decode them using eth_abi
                decoded = decode(
                    ['uint256', 'uint256', 'uint256', 'uint256'],
                    bytes(log.data)
                )

                # Unpack decoded values
                amount0_in, amount1_in, amount0_out, amount1_out = decoded

                # Determine actual input/output amounts
                # Only one of the "in" values will be non-zero
                amount_in = amount0_in if amount0_in > 0 else amount1_in
                amount_out = amount0_out if amount0_out > 0 else amount1_out

                # Get token addresses from pair contract
                token0, token1 = get_pair_tokens(w3, log.address)

                # Work out which token came in and which went out
                token_in = token0 if amount0_in > 0 else token1
                token_out = token0 if amount0_out > 0 else token1

                # topics[1] contains the indexed 'sender' address, but it is stored as a 32-byte (64 hex chars) value.
                # Ethereum addresses are only the last 20 bytes (40 hex chars), so we take the last 40 characters.
                # Then we prepend '0x' and convert to a checksum address for consistency.
                sender = Web3.to_checksum_address('0x' + log.topics[1].hex()[-40:])

                # topics[2] contains the indexed 'to' address, encoded as a 32-byte value.
                # Ethereum addresses are the last 20 bytes, so we take the last 40 hex characters.
                to_address = Web3.to_checksum_address('0x' + log.topics[2].hex()[-40:])

                # Insert the swap into the database
                # Many fields are left as None for now (future improvements)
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

                swaps_found += 1  # increment counter

            except Exception as e:
                # If decoding fails, log it and continue
                print(f"[!] Failed to decode swap log in tx {tx_hash}: {e}")
                continue

    # Commit all inserts to the database
    conn.commit()

    print(f"[+] Finished swap scan for block {block_number}. Swaps found: {swaps_found}")