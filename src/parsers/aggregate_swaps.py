from collections import defaultdict
from decimal import Decimal

from src.config.dex_config import DEX_CONFIG
from src.config.classes import ChainConfig, TokenReturn
from src.config.globals import ZERO_ADDRESS

# Counters that accumulate across all transactions in one block scrape.
# The scraper calls flush_flow_warnings() once per block to emit a single
# summary line instead of one noisy print per transaction.
_missing_metadata_count = 0
_backfill_count = 0


def flush_flow_warnings() -> None:
    """Print a one-line summary of flow warnings collected since the last call, then reset."""
    global _missing_metadata_count, _backfill_count
    parts = []
    if _missing_metadata_count:
        parts.append(f"{_missing_metadata_count} missing token metadata (defaulted to 18 decimals)")
    if _backfill_count:
        parts.append(f"{_backfill_count} intermediate hop token(s) backfilled")
    if parts:
        print(f"[~] Flow warnings: {'; '.join(parts)}")
    _missing_metadata_count = 0
    _backfill_count = 0


def build_swap_price_anchors(tx_swaps: list[dict]) -> dict[str, Decimal]:
    """
    Derive a per-tx map of token_address -> USD price from swap normalisation.

    normalised_usd_value is the USD notional of the swap, so both legs can be
    priced symmetrically:
        price(token_in)  = normalised_usd_value / amount_in
        price(token_out) = normalised_usd_value / amount_out

    When the same token is anchored by multiple swaps in the tx, the highest-
    confidence swap wins.

    The return here is basically map[token_address_string]per_token_value
    """

    anchors: dict[str, Decimal] = {}
    confidence: dict[str, int] = {}

    # A swap's normalised price is only as good as the swap that produced it.
    # Stable-anchored swaps are exact, tx-inferred WETH prices are tight to the
    # block, and market-fallback prices may be seconds-to-minutes stale.
    anchor_confidence = {
        "already_stable": 3,
        "transaction_inference": 2,
        "fallback_market_price": 1,
    }

    # For each swap
    for swap in tx_swaps:
        # Read the normalised value. If it isn't there (no native or stable tokens), move on as this
        # swap cannot derive useful insights
        usd_value = swap.get("normalised_usd_value", None)
        if usd_value is None:
            continue

        # Read confidencce in price. If it is an unknown status, ignore and move on
        rank = anchor_confidence.get(swap["normalisation_status"], 0)
        if rank == 0:
            continue

        # Convert price to decimal type
        usd = Decimal(str(usd_value))

        # For each token+value set (in value, out value)
        for token_field, amount_field in (
            ("token_in", "amount_in"),
            ("token_out", "amount_out"),
        ):
            # Read values
            token = swap[token_field]
            amount = swap[amount_field]
            # There was nothing here, move on
            if token is None or amount is None:
                continue
            
            # Attempt to convert (may be a bad value. Skip it if yes, it's incompatible)
            try:
                amount_dec = Decimal(str(amount))
            except Exception:
                continue
            if amount_dec == 0:
                continue

            # Lower the address for confidence in consistency.
            address = token["address"].lower()
            # Determine if this price is more confident. Amount_in always stores (default
            # when nothing is present is 0), so this is primarily checking the confidence of
            # amount_out and any subsequent swaps of this token. Take the first, highest
            # confidence token
            if rank <= confidence.get(address, 0):
                continue

            # Anchor the price as the most accurate price for this address
            anchors[address] = usd / amount_dec
            # Store the confidence of this address, it will be used in subsequent runs.
            confidence[address] = rank

    return anchors


def _topic_to_address(topic) -> str:
    """
    Helper function to extract an address from a topic. Expected to be called with
    topic[1] or topic[2] for sender and receiver.
    """
    raw = topic.hex() if hasattr(topic, "hex") else topic
    if raw.startswith("0x"):
        raw = raw[2:]
    return "0x" + raw[-40:].lower()


