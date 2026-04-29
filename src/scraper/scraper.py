from typing import overload
from ens.ens import HexBytes
from eth_utils import address
from web3 import Web3
from eth_abi.abi import decode
from src.database import MEVDatabase
from src.parsers import is_dex_allowed
from src.dexConfig import DEX_CONFIG, AbiEntry, FactoryAbiEntry


@overload
def get_pair_tokens(w3, pair_address, abi: list[AbiEntry]) -> tuple[str, str]: ...
@overload
def get_pair_tokens(w3, pair_address, abi: list[AbiEntry], v3: bool) -> tuple[str, str, int]: ...
def get_pair_tokens(w3, pair_address, abi: list[AbiEntry], v3: bool = False):
    """
    Get the pair tokens from a DEX

    Args:
        w3: connector / transformer for the blockchain
        pair_address: hex address of the DEX
        abi: structure of the request in the contract which w3 converts into binary

    Returns:
        token0: str
        token1: str
        fee: int
    """
    print(f"Getting pair tokens for {pair_address}")
    pair_contract = w3.eth.contract(address=w3.to_checksum_address(pair_address), abi=abi)
    token0 = pair_contract.functions.token0().call()
    token1 = pair_contract.functions.token1().call()
    if not v3:
        return token0, token1
    fee = pair_contract.functions.fee().call()
    return token0, token1, fee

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
            # Mostly for LSP errors, but also type safety
            if isinstance(tx, HexBytes):
                continue

            # normalize gas to gwei to make it readable
            gas_price = tx.get('gasPrice', 0) / 10**9
    
            # explicitly dropping r, s, v and blob stuff to save db space. Extract values and ensure valid
            tx_hash = tx.get('hash')
            tx_from, tx_to = tx.get('from'), tx.get('to')
            if tx_hash is not None and tx_from is not None and tx_to is not None:
                conn.insert_transaction(tx_hash.hex(), number, tx_from, tx_to, tx.get('gas', 0), gas_price, tx.get('transactionIndex', 0))

@overload
def is_DEX_from_this_factory(w3: Web3, pair_address: str, factory_address: str, factory_abi: list[FactoryAbiEntry], tokenA: str, tokenB: str) -> bool: ...
@overload
def is_DEX_from_this_factory(w3: Web3, pair_address: str, factory_address: str, factory_abi: list[FactoryAbiEntry], tokenA: str, tokenB: str, fee: int) -> bool: ...
def is_DEX_from_this_factory(
    w3: Web3,
    pair_address: str,
    factory_address: str,
    factory_abi: list[FactoryAbiEntry],
    tokenA: str,
    tokenB: str,
    fee: int = 0
) -> bool:
    """
    Checks whether a particular pool / DEX came from this factory.
    """
    print(f"Checking if DEX {pair_address} is from factory: {factory_address}")
    # Load the factory
    factory = w3.eth.contract(address = w3.to_checksum_address(factory_address), abi = factory_abi)

    # Check for DEX
    match factory_abi[0]['name']:
        case "getPair":
            return factory.functions.getPair(tokenA, tokenB).call() == pair_address
        case "getPool":
            return factory.functions.getPool(tokenA, tokenB, fee).call() == pair_address

    return False


def fetch_and_store_swaps_for_block(
    w3: Web3,
    conn: MEVDatabase,
    block_number: int
):
    """
    For a given block:
    - Get all stored transactions from the database
    - Fetch each transaction's receipt from the blockchain
    - Inspect logs to find Uniswap V2 swap events
    - Decode swap values and store them in the database
    """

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


            if len(log['topics']) < 3:
                #print(f"[!] Swap log in tx {tx_hash} did not have enough topics")
                continue

            try:
                # Check if pool exists
                pool = conn.get_pool(log['address'])
                if not pool['exists']:
                    # Cycle through allowed DEX protocols to check if it is allowed
                    for protocol, data in DEX_CONFIG.items():
                        # If the swap does not match the protocol, go to next item
                        if not log['topics'][0].hex() == data['Keccak']:
                            continue

                        # Process for v2 structure
                        if data['Version'] == 'v2':
                            print('check if v2')
                            # Load token0 and token1 based on this item
                            token0, token1 = get_pair_tokens(w3, log['address'], data['PairAbi'])
                            
                            # Check if the DEX was created by one of the factory
                            for ftry in data['Factories']:
                                print('is_DEX_from_fractory')
                                if is_DEX_from_this_factory(w3, log['address'], ftry, data['FactoryAbi'], token0, token1):
                                    print('yes')
                                    # Update this pool into the pools list
                                    conn.insert_pool(log['address'], data['Protocol'], token0, token1, "v2")
                                    pool['exists'] = True
                                    pool['protocol'] = protocol
                                else:
                                    print('no')
                            
                        # Process for v3 structure
                        elif data['Version'] == 'v3':
                            print('check if v3')
                            # Load token0 and token1 based on this item
                            token0, token1, fee = get_pair_tokens(w3, log['address'], data['PairAbi'], True)

                            # Check if the DEX was created by one of the factory
                            for ftry in data['Factories']:
                                print('is_DEX_from_fractory')
                                if is_DEX_from_this_factory(w3, log['address'], ftry, data['FactoryAbi'], token0, token1, fee):
                                    print('yes')
                                    # Update this pool into the pools list
                                    conn.insert_pool(log['address'], data['Protocol'], token0, token1, str(fee))
                                    pool['exists'] = True
                                    pool['fee_tier'] = str(fee)
                                    pool['protocol'] = protocol
                                else:
                                    print('no')

                # Late check if pool was found (and added)
                if not pool['exists']:
                    print("Transaction not in allowed pools")
                    continue

                # Print found swap log
                print(f"[+] Found swap log in tx {tx_hash}")

                # Action based on protocol
                swap = DEX_CONFIG[pool['protocol']]['Parser'](log, str(receipt['transactionHash']), pool['pool_address'])
                if swap is None:
                    # Could not parse
                    # print(f"!! Error parsing log !!: Protocol: {pool['protocol']}")
                    continue

                # Insert parsed swap
                conn.insert_swap(
                    tx_hash=swap['tx_hash'],
                    pair_address=swap['pair_address'],
                    sender=swap['sender'],
                    to_address=swap['to_address'],
                    token0=swap['token0'],
                    token1=swap['token1'],
                    token_in=swap['token_in'],
                    token_out=swap['token_out'],
                    amount_in=swap['amount_in'],
                    amount_out=swap['amount_out'],
                    fee_tier=swap['fee_tier'],
                    protocol=swap.get('protocol', 'unknown'),
                    direction=swap['direction']
                    )

                swaps_found += 1

            except Exception as e:
                print(f"[!] Failed to decode swap log in tx {tx_hash}: {e}")
                continue

    return swaps_found


def process_block_range(
    w3,
    conn,
    start_block,
    end_block,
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
        swaps_found = fetch_and_store_swaps_for_block(w3, conn, block_number)
        total_swaps_found += swaps_found

    print()  # move to next line after progress bar finishes
    print(f"\n[+] Finished processing {total_blocks} blocks. Total swaps found: {total_swaps_found}")
