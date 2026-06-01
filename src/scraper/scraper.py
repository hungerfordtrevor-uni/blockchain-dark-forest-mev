from inspect import trace
import time
from typing import overload
from ens.ens import HexBytes
from eth_abi.abi import decode, encode
from web3 import Web3
from src.database import MEVDatabase, pool as Pool
from src.dexConfig import DEX_CONFIG, AbiEntry, FactoryAbiEntry
from src.dexConfig.chain_config import CHAIN_CONFIG
from src.dexConfig.classes import TokenReturn
from src.parsers.aggregate_swaps import build_swap_price_anchors, compute_transaction_flows, backfill_swap_flows, classify_transaction_trade_type, flush_flow_warnings
from src.parsers.config_parsers import is_dex_allowed
from src.tokens import (
    get_token_symbol,
    ERC20_SYMBOL_ABI
)
from src.transformers import normalise_transaction_swaps


# Keeps track of warnings we have already printed, so we do not print the same
# missing-chain message for every block.
_unsupported_chain_warnings: set[tuple[str, int]] = set()

MULTICALL3_BY_CHAIN = {
    1: "0xcA11bde05977b3631167028862bE2a173976CA11",
    11155111: "0xcA11bde05977b3631167028862bE2a173976CA11",
}

MULTICALL3_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"internalType": "address", "name": "target", "type": "address"},
                    {"internalType": "bool", "name": "allowFailure", "type": "bool"},
                    {"internalType": "bytes", "name": "callData", "type": "bytes"},
                ],
                "internalType": "struct Multicall3.Call3[]",
                "name": "calls",
                "type": "tuple[]",
            }
        ],
        "name": "aggregate3",
        "outputs": [
            {
                "components": [
                    {"internalType": "bool", "name": "success", "type": "bool"},
                    {"internalType": "bytes", "name": "returnData", "type": "bytes"},
                ],
                "internalType": "struct Multicall3.Result[]",
                "name": "returnData",
                "type": "tuple[]",
            }
        ],
        "stateMutability": "payable",
        "type": "function",
    }
]

TOKEN0_CALLDATA = Web3.keccak(text="token0()")[:4]
TOKEN1_CALLDATA = Web3.keccak(text="token1()")[:4]
FEE_CALLDATA = Web3.keccak(text="fee()")[:4]
SYMBOL_CALLDATA = Web3.keccak(text="symbol()")[:4]
DECIMALS_CALLDATA = Web3.keccak(text="decimals()")[:4]
GET_PAIR_SELECTOR = Web3.keccak(text="getPair(address,address)")[:4]
GET_POOL_SELECTOR = Web3.keccak(text="getPool(address,address,uint24)")[:4]
SWAP_BLOCK_CHUNK_SIZE = 5
STATUS_LINE_WIDTH = 140


def hex_value(value) -> str:
    if hasattr(value, "hex"):
        return value.hex()
    return str(value)


def print_status(message: str):
    print(f"\r{message:<{STATUS_LINE_WIDTH}}", end="", flush=True)


def print_status_message(message: str):
    print(f"\r{'':<{STATUS_LINE_WIDTH}}\r{message}", flush=True)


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

    print_status(
        f"[+] Blocks |{bar}| {current}/{total} ({percent * 100:5.1f}%) | Current block: {block_number}"
    )

def fetch_and_store_block(w3: Web3, conn: MEVDatabase, block_number: int, show_progress: bool = True):
    started_at = time.perf_counter()
    block_fetch_started_at = time.perf_counter()
    block = w3.eth.get_block(block_number, full_transactions=True)
    block_fetch_seconds = time.perf_counter() - block_fetch_started_at

    ## Safe extraction and ensure data was retrieved before actioning it
    number = block.get("number")
    timestamp = block.get("timestamp")
    block_hash = block.get("hash")
    transactions = block.get("transactions")

    if number is not None and timestamp is not None and block_hash is not None:
        conn.insert_block(number, timestamp, block_hash.hex())

    ## Process transactions
    transaction_rows = []
    if transactions is not None and number is not None:
        for tx in transactions:
            # Mostly for LSP errors, but also type safety
            if isinstance(tx, HexBytes):
                continue

            # normalize gas to gwei to make it readable
            gas_price = tx.get('gasPrice', 0) / 10**9
    
            # explicitly dropping r, s, v and blob stuff to save db space. Extract values and ensure valid.
            # tx_to is None for contract-creation transactions (e.g. MEV bots that deploy-and-execute
            # in a single tx) — keep them so their Swap/Transfer logs satisfy downstream FK constraints.
            tx_hash = tx.get('hash')
            tx_from, tx_to = tx.get('from'), tx.get('to')
            if tx_hash is not None and tx_from is not None:
                transaction_rows.append((
                    tx_hash.hex(),
                    number,
                    tx_from,
                    tx_to,
                    tx.get('gas', 0),
                    gas_price,
                    tx.get('transactionIndex', 0),
                ))

    insert_started_at = time.perf_counter()
    conn.insert_transactions(transaction_rows)
    insert_seconds = time.perf_counter() - insert_started_at
    elapsed_seconds = time.perf_counter() - started_at

    if show_progress:
        print_status(
            f"[*] Storing blocks | current {block_number} | "
            f"{len(transaction_rows)} txs | {elapsed_seconds:.2f}s "
            f"(fetch {block_fetch_seconds:.2f}s, insert {insert_seconds:.2f}s)"
        )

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


