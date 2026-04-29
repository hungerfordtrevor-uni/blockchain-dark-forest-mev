from web3 import Web3
from web3.types import TxData
from eth_abi.abi import decode
from yaml import add_multi_constructor

from src.database import MEVDatabase
from src.parsers import is_dex_allowed

# This is the unique identifier (hash) for the Uniswap V2 Swap event.
# We generate it by hashing the event signature.
# Later, we compare this against log.topics[0] to detect swap events.
UNISWAP_V2_SWAP_TOPIC = Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
UNISWAP_V2_DEX_NAME = "uniswap v2"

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

def get_pair_tokens(w3, pair_address):
    pair_contract = w3.eth.contract(address=pair_address, abi=UNISWAP_V2_PAIR_ABI)
    token0 = pair_contract.functions.token0().call()
    token1 = pair_contract.functions.token1().call()
    return token0, token1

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
        f"\n\r[+] Blocks |{bar}| {current}/{total} ({percent * 100:5.1f}%) | Current block: {block_number}\n",
        end="",
        flush=True
    )

def fetch_and_store_block(w3: Web3, conn: MEVDatabase, block_number: int):
    block = w3.eth.get_block(block_number, full_transactions=True)

    ## Safe extraction and ensure data was retrieved before actioning it
    number = block.get("number")
    timestamp = block.get("timestamp")
    block_hash = block.get("hash")
    transactions = block.get("transactions")

    if number is not None and timestamp is not None and block_hash is not None:
        conn.insert_block(number, timestamp, block_hash.hex())

    ## Process transactions
    if transactions is not None and number is not None:
        for tx in transactions:
            # normalize gas to gwei to make it readable
            gas_price = tx.get('gasPrice', 0) / 10**9
    
            # explicitly dropping r, s, v and blob stuff to save db space. Extract values and ensure valid
            tx_hash = tx.get('hash')
            tx_from, tx_to = tx.get('from'), tx.get('to')
            if tx_hash is not None and tx_from is not None and tx_to is not None:
                conn.insert_transaction(tx_hash.hex(), number, tx_from, tx_to, tx.get('gas', 0), gas_price, tx.get('transactionIndex', 0))

def fetch_and_store_swaps_for_block(
    w3: Web3,
    conn: MEVDatabase,
    block_number: int,
    config_path: str = "config.yaml",
):
    """
    For a given block:
    - Get all stored transactions from the database
    - Fetch each transaction's receipt from the blockchain
    - Inspect logs to find Uniswap V2 swap events
    - Decode swap values and store them in the database
    """
    if not is_dex_allowed(UNISWAP_V2_DEX_NAME, config_path):
        print(f"[-] Skipping swap extraction for {UNISWAP_V2_DEX_NAME}: not enabled in config")
        return 0

    tx_hashes = conn.get_transactions_for_block(block_number)

    if not tx_hashes:
        return 0

    swaps_found = 0

    for tx_hash in tx_hashes:
        try:
            receipt = w3.eth.get_transaction_receipt(tx_hash)
        except Exception as e:
            print(f"\n[!] Failed to fetch receipt for tx {tx_hash}: {e}")
            continue

        for log in receipt['logs']:
            if not log['topics']:
                continue

            if log['topics'][0].hex() != UNISWAP_V2_SWAP_TOPIC:
                continue

            print(f"[+] Found swap log in tx {tx_hash}")

            if len(log['topics']) < 3:
                print(f"[!] Swap log in tx {tx_hash} did not have enough topics")
                continue

            try:
                # Read transfer amounts
                amount0_in, amount1_in, amount0_out, amount1_out = decode(
                    ['uint256', 'uint256', 'uint256', 'uint256'],
                    bytes(log['data'])
                )


                amount_in = amount0_in if amount0_in > 0 else amount1_in
                amount_out = amount0_out if amount0_out > 0 else amount1_out

                token0, token1 = get_pair_tokens(w3, log['address'])

                token_in = token0 if amount0_in > 0 else token1
                token_out = token0 if amount0_out > 0 else token1

                sender = Web3.to_checksum_address('0x' + log['topics'][1].hex()[-40:])
                to_address = Web3.to_checksum_address('0x' + log['topics'][2].hex()[-40:])

                conn.insert_swap(
                        tx_hash=tx_hash,
                        pair_address=log['address'],
                        sender=sender,
                        to_address=to_address,
                        token0=token0,
                        token1=token1,
                        token_in=token_in,
                        token_out=token_out,
                        amount_in=str(amount_in),
                        amount_out=str(amount_out),
                        fee_tier='v2'
                        )

                #####    Keeping old insert for future review. Do we need amount0_in etc, or   ######
                #####    should this become a computed field for buy/sell?                     ######
                #cursor.execute('''
                #    INSERT OR IGNORE INTO uniswap_swaps (
                #        tx_hash,
                #        log_index,
                #        pair_address,
                #        sender,
                #        to_address,
                #        token0,
                #        token1,
                #        token_in,
                #        token_out,
                #        amount0_in,
                #        amount1_in,
                #        amount0_out,
                #        amount1_out,
                #        amount_in,
                #        amount_out,
                #        fee_tier
                #    )
                #    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                #''', (
                #    tx_hash,
                #    log.logIndex,
                #    log.address,
                #    sender,
                #    to_address,
                #    token0,
                #    token1,
                #    token_in,
                #    token_out,
                #    str(amount0_in),
                #    str(amount1_in),
                #    str(amount0_out),
                #    str(amount1_out),
                #    str(amount_in),
                #    str(amount_out),
                #    'v2'
                #))
#
                swaps_found += 1

            except Exception as e:
                print(f"\n[!] Failed to decode swap log in tx {tx_hash}: {e}")
                continue

    return swaps_found


def process_block_range(
    w3,
    conn,
    start_block,
    end_block,
    config_path: str = "config.yaml",
    max_blocks: int | None = None,
):
    """
    Process a range of blocks and show one overall CLI progress bar.
    """
    total_blocks = end_block - start_block + 1
    if max_blocks is not None:
        total_blocks = min(total_blocks, max_blocks)
    total_swaps_found = 0

    for i, block_number in enumerate(range(start_block, start_block + total_blocks), start=1):
        print_block_progress(i, total_blocks, block_number)
        
        fetch_and_store_block(w3, conn, block_number)
        swaps_found = fetch_and_store_swaps_for_block(w3, conn, block_number, config_path)
        total_swaps_found += swaps_found

    print()  # move to next line after progress bar finishes
    print(f"\n[+] Finished processing {total_blocks} blocks. Total swaps found: {total_swaps_found}")
