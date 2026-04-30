
from typing import overload

from web3 import Web3

from src.dexConfig.classes import AbiEntry


@overload
def get_pair_tokens(w3: Web3, pair_address: str, abi: list[AbiEntry]) -> tuple[str, str]: ...
@overload
def get_pair_tokens(w3: Web3, pair_address: str, abi: list[AbiEntry], v3: bool) -> tuple[str, str, int]: ...
def get_pair_tokens(w3: Web3, pair_address: str, abi: list[AbiEntry], v3: bool = False):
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