def int_value(value) -> int:
    if isinstance(value, int):
        return value
    if hasattr(value, "hex"):
        return int(value.hex(), 16)
    if isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    return int(value)


def log_block_number(log, default_block_number: int) -> int:
    block_number = log.get('blockNumber')
    if block_number is None:
        return default_block_number
    return int_value(block_number)


def fetch_swap_logs_for_block_range(
    w3: Web3,
    start_block: int,
    end_block: int,
    enabled_dex_config,
):
    logs = []
    stats = {
        "log_rpc_queries": 0,
        "candidate_logs": 0,
        "log_query_failures": 0,
        "log_query_seconds": 0.0,
    }

    swap_topics = sorted({data["Keccak"] for data in enabled_dex_config.values()})
    range_label_inner = str(start_block) if start_block == end_block else f"{start_block}-{end_block}"
    total_topics = len(swap_topics)

    def fetch_topic_range(topic: str, range_start: int, range_end: int):
        try:
            stats["log_rpc_queries"] += 1
            query_started_at = time.perf_counter()
            topic_logs = w3.eth.get_logs({
                "fromBlock": range_start,
                "toBlock": range_end,
                "topics": [topic],
            })
            stats["log_query_seconds"] += time.perf_counter() - query_started_at
            return list(topic_logs)
        except Exception as e:
            if range_start < range_end:
                midpoint = (range_start + range_end) // 2
                print_status(f"[*] Block(s) {range_label_inner} log range too large, splitting {range_start}-{range_end} into halves... Error {e}")
                left_logs = fetch_topic_range(topic, range_start, midpoint)
                right_logs = fetch_topic_range(topic, midpoint + 1, range_end)
                return left_logs + right_logs

            print(f"[!] Failed to fetch swap logs for block {range_start}, topic {topic}: {e}")
            stats["log_query_failures"] += 1
            return []

    for topic_index, topic in enumerate(swap_topics, start=1):
        print_status(f"[*] Block(s) {range_label_inner} fetching swap logs (topic {topic_index}/{total_topics})...")
        topic_logs = fetch_topic_range(topic, start_block, end_block)
        logs.extend(topic_logs)
        stats["candidate_logs"] += len(topic_logs)

    logs.sort(key=lambda log: (log_block_number(log, start_block), log.get("logIndex", 0)))
    return logs, stats


def fetch_swap_logs_for_block(
    w3: Web3,
    block_number: int,
    enabled_dex_config,
):
    return fetch_swap_logs_for_block_range(w3, block_number, block_number, enabled_dex_config)


def protocol_for_log(log, enabled_dex_config):
    if not log.get('topics'):
        return None, None

    topic = log['topics'][0].hex()
    for protocol, data in enabled_dex_config.items():
        if topic == data['Keccak']:
            return protocol, data

    return None, None


def decode_multicall_address(return_data) -> str | None:
    try:
        return Web3.to_checksum_address(decode(["address"], return_data)[0])
    except Exception:
        return None


def decode_multicall_uint24(return_data) -> int | None:
    try:
        return int(decode(["uint24"], return_data)[0])
    except Exception:
        return None


def decode_multicall_symbol(return_data) -> str | None:
    for output_type in ("string", "bytes32"):
        try:
            value = decode([output_type], return_data)[0]
        except Exception:
            continue

        if isinstance(value, bytes):
            value = value.rstrip(b"\x00").decode("utf-8", errors="ignore")
        if isinstance(value, str):
            symbol = value.strip()
            if symbol:
                return symbol

    return None


def decode_multicall_decimals(return_data) -> int | None:
    try:
        return int(decode(["uint8"], return_data)[0])
    except Exception:
        return None


