

from web3 import Web3
from web3.types import LogReceipt
from eth_abi.abi import decode

from src.dexConfig.classes import SwapRecord
from src.dexConfig.dex_config import DEX_CONFIG
from src.scraper.scraper import get_pair_tokens


def uniswap_v2(log: LogReceipt, tx_hash: str, w3: Web3) -> SwapRecord | None:
    try:
        decoded = decode(['uint256', 'uint256', 'uint256', 'uint256'], bytes(log['data']))

        amount0_in, amount1_in, amount0_out, amount1_out = decoded

        amount_in = amount0_in if amount0_in > 0 else amount1_in
        amount_out = amount0_out if amount0_out > 0 else amount1_out
        direction = 'left' if amount0_out > 0 else 'right'

        token0, token1 = get_pair_tokens(w3, log['address'], DEX_CONFIG['Uniswap V2']['PairAbi'])

        token_in = token0 if amount0_in > 0 else token1
        token_out = token0 if amount0_out > 0 else token1

        sender = Web3.to_checksum_address('0x' + log['topics'][1].hex()[-40:])
        to_address = Web3.to_checksum_address('0x' + log['topics'][2].hex()[-40:])

        swap: SwapRecord = {
            'amount_in': amount_in,
            'amount_out': amount_out,
            'direction': direction,
            'fee_tier': 'v2',
            'pair_address': log['address'],
            'protocol': 'Uniswap V2',
            'sender': sender,
            'to_address': to_address,
            'token0': token0,
            'token1': token1,
            'token_in': token_in,
            'token_out': token_out,
            'tx_hash': tx_hash
        }

        return swap

    except:
        return None
