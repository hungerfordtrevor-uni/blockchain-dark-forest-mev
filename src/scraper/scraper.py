from typing import overload
from ens.ens import HexBytes
from web3 import Web3
from src.database import MEVDatabase
from src.dexConfig import DEX_CONFIG, AbiEntry, FactoryAbiEntry
from src.dexConfig.chain_config import CHAIN_CONFIG
from src.dexConfig.classes import TokenReturn
from src.parsers.config_parsers import is_dex_allowed
from src.tokens import (
    get_token_symbol,
    ERC20_SYMBOL_ABI
)
from src.transformers import normalise_transaction_swaps


# Keeps track of warnings we have already printed, so we do not print the same
# missing-chain message for every block.
_unsupported_chain_warnings: set[tuple[str, int]] = set()


def warn_if_chain_has_no_factories(protocol: str, chain_id: int):
    warning_key = (protocol, chain_id)
    if warning_key in _unsupported_chain_warnings:
        return

    print(f"[!] Skipping {protocol} on chain {chain_id}: no factories configured for this chain.")
    _unsupported_chain_warnings.add(warning_key)


def get_token_symbol(w3: Web3, token_address: str) -> TokenReturn | None:
    """
    Look up the ERC-20 symbol for a token contract address.
    Returns None when the address cannot be checked or the contract does not
    expose a usable symbol.
    """
    try:
        token_contract = w3.eth.contract(
            address=w3.to_checksum_address(token_address),
            abi=ERC20_SYMBOL_ABI,
        )
        symbol = token_contract.functions.symbol().call()
        decimals = token_contract.functions.decimals().call()
    except Exception:
        return None

    if not isinstance(symbol, str):
        return None

    symbol = symbol.strip()
    if isinstance(decimals, str):
        decimals = int(decimals.strip())
    token_return: TokenReturn = {'address': token_address, 'symbol': symbol, 'decimals': decimals}

    return token_return