def prefetch_pool_metadata(
    w3: Web3,
    conn: MEVDatabase,
    block_number: int,
    chain_id: int,
    swap_logs,
    enabled_dex_config,
    stats,
):
    pool_cache: dict[str, Pool] = {}
    pool_metadata: dict[str, dict] = {}
    unknown_pool_protocols: dict[str, tuple] = {}

    for log in swap_logs:
        protocol, data = protocol_for_log(log, enabled_dex_config)
        if data is None:
            continue
        if not data['FactoriesByChain'].get(chain_id, []):
            continue

        pool_address = log['address']
        pool_cache_key = pool_address.lower()
        if pool_cache_key in pool_cache:
            stats["pool_cache_hits"] += 1
            continue

        pool_db_started_at = time.perf_counter()
        pool = conn.get_pool(pool_address)
        stats["pool_db_seconds"] += time.perf_counter() - pool_db_started_at
        pool_cache[pool_cache_key] = pool

        if not pool['exists']:
            unknown_pool_protocols[pool_cache_key] = (pool_address, protocol, data)

    if not unknown_pool_protocols:
        return pool_cache, pool_metadata

    multicall_address = MULTICALL3_BY_CHAIN.get(chain_id)
    if multicall_address is None:
        stats["pool_multicall_failures"] += 1
        return pool_cache, pool_metadata

    calls = []
    call_keys = []
    for pool_cache_key, (pool_address, protocol, data) in unknown_pool_protocols.items():
        target = w3.to_checksum_address(pool_address)
        calls.append((target, True, TOKEN0_CALLDATA))
        call_keys.append((pool_cache_key, "token0"))
        calls.append((target, True, TOKEN1_CALLDATA))
        call_keys.append((pool_cache_key, "token1"))
        if data['Version'] == 'v3':
            calls.append((target, True, FEE_CALLDATA))
            call_keys.append((pool_cache_key, "fee"))

        pool_metadata[pool_cache_key] = {
            "address": pool_address,
            "protocol": protocol,
            "version": data['Version'],
            "token0": None,
            "token1": None,
            "fee": None,
        }

    try:
        stats["pool_multicall_calls"] += len(calls)
        stats["pool_multicall_pools"] += len(unknown_pool_protocols)
        multicall_started_at = time.perf_counter()
        multicall = w3.eth.contract(
            address=w3.to_checksum_address(multicall_address),
            abi=MULTICALL3_ABI,
        )
        results = multicall.functions.aggregate3(calls).call(block_identifier=block_number)
        stats["pool_multicall_seconds"] += time.perf_counter() - multicall_started_at
    except Exception as e:
        print(f"[!] Failed to prefetch pool metadata with Multicall for block {block_number}: {e}")
        stats["pool_multicall_failures"] += 1
        return pool_cache, {}

    for (pool_cache_key, field), result in zip(call_keys, results):
        success, return_data = result
        if not success:
            continue

        if field in ("token0", "token1"):
            pool_metadata[pool_cache_key][field] = decode_multicall_address(return_data)
        elif field == "fee":
            pool_metadata[pool_cache_key][field] = decode_multicall_uint24(return_data)

    return pool_cache, pool_metadata


def prefetch_token_metadata(
    w3: Web3,
    conn: MEVDatabase,
    block_number: int,
    chain_id: int,
    pool_metadata,
    stats,
) -> dict[str, TokenReturn | None]:
    token_cache: dict[str, TokenReturn | None] = {}
    token_addresses = set()

    for pool in pool_metadata.values():
        token0 = pool.get("token0")
        token1 = pool.get("token1")
        if token0:
            token_addresses.add(token0)
        if token1:
            token_addresses.add(token1)

    missing_tokens = []
    for token_address in sorted(token_addresses):
        token_data = conn.get_token_data(token_address)
        cache_key = token_address.lower()
        if token_data is not None:
            token_cache[cache_key] = token_data
        else:
            missing_tokens.append(token_address)

    if not missing_tokens:
        return token_cache

    multicall_address = MULTICALL3_BY_CHAIN.get(chain_id)
    if multicall_address is None:
        stats["token_multicall_failures"] += 1
        return token_cache

    calls = []
    call_keys = []
    for token_address in missing_tokens:
        target = w3.to_checksum_address(token_address)
        calls.append((target, True, SYMBOL_CALLDATA))
        call_keys.append((token_address, "symbol"))
        calls.append((target, True, DECIMALS_CALLDATA))
        call_keys.append((token_address, "decimals"))

    try:
        stats["token_multicall_tokens"] += len(missing_tokens)
        stats["token_multicall_calls"] += len(calls)
        multicall_started_at = time.perf_counter()
        multicall = w3.eth.contract(
            address=w3.to_checksum_address(multicall_address),
            abi=MULTICALL3_ABI,
        )
        results = multicall.functions.aggregate3(calls).call(block_identifier=block_number)
        stats["token_multicall_seconds"] += time.perf_counter() - multicall_started_at
    except Exception as e:
        print(f"[!] Failed to prefetch token metadata with Multicall for block {block_number}: {e}")
        stats["token_multicall_failures"] += 1
        return token_cache

    prefetched = {
        token_address.lower(): {
            "address": token_address,
            "symbol": None,
            "decimals": None,
        }
        for token_address in missing_tokens
    }

    for (token_address, field), result in zip(call_keys, results):
        success, return_data = result
        if not success:
            continue

        cache_key = token_address.lower()
        if field == "symbol":
            prefetched[cache_key]["symbol"] = decode_multicall_symbol(return_data)
        elif field == "decimals":
            prefetched[cache_key]["decimals"] = decode_multicall_decimals(return_data)

    for cache_key, token_data in prefetched.items():
        symbol = token_data["symbol"]
        decimals = token_data["decimals"]
        if symbol is None or decimals is None:
            continue

        token_return: TokenReturn = {
            "address": token_data["address"],
            "symbol": symbol,
            "decimals": decimals,
        }
        conn.insert_token(token_return["address"], symbol, decimals, 1)
        token_cache[cache_key] = token_return

    return token_cache