def compute_transaction_flows(
    tx_hash: str,
    transfer_logs: list,
    swap_price_anchors: dict[str, Decimal],
    token_cache: dict[str, TokenReturn | None],
    pool_addresses: set[str],
) -> list[dict]:
    """
    Aggregate ERC-20 Transfer logs for a single transaction into per-address,
    per-token net flow rows.

    One row per (token, address) pair, where address is any non-pool,
    non-zero participant that sent or received the token in the tx. usd_price
    is set when the token appeared in a priced swap in the same tx.
    """
    # Read the kekkak from the global config
    transfer_topic = DEX_CONFIG["ERC20"]["Keccak"]
    # Initiate variables
    raw_in: dict[tuple[str, str], int] = defaultdict(int)
    raw_out: dict[tuple[str, str], int] = defaultdict(int)

    # For each log event
    for log in transfer_logs:
        # Same as when we are scraping swaps, ignore anything where we won't have the desired data
        topics = log.get("topics", [])
        if len(topics) < 3:
            continue

        # Convert the topic event signature to a hex if it is hexBytes etc, else use itself (already converted)
        sig = topics[0].hex() if hasattr(topics[0], "hex") else topics[0]
        if sig != transfer_topic:
            # Not and ERC20 event
            continue

        # Normalise address and read the from / to
        token = log["address"].lower()
        frm = _topic_to_address(topics[1])
        to = _topic_to_address(topics[2])

        # Read the data of the swap
        data = log["data"]
        # Convert transfer amount from hex to int
        raw_data = data.hex() if hasattr(data, "hex") else data
        try:
            amount = int(raw_data, 16)
        except (TypeError, ValueError):
            continue

        # Exclude all from and to addresses that are the zero address (mint/burn) or pool addresses (internal transfer)
        # Then record that actual value in and out of user wallets. This is an accumuated total of token/value transfered
        if frm != ZERO_ADDRESS and frm not in pool_addresses:
            raw_out[(frm, token)] += amount
        if to != ZERO_ADDRESS and to not in pool_addresses:
            raw_in[(to, token)] += amount

    # We should now have to total amount in, and out, for the transaction.
    # Next, we need to build the flow of transactions (list of transactions which are []map[token_address_string]token_value)

    flows: list[dict] = []
    holder_token_pairs = set(raw_in.keys()) | set(raw_out.keys())

    # For each address (from or to) and the token moved
    for address, token in holder_token_pairs:
        # Read the token symbol from the db
        token_data = token_cache.get(token)
        if token_data is None:
            global _missing_metadata_count
            _missing_metadata_count += 1
            symbol = token[:8] + "."
            decimals = 18
        else:
            symbol = token_data["symbol"]
            decimals = token_data["decimals"]

        # Read the raw in and raw out of the token from that address
        r_in = raw_in.get((address, token), 0)
        r_out = raw_out.get((address, token), 0)

        # Scale out the value
        scale = Decimal(10 ** decimals)

        # Convert the total in / out back to USD value
        amount_in = Decimal(r_in) / scale
        amount_out = Decimal(r_out) / scale
        net = amount_in - amount_out
        usd_price = swap_price_anchors.get(token)
        usd_net = float(net * usd_price) if usd_price is not None else None

        # Add this amount to the flow of tokens
        flows.append({
            "tx_hash": tx_hash,
            "token_address": token,
            "token_symbol": symbol,
            "decimals": decimals,
            "address": address,
            "raw_amount_in": str(r_in),
            "raw_amount_out": str(r_out),
            "amount_in": str(amount_in),
            "amount_out": str(amount_out),
            "net_amount": str(net),
            "usd_price": float(usd_price) if usd_price is not None else None,
            "usd_net": usd_net,
        })

    return flows


