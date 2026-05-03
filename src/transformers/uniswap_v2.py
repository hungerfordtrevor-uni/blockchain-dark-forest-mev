from decimal import Decimal
from web3 import Web3
from web3.types import LogReceipt
from eth_abi.abi import decode

from src.dexConfig.classes import AbiEntry, ChainConfig, SwapRecord, TokenReturn

def uniswap_v2(log: LogReceipt, tx_hash: str, w3: Web3, abi: list[AbiEntry], token0: TokenReturn, token1: TokenReturn, chain_config: ChainConfig) -> SwapRecord | None:
    try:
        decoded = decode(['uint256', 'uint256', 'uint256', 'uint256'], bytes(log['data']))

        amount0_in, amount1_in, amount0_out, amount1_out = decoded

        # Calculate amounts
        if amount0_in > 0:
            amount_in = amount0_in / Decimal(10**token0['decimals'])
        else:
            amount_in = Decimal(amount1_in) / Decimal(10**token1['decimals'])
        if amount0_out > 0:
            amount_out = Decimal(amount0_out) / Decimal(10**token0['decimals'])
        else:
            amount_out = Decimal(amount1_out) / Decimal(10**token1['decimals'])

        token_in = token0 if amount0_in > 0 else token1
        token_out = token0 if amount0_out > 0 else token1

        direction = 'left' if token_out['address'] == token0['address'] else 'right'

        sender = Web3.to_checksum_address('0x' + log['topics'][1].hex()[-40:])
        to_address = Web3.to_checksum_address('0x' + log['topics'][2].hex()[-40:])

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
            'fee_tier': 'v2',
            'pair_address': log['address'],
            'protocol': 'uniswap_v2',
            'sender': sender,
            'swap_index': log.get('logIndex', 0),
            'to_address': to_address,
            'token0': token0['address'],
            'token1': token1['address'],
            'token_in': token_in,
            'token_out': token_out,
            'tx_hash': tx_hash,
            'base_value': base_value,
            'base_value_type': base_value_type,
            'base_value_token': base_value_token,
            'base_value_role': base_value_role
        }

        return swap

    except Exception as e:
        print(f'[x] Error parsing uniswap_v2: {e}')
        return None