def cache_token_symbol(w3: Web3, conn: MEVDatabase, token_address: str) -> TokenReturn | None:
    """
    Store token metadata when it can be resolved, without blocking scraping.
    """
    token_data = get_token_symbol(w3, token_address)
    if token_data is None:
        return None

    conn.insert_token(token_address, token_data['symbol'], token_data['decimals'], 1)
    return token_data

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
    # Load the factory
    try:
        factory = w3.eth.contract(address = w3.to_checksum_address(factory_address), abi = factory_abi)
    except:
        return False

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
    block_number: int,
    config_path: str = "config.yaml"
):
    """
    For a given block:
    - Get all stored transactions from the database
    - Fetch each transaction's receipt from the blockchain
    - Inspect logs to find Uniswap V2 swap events
    - Decode swap values and store them in the database
    """

    enabled_dex_config = {
        protocol: data
        for protocol, data in DEX_CONFIG.items()
        if is_dex_allowed(protocol, config_path)
    }

    if not enabled_dex_config:
        return 0

    # This is the network we are connected to, for example:
    # 1 = Ethereum mainnet, 11155111 = Sepolia.
    chain_id = w3.eth.chain_id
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

            if len(log['topics']) < 1:
                continue

            try:
                # Check if pool exists
                pool = conn.get_pool(log['address'])
                if not pool['exists']:
                    # Cycle through allowed DEX protocols to check if it is allowed
                    for protocol, data in enabled_dex_config.items():
                        # If the swap does not match the protocol, go to next item
                        if not log['topics'][0].hex() == data['Keccak']:
                            continue

                        # Only use factories that belong to the chain we are reading from.
                        factories = data['FactoriesByChain'].get(chain_id, [])
                        if not factories:
                            warn_if_chain_has_no_factories(protocol, chain_id)
                            continue

                        # Process for v2 structure
                        if data['Version'] == 'v2':
                            # Load token0 and token1 based on this item
                            token0, token1 = get_pair_tokens(w3, log['address'], data['PairAbi'])
                            
                            # Check if the DEX was created by one of the factory
                            for ftry in factories:
                                if is_DEX_from_this_factory(w3, log['address'], ftry, data['FactoryAbi'], token0, token1):
                                    # Update this pool into the pools list
                                    conn.insert_pool(log['address'], data['Protocol'], token0, token1, "v2")
                                    pool['exists'] = True
                                    pool['protocol'] = protocol
                                    pool['token0'] = token0
                                    pool['token1'] = token1

                                    # Check token data in db. Scrape it if it doesn't exist
                                    token0_cache = conn.get_token_data(token0)
                                    token1_cache = conn.get_token_data(token1)
                                    if token0_cache is None:
                                        token0_cache = cache_token_symbol(w3, conn, token0) 
                                    if token1_cache is None:
                                        token1_cache = cache_token_symbol(w3, conn, token1)
                                    break
                            
                        # Process for v3 structure
                        elif data['Version'] == 'v3':
                            # Load token0 and token1 based on this item
                            token0, token1, fee = get_pair_tokens(w3, log['address'], data['PairAbi'], True)

                            # Check if the DEX was created by one of the factory
                            for ftry in factories:
                                if is_DEX_from_this_factory(w3, log['address'], ftry, data['FactoryAbi'], token0, token1, fee):
                                    # Update this pool into the pools list
                                    conn.insert_pool(log['address'], data['Protocol'], token0, token1, str(fee))
                                    pool['exists'] = True
                                    pool['fee_tier'] = str(fee)
                                    pool['protocol'] = protocol
                                    pool['token0'] = token0
                                    pool['token1'] = token1

                                    # Check token data in db. Scrape it if it doesn't exist
                                    token0_cache = conn.get_token_data(token0)
                                    token1_cache = conn.get_token_data(token1)
                                    if token0_cache is None:
                                        token0_cache = cache_token_symbol(w3, conn, token0) 
                                    if token1_cache is None:
                                        token1_cache = cache_token_symbol(w3, conn, token1)
                                    break

                
                # Late check if pool was found (and added)
                if not pool['exists']:
                    continue
                
                token0 = pool.get('token0', '')
                token1 = pool.get('token1', '')
                token0_cache = conn.get_token_data(token0)
                token1_cache = conn.get_token_data(token1)
                if token0_cache is None:
                    token0_cache = cache_token_symbol(w3, conn, token0) 
                if token1_cache is None:
                    token1_cache = cache_token_symbol(w3, conn, token1)

                # Late check to ensure tokens were correctly collected
                if token0_cache is None or token1_cache is None:
                    print(f"[x] Error parsing log. Could not gather data for tokens in transaction: {receipt['transactionHash'].hex()}")
                    continue

                # Action based on protocol
                protocol_config = DEX_CONFIG[pool['protocol']]
                print(
                    f"[+] Found {protocol_config['Protocol']} ({protocol_config['Version']}) "
                    f"swap log in tx {tx_hash}"
                )
                swap = protocol_config['Parser'](
                        log, 
                        receipt['transactionHash'].hex(), 
                        w3, 
                        protocol_config['PairAbi'], 
                        token0_cache, 
                        token1_cache, 
                        CHAIN_CONFIG[chain_id]
                    )

                if swap is None:
                    # Could not parse
                    if pool['protocol'] == 'uniswap_v2':
                        print(f"[x] Error parsing log. Protocol: {pool['protocol']}")
                    continue

                # Normalise swap values where possible
                normalised_swaps = normalise_transaction_swaps([swap])

                # Retrieve updated swap
                swap = normalised_swaps[0]

                # Insert parsed swap
                conn.insert_swap(
                    tx_hash=swap['tx_hash'],
                    swap_index=swap.get('swap_index', 0),
                    pair_address=swap['pair_address'],
                    sender=swap['sender'],
                    to_address=swap['to_address'],
                    token0=swap['token0'],
                    token1=swap['token1'],
                    token_in=swap['token_in']['address'],
                    token_out=swap['token_out']['address'],
                    amount_in=swap['amount_in'],
                    amount_out=swap['amount_out'],
                    fee_tier=swap['fee_tier'],
                    protocol=swap.get('protocol', 'unknown'),
                    direction=swap['direction'],
                    price_token1_per_token0=swap.get('price_token1_per_token0', ''),
                    price_token0_per_token1=swap.get('price_token0_per_token1', ''),
                    block_number=block_number,
                    base_value=swap.get('base_value'),
                    base_value_type=swap.get('base_value_type'),
                    base_value_token=swap.get('base_value_token'),
                    base_value_role=swap.get('base_value_role'),
                    normalised_usd_value=swap.get("normalised_usd_value"),
                    normalisation_status=swap.get("normalisation_status"),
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


def process_blocks(w3, conn, block_numbers: list[int]):
    """
    SCRUM-75: Process specific block numbers and show one overall CLI progress bar.
    """
    total_blocks = len(block_numbers)
    total_swaps_found = 0

    if total_blocks == 0:
        print("\n[+] Finished processing 0 blocks. Total swaps found: 0")
        return

    for i, block_number in enumerate(block_numbers, start=1):
        print_block_progress(i, total_blocks, block_number)

        fetch_and_store_block(w3, conn, block_number)
        swaps_found = fetch_and_store_swaps_for_block(w3, conn, block_number)
        total_swaps_found += swaps_found

    print()  # move to next line after progress bar finishes
    print(f"\n[+] Finished processing {total_blocks} blocks. Total swaps found: {total_swaps_found}")
