from web3 import Web3

from src.dexConfig import AbiEntry
from src.dexConfig.classes import TokenReturn


ERC20_SYMBOL_ABI: list[AbiEntry] = [
    {
        "name": "symbol",
        "type": "function",
        "inputs": [],
        "outputs": [{"name": "", "type": "string"}],
        "stateMutability": "view",
        "constant": True,
    }
]

ERC20_DECIMALS_ABI: list[AbiEntry] = [
    {
        "name": "decimals",
        "type": "function",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint8"}],
        "stateMutability": "view",
        "constant": True,
    }
]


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
    token_return: TokenReturn = {'symbol': symbol, 'decimals': decimals}

    return token_return


def get_token_decimals(w3: Web3, token_address: str) -> int | None:
    """
    Look up the ERC-20 decimals value for a token contract address.
    Returns None when the token cannot be checked or gives an invalid value.
    """
    try:
        token_contract = w3.eth.contract(
            address=w3.to_checksum_address(token_address),
            abi=ERC20_DECIMALS_ABI,
        )
        decimals = token_contract.functions.decimals().call()
    except Exception:
        return None

    if isinstance(decimals, bool) or not isinstance(decimals, int):
        return None

    if decimals < 0:
        return None

    return decimals
