from decimal import Decimal, localcontext

from web3 import Web3
from web3.types import LogReceipt
from eth_abi.abi import decode

from src.config.classes import AbiEntry, ChainConfig, SwapRecord, TokenReturn
from src.config.globals import Q96, PRICE_PRECISION


def sqrt_price_x96_to_price(
    sqrt_price_x96: int,
    token0_decimals: int = 0,
    token1_decimals: int = 0,
) -> Decimal:
    with localcontext() as context:
        context.prec = PRICE_PRECISION
        # Uniswap V3 stores sqrt(price) multiplied by 2^96, so we divide by
        # 2^96 and square it to get the raw token1/token0 price.
        raw_price = Decimal(sqrt_price_x96) ** 2 / Decimal(Q96) ** 2
        # ERC-20 amounts are stored in their smallest units, so adjust the raw
        # pool price into a normal human-readable token price.
        decimal_adjustment = Decimal(10) ** (token0_decimals - token1_decimals)
        return raw_price * decimal_adjustment


def format_decimal(value: Decimal) -> str:
    return format(value, "f")

def uniswap_v3(
    log: LogReceipt,
    tx_hash: str,
    w3: Web3,
    abi: list[AbiEntry],
    token0: TokenReturn,
    token1: TokenReturn,
    chain_config: ChainConfig,
    fee_tier: str | None = None,
) -> SwapRecord | None:
    try:
        decoded = decode(
            ['int256', 'int256', 'uint160', 'uint128', 'int24'],
            bytes(log['data'])
        )

        # sender and recipient are indexed topics, so the log data only holds
        # these five non-indexed Swap event values, in this exact order.
        amount0, amount1, sqrt_price_x96, liquidity, tick = decoded

        if amount0 == 0 or amount1 == 0:
            return None

        if fee_tier is None:
            try:
                pool_contract = w3.eth.contract(address=w3.to_checksum_address(log['address']), abi=abi)
                fee_tier = str(pool_contract.functions.fee().call())
            except Exception as e:
                print(f'[x] Error parsing uniswap_v3: {e}')
                return None
        
        if amount0 > 0 and amount1 < 0:
            amount_in  = Decimal(amount0)  / Decimal(10**token0['decimals'])
            amount_out = Decimal(-amount1) / Decimal(10**token1['decimals'])
            token_in, token_out, direction = token0, token1, 'right'
        elif amount1 > 0 and amount0 < 0:
            amount_in  = Decimal(amount1)  / Decimal(10**token1['decimals'])
            amount_out = Decimal(-amount0) / Decimal(10**token0['decimals'])
            token_in, token_out, direction = token1, token0, 'left'
        else:
            return None

        sender = Web3.to_checksum_address('0x' + log['topics'][1].hex()[-40:])
        to_address = Web3.to_checksum_address('0x' + log['topics'][2].hex()[-40:])

        price_token1_per_token0 = sqrt_price_x96_to_price(
            sqrt_price_x96,
            token0_decimals=token0['decimals'],
            token1_decimals=token1['decimals'],
        )
        if price_token1_per_token0 == 0:
            return None

        price_token0_per_token1 = Decimal(1) / price_token1_per_token0

        if token_in['symbol'] in chain_config['stable_symbols']:
            base_value, base_value_type, base_value_token, base_value_role = str(amount_in), 'stable', token_in, 'in'
        elif token_out['symbol'] in chain_config['stable_symbols']:
            base_value, base_value_type, base_value_token, base_value_role = str(amount_out), 'stable', token_out, 'out'
        elif Web3.to_checksum_address(token_in['address']) == chain_config['native_token']:
            base_value, base_value_type, base_value_token, base_value_role = str(amount_in), 'native', token_in, 'in'
        elif Web3.to_checksum_address(token_out['address']) == chain_config['native_token']:
            base_value, base_value_type, base_value_token, base_value_role = str(amount_out), 'native', token_out, 'out'
        else:
            base_value, base_value_type, base_value_token, base_value_role = None, None, None, None

        swap: SwapRecord = {
            'amount_in': str(amount_in),
            'amount_out': str(amount_out),
            'direction': direction,
            'fee_tier': fee_tier,
            'pair_address': log['address'],
            'protocol': 'uniswap_v3',
            'sender': sender,
            'swap_index': log.get('logIndex', 0),
            'to_address': to_address,
            'token0': token0['address'],
            'token1': token1['address'],
            'token_in': token_in,
            'token_out': token_out,
            'tx_hash': tx_hash,
            'price_token1_per_token0': format_decimal(price_token1_per_token0),
            'price_token0_per_token1': format_decimal(price_token0_per_token1),
            'base_value': base_value,
            'base_value_type': base_value_type,
            'base_value_token': base_value_token,
            'base_value_role': base_value_role
        }

        return swap

    except Exception as e:
        print(f'[x] Error parsing uniswap_v3: {e}')
        return None