def encode_factory_call(data, token0: str, token1: str, fee: int | None):
    if data['Version'] == 'v2':
        return GET_PAIR_SELECTOR + encode(
            ["address", "address"],
            [Web3.to_checksum_address(token0), Web3.to_checksum_address(token1)],
        )

    if fee is None:
        return None

    return GET_POOL_SELECTOR + encode(
        ["address", "address", "uint24"],
        [Web3.to_checksum_address(token0), Web3.to_checksum_address(token1), int(fee)],
    )


def prefetch_factory_verifications(
    w3: Web3,
    block_number: int,
    chain_id: int,
    pool_metadata,
    enabled_dex_config,
    stats,
):
    verification_cache = {}
    multicall_address = MULTICALL3_BY_CHAIN.get(chain_id)
    if multicall_address is None:
        stats["factory_multicall_failures"] += 1
        return verification_cache

    calls = []
    call_keys = []
    for pool_cache_key, pool in pool_metadata.items():
        data = enabled_dex_config.get(pool["protocol"])
        if data is None:
            continue

        token0 = pool.get("token0")
        token1 = pool.get("token1")
        fee = pool.get("fee")
        if token0 is None or token1 is None:
            continue

        call_data = encode_factory_call(data, token0, token1, fee)
        if call_data is None:
            continue

        for factory_address in data['FactoriesByChain'].get(chain_id, []):
            calls.append((w3.to_checksum_address(factory_address), True, call_data))
            call_keys.append((pool_cache_key, pool["address"], factory_address))

    if not calls:
        return verification_cache

    try:
        stats["factory_multicall_calls"] += len(calls)
        stats["factory_multicall_pools"] += len(pool_metadata)
        multicall_started_at = time.perf_counter()
        multicall = w3.eth.contract(
            address=w3.to_checksum_address(multicall_address),
            abi=MULTICALL3_ABI,
        )
        results = multicall.functions.aggregate3(calls).call(block_identifier=block_number)
        stats["factory_multicall_seconds"] += time.perf_counter() - multicall_started_at
    except Exception as e:
        print(f"[!] Failed to prefetch factory verification with Multicall for block {block_number}: {e}")
        stats["factory_multicall_failures"] += 1
        return verification_cache

    for (pool_cache_key, pool_address, factory_address), result in zip(call_keys, results):
        success, return_data = result
        if not success:
            continue

        factory_pool = decode_multicall_address(return_data)
        if factory_pool is None:
            continue

        matches = (
            Web3.to_checksum_address(factory_pool)
            == Web3.to_checksum_address(pool_address)
        )
        verification_cache[(pool_cache_key, factory_address.lower())] = matches

    return verification_cache


