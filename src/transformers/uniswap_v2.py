from web3 import Web3
from web3.types import LogReceipt
from eth_abi.abi import decode

from src.dexConfig.classes import AbiEntry, SwapRecord, TokenReturn


def uniswap_v2(log: LogReceipt, tx_hash: str, w3: Web3, abi: list[AbiEntry], token0: TokenReturn, token1: TokenReturn) -> SwapRecord | None:
    try:
        decoded = decode(['uint256', 'uint256', 'uint256', 'uint256'], bytes(log['data']))

        amount0_in, amount1_in, amount0_out, amount1_out = decoded

        # Calculate amounts
        if amount0_in > 0:
            amount_in = amount0_in / 10**token0['decimals']
        else:
            amount_in = amount1_in / 10**token1['decimals']
        if amount0_out > 0:
            amount_out = amount0_out / 10**token0['decimals']
        else:
            amount_out = amount1_out / 10**token1['decimals']

        direction = 'left' if amount0_out > 0 else 'right'

        token_in = token0 if amount0_in > 0 else token1
        token_out = token0 if amount0_out > 0 else token1

        sender = Web3.to_checksum_address('0x' + log['topics'][1].hex()[-40:])
        to_address = Web3.to_checksum_address('0x' + log['topics'][2].hex()[-40:])

        swap: SwapRecord = {
            'amount_in': str(amount_in),
            'amount_out': str(amount_out),
            'direction': direction,
            'fee_tier': 'v2',
            'pair_address': log['address'],
            'protocol': 'uniswap_v2',
            'sender': sender,
            'to_address': to_address,
            'token0': token0['address'],
            'token1': token1['address'],
            'token_in': token_in['address'],
            'token_out': token_out['address'],
            'tx_hash': tx_hash
        }

        return swap

    except Exception as e:
        print(f'[x] Error parsing uniswap_v2: {e}')
        return None