def backfill_swap_flows(
    tx_hash: str,
    tx_swaps: list[dict],
    existing_flows: list[dict],
    swap_price_anchors: dict[str, Decimal],
    token_cache: dict[str, "TokenReturn | None"],
) -> list[dict]:
    """
    Intermediate hop tokens in multi-hop arbitrage (e.g. A and B in WETH→A→B→WETH)
    only ever move pool-to-pool, so compute_transaction_flows never records them —
    it filters out any transfer where both sender and receiver are pool addresses.
    This function closes that gap by synthesising flow rows from the swap records,
    which DO capture every leg regardless of who holds the tokens.
    """
    tokens_with_flows = {f["token_address"] for f in existing_flows}

    # Accumulate how much of each intermediate token moved through the tx.
    # token_in of a swap  = token sent INTO the pool → counts as "out" from net perspective.
    # token_out of a swap = token received FROM the pool → counts as "in" from net perspective.
    token_amounts_in: dict[str, Decimal] = defaultdict(Decimal)
    token_amounts_out: dict[str, Decimal] = defaultdict(Decimal)
    token_info: dict[str, dict] = {}

    for swap in tx_swaps:
        token_in = swap.get("token_in")
        token_out = swap.get("token_out")
        pair_address = swap.get("pair_address", "")
        if isinstance(pair_address, str):
            pair_address = pair_address.lower()

        if token_out is not None:
            addr = token_out["address"].lower()
            if addr not in tokens_with_flows:
                try:
                    token_amounts_in[addr] += Decimal(str(swap["amount_out"]))
                except Exception:
                    pass
                token_info.setdefault(addr, {
                    "symbol":       token_out.get("symbol") or addr[:8] + ".",
                    "decimals":     token_out.get("decimals", 18),
                    "pair_address": pair_address,
                })

        if token_in is not None:
            addr = token_in["address"].lower()
            if addr not in tokens_with_flows:
                try:
                    token_amounts_out[addr] += Decimal(str(swap["amount_in"]))
                except Exception:
                    pass
                token_info.setdefault(addr, {
                    "symbol":       token_in.get("symbol") or addr[:8] + ".",
                    "decimals":     token_in.get("decimals", 18),
                    "pair_address": pair_address,
                })

    backfilled: list[dict] = []
    missing_tokens = (
        set(token_amounts_in.keys()) | set(token_amounts_out.keys())
    ) - tokens_with_flows

    for addr in missing_tokens:
        info = token_info.get(addr, {})
        symbol       = info.get("symbol") or addr[:8] + "."
        decimals     = info.get("decimals", 18)
        pair_address = info.get("pair_address") or addr

        amount_in  = token_amounts_in.get(addr, Decimal(0))
        amount_out = token_amounts_out.get(addr, Decimal(0))

        if amount_in == 0 and amount_out == 0:
            continue

        net   = amount_in - amount_out
        scale = Decimal(10 ** decimals)
        usd_price = swap_price_anchors.get(addr)
        usd_net   = float(net * usd_price) if usd_price is not None else None

        global _backfill_count
        _backfill_count += 1

        backfilled.append({
            "tx_hash":        tx_hash,
            "token_address":  addr,
            "token_symbol":   symbol,
            "decimals":       decimals,
            "address":        pair_address,
            "raw_amount_in":  str(int(amount_in * scale)),
            "raw_amount_out": str(int(amount_out * scale)),
            "amount_in":      str(amount_in),
            "amount_out":     str(amount_out),
            "net_amount":     str(net),
            "usd_price":      float(usd_price) if usd_price is not None else None,
            "usd_net":        usd_net,
        })

    return backfilled


def classify_transaction_trade_type(
    tx_flows: list[dict],
    chain_config: ChainConfig,
) -> str | None:
    """
    Label a transaction as buy / sell / trade / arb based on net token movement
    across all non-pool addresses (pools are already excluded from tx_flows).

    Definitions:
      - buy:   native or stable was net-spent and another token was net-received
      - sell:  native or stable was net-received and another token was net-spent
      - trade: no net movement of native or stable (pure token-to-token),
               OR a cross-base swap (e.g. WETH↔USDC, USDC↔DAI)
      - arb:   only native/stable moved on net, with no other-token net residual
               (a single-currency loop like WETH→ALT→WETH; profit/loss falls out
               as the net sign)
      - None:  no classifiable net movement
    """
    native = chain_config['native_token'].lower()
    stables = chain_config['stable_symbols']

    # Net raw movement per token across every non-pool address.
    # Router pass-throughs cancel here (in == out), so a residual only appears
    # for addresses on the user side of the swap.
    net_by_token: dict[str, int] = defaultdict(int)
    kind_by_token: dict[str, str] = {}

    for f in tx_flows:
        token = f['token_address'].lower()
        try:
            # Read the raw amount in and out of this token
            r_in = int(f['raw_amount_in'])
            r_out = int(f['raw_amount_out'])
        except (TypeError, ValueError):
            continue

        # Add this token into the dict with its value
        net_by_token[token] += r_in - r_out

        # If it doesn't exist in the token/type dict, add it
        if token not in kind_by_token:
            if token == native:
                kind_by_token[token] = 'native'
            elif f['token_symbol'] in stables:
                kind_by_token[token] = 'stable'
            else:
                kind_by_token[token] = 'other'

    # Prime the movement variables
    stable_in = stable_out = native_in = native_out = other_in = other_out = False

    # For each token in the movement
    for token, net in net_by_token.items():
        # If it didn't move, ignore it
        if net == 0:
            continue
        # If a movement was a base token, register the base
        if kind_by_token[token] == 'stable':
            if net > 0: stable_in = True
            else:       stable_out = True
        elif kind_by_token[token] == 'native':
            if net > 0: native_in = True
            else:       native_out = True
        else:
            if net > 0: other_in = True
            else:       other_out = True

    # Pure token-to-token (no native/stable involvement)
    if not stable_in and not stable_out and not native_in and not native_out:
        if other_in or other_out:
            return 'trade'
        return None

    # Check based on the out being a stable token
    if stable_out:
        if stable_in:
            return 'arb'
        if native_in:
            return 'sell'

    # Check based on the out being a native token
    if native_out:
        if native_in:
            return 'arb'
        if stable_in:
            return 'buy'

    # Mixed: base on both sides AND other token movement — closest meaning is trade.
    return 'trade'