def fetch_and_store_swaps_for_block_range(
    w3: Web3,
    conn: MEVDatabase,
    start_block: int,
    end_block: int,
    config_path: str = "config.yaml"
):
    """
    For a given block:
    - Fetch swap event logs directly from the blockchain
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
    range_label = str(start_block) if start_block == end_block else f"{start_block}-{end_block}"
    reference_block = end_block

    started_at = time.perf_counter()
    print_status(f"[*] Block(s) {range_label} fetching swap logs...")
    swap_logs, stats = fetch_swap_logs_for_block_range(w3, start_block, end_block, enabled_dex_config)
    print_status(f"[*] Block(s) {range_label} fetching transfer logs ({len(swap_logs)} swap logs found)...")
    transfer_logs, _ = fetch_swap_logs_for_block_range(
        w3, start_block, end_block, {"ERC20": DEX_CONFIG["ERC20"]}
    )
    transfers_by_tx: dict[str, list] = {}
    for tlog in transfer_logs:
        th = hex_value(tlog.get("transactionHash", ""))
        transfers_by_tx.setdefault(th, []).append(tlog)
    print_status(f"[*] Block(s) {range_label} enriching {len(swap_logs)} candidate swap logs...")
    swaps_found = 0
    total_swaps = 0
    pending_swaps = []
    token_cache: dict[str, TokenReturn | None] = {}
    stats.update({
        "pool_db_seconds": 0.0,
        "pool_discovery_seconds": 0.0,
        "pool_multicall_seconds": 0.0,
        "token_metadata_seconds": 0.0,
        "token_multicall_seconds": 0.0,
        "parse_seconds": 0.0,
        "insert_seconds": 0.0,
        "new_pools": 0,
        "token_cache_misses": 0,
        "token_cache_hits": 0,
        "pool_cache_hits": 0,
        "pool_multicall_calls": 0,
        "pool_multicall_pools": 0,
        "pool_multicall_failures": 0,
        "factory_multicall_seconds": 0.0,
        "factory_multicall_calls": 0,
        "factory_multicall_pools": 0,
        "factory_multicall_hits": 0,
        "factory_multicall_misses": 0,
        "factory_multicall_failures": 0,
        "token_multicall_calls": 0,
        "token_multicall_tokens": 0,
        "token_multicall_failures": 0,
        "pool_metadata_failures": 0,
        "parse_failures": 0
    })
    pool_cache, pool_metadata = prefetch_pool_metadata(
        w3,
        conn,
        reference_block,
        chain_id,
        swap_logs,
        enabled_dex_config,
        stats,
    )
    factory_verification_cache = prefetch_factory_verifications(
        w3,
        reference_block,
        chain_id,
        pool_metadata,
        enabled_dex_config,
        stats,
    )
    token_cache.update(prefetch_token_metadata(
        w3,
        conn,
        reference_block,
        chain_id,
        pool_metadata,
        stats,
    ))

    def get_cached_token(token_address: str) -> TokenReturn | None:
        cache_key = token_address.lower()
        if cache_key in token_cache:
            stats["token_cache_hits"] += 1
            return token_cache[cache_key]

        token_data = conn.get_token_data(token_address)
        if token_data is None:
            stats["token_cache_misses"] += 1
            token_started_at = time.perf_counter()
            token_data = cache_token_symbol(w3, conn, token_address)
            stats["token_metadata_seconds"] += time.perf_counter() - token_started_at

        token_cache[cache_key] = token_data
        return token_data

    for candidate_index, log in enumerate(swap_logs, start=1):
        if not log['topics']:
            continue

        if len(log['topics']) < 1:
            continue

        tx_hash = hex_value(log.get('transactionHash', ''))
        swap_block_number = log_block_number(log, start_block)
        try:
            # Check if pool exists
            pool_cache_key = log['address'].lower()
            if pool_cache_key in pool_cache:
                stats["pool_cache_hits"] += 1
                pool = pool_cache[pool_cache_key]
            else:
                pool_db_started_at = time.perf_counter()
                pool = conn.get_pool(log['address'])
                stats["pool_db_seconds"] += time.perf_counter() - pool_db_started_at
                pool_cache[pool_cache_key] = pool

            if not pool['exists']:
                pool_discovery_started_at = time.perf_counter()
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
                        prefetched_pool = pool_metadata.get(pool_cache_key, {})
                        token0 = prefetched_pool.get("token0")
                        token1 = prefetched_pool.get("token1")
                        if token0 is None or token1 is None:
                            try:
                                token0, token1 = get_pair_tokens(w3, log['address'], data['PairAbi'])
                            except Exception as e:
                                stats["pool_metadata_failures"] += 1
                                print_status_message(
                                    f"[!] Skipping candidate pool {log['address']} in tx {tx_hash}: "
                                    f"could not read token0/token1 ({e})"
                                )
                                continue

                        # Check if the DEX was created by one of the factory
                        for ftry in factories:
                            verification_key = (pool_cache_key, ftry.lower())
                            is_verified_pool = factory_verification_cache.get(verification_key)
                            if is_verified_pool is None:
                                stats["factory_multicall_misses"] += 1
                                is_verified_pool = is_DEX_from_this_factory(
                                    w3,
                                    log['address'],
                                    ftry,
                                    data['FactoryAbi'],
                                    token0,
                                    token1,
                                )
                            else:
                                stats["factory_multicall_hits"] += 1

                            if is_verified_pool:
                                # Update this pool into the pools list
                                conn.insert_pool(log['address'], data['Protocol'], token0, token1, "v2")
                                stats["new_pools"] += 1
                                pool['exists'] = True
                                pool['protocol'] = protocol
                                pool['token0'] = token0
                                pool['token1'] = token1

                                # Check token data in db. Scrape it if it doesn't exist
                                token0_cache = get_cached_token(token0)
                                token1_cache = get_cached_token(token1)
                                break

                    # Process for v3 structure
                    elif data['Version'] == 'v3':
                        # Load token0 and token1 based on this item
                        prefetched_pool = pool_metadata.get(pool_cache_key, {})
                        token0 = prefetched_pool.get("token0")
                        token1 = prefetched_pool.get("token1")
                        fee = prefetched_pool.get("fee")
                        if token0 is None or token1 is None or fee is None:
                            try:
                                token0, token1, fee = get_pair_tokens(w3, log['address'], data['PairAbi'], True)
                            except Exception as e:
                                stats["pool_metadata_failures"] += 1
                                print_status_message(
                                    f"[!] Skipping candidate pool {log['address']} in tx {tx_hash}: "
                                    f"could not read token0/token1/fee ({e})"
                                )
                                continue

                        # Check if the DEX was created by one of the factory
                        for ftry in factories:
                            verification_key = (pool_cache_key, ftry.lower())
                            is_verified_pool = factory_verification_cache.get(verification_key)
                            if is_verified_pool is None:
                                stats["factory_multicall_misses"] += 1
                                is_verified_pool = is_DEX_from_this_factory(
                                    w3,
                                    log['address'],
                                    ftry,
                                    data['FactoryAbi'],
                                    token0,
                                    token1,
                                    fee,
                                )
                            else:
                                stats["factory_multicall_hits"] += 1

                            if is_verified_pool:
                                # Update this pool into the pools list
                                conn.insert_pool(log['address'], data['Protocol'], token0, token1, str(fee))
                                stats["new_pools"] += 1
                                pool['exists'] = True
                                pool['fee_tier'] = str(fee)
                                pool['protocol'] = protocol
                                pool['token0'] = token0
                                pool['token1'] = token1

                                # Check token data in db. Scrape it if it doesn't exist
                                token0_cache = get_cached_token(token0)
                                token1_cache = get_cached_token(token1)
                                break
                stats["pool_discovery_seconds"] += time.perf_counter() - pool_discovery_started_at

            # Late check if pool was found (and added)
            if not pool['exists']:
                continue

            token0 = pool.get('token0', '')
            token1 = pool.get('token1', '')
            token0_cache = get_cached_token(token0)
            token1_cache = get_cached_token(token1)

            # Late check to ensure tokens were correctly collected
            if token0_cache is None or token1_cache is None:
                print_status_message(f"[x] Error parsing log. Could not gather data for tokens in transaction: {tx_hash}")
                continue

            # Action based on protocol
            protocol_config = DEX_CONFIG[pool['protocol']]
            print_status(
                f"[+] Parsing swaps: {candidate_index}/{len(swap_logs)} "
                f"| {protocol_config['Protocol']} ({protocol_config['Version']}) "
                f"| tx {tx_hash[:12]}..."
            )
            parse_started_at = time.perf_counter()
            parser_args = (
                log,
                tx_hash,
                w3,
                protocol_config['PairAbi'],
                token0_cache,
                token1_cache,
                CHAIN_CONFIG[chain_id],
            )
            if pool['protocol'] == 'uniswap_v3':
                swap = protocol_config['Parser'](*parser_args, pool.get('fee_tier'))
            else:
                swap = protocol_config['Parser'](*parser_args)
            stats["parse_seconds"] += time.perf_counter() - parse_started_at
            
            if swap is not None:
                swap['protocol'] = pool['protocol']

            if swap is None:
                stats["parse_failures"] += 1
                # Could not parse
                if pool['protocol'] == 'uniswap_v2':
                    print_status_message(f"[x] Error parsing log. Protocol: {pool['protocol']}")
                continue

            swap['block_number'] = swap_block_number
            pending_swaps.append(swap)
            swaps_found += 1

        except Exception as e:
            print_status_message(f"[!] Failed to decode swap log in tx {tx_hash}: {e}")
            continue

    tx_groups: dict[str, list] = {}
    for s in pending_swaps:
        tx_groups.setdefault(s['tx_hash'], []).append(s)
    # Pass conn and block_number so normalise_transaction_swaps can look up
    # a historical WETH/USD price from the database before falling back to Kraken
    for tx_hash, tx_swaps in tx_groups.items():
        block_num = tx_swaps[0].get('block_number') if tx_swaps else None
        normalise_transaction_swaps(tx_swaps, conn=conn, block_number=block_num)
    
    # Aggregate and escalate swap values to the transaction layer
    # We are doing this on a transaction by transaction level, so create a list to accumulate all the db inserts / updates
    pool_addresses = set(pool_cache.keys())
    all_flow_rows: list[dict] = []
    tx_usd_rows: list[tuple] = []

    # Iterate through transactions again
    for tx_hash, tx_swaps in tx_groups.items():
        # Build price anchors for each token. Do we need it accross transactions? Pass in the anchors and the 
        # function just appends / updates if this becomes necessary. I assume this will give us a live updating
        # price anchor that flows with transactions and keeps memory from past transactions.
        price_anchors = build_swap_price_anchors(tx_swaps)
        tx_flows = compute_transaction_flows(
            tx_hash=tx_hash,
            transfer_logs=transfers_by_tx.get(tx_hash, []),
            swap_price_anchors=price_anchors,
            token_cache=token_cache,
            pool_addresses=pool_addresses,
        )

        # Intermediate hop tokens only move pool-to-pool so they never appear in
        # the Transfer-log filter above.  Backfill them from the swap records so
        # every leg of a multi-hop arbitrage has a row in transaction_token_flows.
        tx_flows.extend(
            backfill_swap_flows(tx_hash, tx_swaps, tx_flows, price_anchors, token_cache)
        )

        # Add flows to a total
        all_flow_rows.extend(tx_flows)

        notionals = [s["normalised_usd_value"] for s in tx_swaps if s.get("normalised_usd_value") is not None]
        value_usd_notional = max(notionals) if notionals else None
        value_usd_volume = sum(notionals) if notionals else None

        # A single swap is value-neutral by construction: amount_in's USD value
        # equals amount_out's USD value at the swap moment. Profit only emerges
        # when an address closes a loop across multiple swaps. Overwrite profit
        # here to tidy data
        if len(tx_swaps) == 1:
            value_usd_profit = 0.0
            value_usd_profit_address = None
        else:
            # Profit sums each address's net USD across all tokens, then picks
            # the best-rewarded address. If an address moved any token we
            # couldn't price (e.g. TRIBE in TRIBE->FEI->USDC where only the
            # last leg is anchored), zero that address's profit out — the
            # priced legs otherwise read as pure profit.

            profit_by_address: dict[str, float] = {}
            unpriced_movers: set[str] = set()         # This is token movements that are unpriced as there is no token value

            # For each flow movement of the transaction (for this transaction)
            for f in tx_flows:
                addr = f["address"]

                # If the net profit was not calculated
                if f["usd_net"] is None:
                    # If the raw amount in didn't equeal the row amount out.
                    if int(f["raw_amount_in"]) != int(f["raw_amount_out"]):
                        # There was a price movement, but we don't know what / how much. Add the address to the flag list
                        unpriced_movers.add(addr)

                    # Skip this address as there was no net value
                    continue

                # Add the value of this flow into the profit / loss of the address
                profit_by_address[addr] = profit_by_address.get(addr, 0.0) + f["usd_net"]

            # Null the net value of any addresses with unpriced movements. This will possibly lost some data, but will also reduce bad data.
            for addr in unpriced_movers:
                profit_by_address[addr] = 0.0

            # If this address had profit
            if profit_by_address:
                # Get the address that profited, and by how much
                value_usd_profit_address = max(profit_by_address, key=lambda a: profit_by_address[a])
                value_usd_profit = profit_by_address[value_usd_profit_address]
            else:
                value_usd_profit = None
                value_usd_profit_address = None

        # Classify the tx based on what the user-side net spent / received.
        # buy = base spent for other; sell = base received for other; trade =
        # token-to-token or cross-base swap; arb = single-currency loop.
        trade_type = classify_transaction_trade_type(tx_flows, CHAIN_CONFIG[chain_id])

        # Store the line item ready to be rolled up into the transactions table
        tx_usd_rows.append((value_usd_notional, value_usd_volume, value_usd_profit, value_usd_profit_address, trade_type, tx_hash))

    # Emit a single summary line for any noisy per-tx flow warnings this block produced.
    flush_flow_warnings()

    # Load all flows and rolled up values into the db
    conn.insert_transaction_flows(all_flow_rows)
    conn.update_transaction_usd_values(tx_usd_rows)

    swap_rows = [
        (
            s['tx_hash'],
            s.get('swap_index', 0),
            s['pair_address'],
            s['sender'],
            s['to_address'],
            s['token0'],
            s['token1'],
            s['token_in']['address'],
            s['token_out']['address'],
            s['amount_in'],
            s['amount_out'],
            s['fee_tier'],
            s.get('protocol', 'unknown'),
            s['direction'],
            s.get('price_token1_per_token0', ''),
            s.get('price_token0_per_token1', ''),
            s['block_number'],
            s.get('base_value'),
            s.get('base_value_type'),
            s['base_value_token']['symbol'] if s.get('base_value_token') is not None else None,
            s.get('base_value_role'),
            s.get('normalised_usd_value'),
            s.get('normalisation_status'),
        )
        for s in pending_swaps
    ]
    insert_started_at = time.perf_counter()
    conn.insert_swaps(swap_rows)
    stats["insert_seconds"] += time.perf_counter() - insert_started_at

    # Second normalisation pass after insertion
    # Now that swaps are in the database, block_inference can find
    # stable/WETH swaps from the same block to derive a historical ETH price
    # This upgrades any swaps that fell back to Kraken during the first pass
    upgrade_rows = []
    for tx_hash, tx_swaps in tx_groups.items():
        # Only re-normalise swaps that used fallback_market_price
        needs_upgrade = any(
            s.get('normalisation_status') == 'fallback_market_price'
            for s in tx_swaps
        )
        if not needs_upgrade:
            continue

        block_num = tx_swaps[0].get('block_number') if tx_swaps else None
        normalise_transaction_swaps(tx_swaps, conn=conn, block_number=block_num)

        # Collect updated values for database update
        for s in tx_swaps:
            if s.get('normalisation_status') == 'block_inference':
                upgrade_rows.append((
                    s.get('normalised_usd_value'),
                    s.get('normalisation_status'),
                    s['tx_hash'],
                    s.get('swap_index', 0),
                ))

    # Write upgrades back to database
    if upgrade_rows:
        cursor = conn.conn.cursor()
        cursor.executemany('''
            UPDATE swaps
            SET normalised_usd_value = ?, normalisation_status = ?
            WHERE tx_hash = ? AND swap_index = ?
        ''', upgrade_rows)
        conn.conn.commit()
        print(f"[+] Upgraded {len(upgrade_rows)} swap(s) to block_inference pricing")


    elapsed_seconds = time.perf_counter() - started_at
    print_status_message(
        f"[✓] Block(s) {range_label} done | {swaps_found} swaps | {stats['new_pools']} new pools | {elapsed_seconds:.1f}s"
    )
    return swaps_found


def fetch_and_store_swaps_for_block(
    w3: Web3,
    conn: MEVDatabase,
    block_number: int,
    config_path: str = "config.yaml"
):
    return fetch_and_store_swaps_for_block_range(w3, conn, block_number, block_number, config_path)


def contiguous_block_chunks(block_numbers: list[int], chunk_size: int = SWAP_BLOCK_CHUNK_SIZE):
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")

    chunk = []
    previous_block = None
    for block_number in block_numbers:
        starts_new_chunk = (
            previous_block is not None
            and block_number != previous_block + 1
        )
        if chunk and (starts_new_chunk or len(chunk) >= chunk_size):
            yield chunk
            chunk = []

        chunk.append(block_number)
        previous_block = block_number

    if chunk:
        yield chunk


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
    block_numbers = list(range(start_block, start_block + total_blocks))
    process_blocks(w3, conn, block_numbers)


def process_blocks(w3, conn, block_numbers: list[int]):
    """
    SCRUM-75: Process specific block numbers and show one overall CLI progress bar.
    """
    total_blocks = len(block_numbers)
    total_swaps_found = 0

    if total_blocks == 0:
        print("\n[+] Finished processing 0 blocks. Total swaps found: 0")
        return

    processed_blocks = 0
    for chunk in contiguous_block_chunks(block_numbers):
        for block_number in chunk:
            processed_blocks += 1
            print_block_progress(processed_blocks, total_blocks, block_number)
            fetch_and_store_block(w3, conn, block_number)

        print()
        swaps_found = fetch_and_store_swaps_for_block_range(w3, conn, chunk[0], chunk[-1])
        total_swaps_found += swaps_found

    print()  # move to next line after progress bar finishes
    print(f"\n[+] Finished processing {total_blocks} blocks. Total swaps found: {total_swaps_found}")
