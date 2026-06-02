from web3 import Web3
from web3.types import LogReceipt

from src.config import DexConfig, SwapRecord, AbiEntry, TokenReturn, ChainConfig
from src.transformers import uniswap_v2, uniswap_v3

# Example structure and placeholder for parsers
def example(log: LogReceipt, tx_hash: str, w3: Web3, abi: list[AbiEntry], token0: TokenReturn, token1: TokenReturn, chain_config: ChainConfig) -> SwapRecord | None : return None

# The big config for all allowed DEXs and linking the custom parser to them
DEX_CONFIG: dict[str, DexConfig] = {
    "ERC20": {
        "Keccak": Web3.keccak(text="Transfer(address,address,uint256)").hex(),
        "Protocol": "erc20_event",
        "FactoryAbi": [],
        "FactoriesByChain": {1: []},
        "PairAbi": [
            {
                "name": "symbol",
                "type": "function",
                "inputs": [],
                "outputs": [{"name": "", "type": "string"}],
                "stateMutability": "view",
                "constant": True,
                },
            {
                "name": "decimals",
                "type": "function",
                "inputs": [],
                "outputs": [{"name": "", "type": "uint8"}],
                "stateMutability": "view",
                "constant": True,
                }
            ],
        "Parser": example,
        "Version": "unknown"
        },

    "uniswap_v2": {
        "Keccak": Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex(),
        "Protocol": "uniswap_v2",
        "Version":  "v2",
        "FactoriesByChain": {
            1: [
                "0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f",
                ],
            },
        "FactoryAbi": [
            {
                "name": "getPair",
                "type": "function",
                "inputs": [
                    {"name": "tokenA", "type": "address"},
                    {"name": "tokenB", "type": "address"},
                    ],
                "outputs": [{"name": "pair", "type": "address"}],
                "stateMutability": "view",
                }
            ],
        "PairAbi": [
            {
                "name": "token0", "type": "function",
                "inputs": [], "outputs": [{"name": "", "type": "address"}],
                "stateMutability": "view", "constant": True,
                },
            {
                "name": "token1", "type": "function",
                "inputs": [], "outputs": [{"name": "", "type": "address"}],
                "stateMutability": "view", "constant": True,
                },
            ],
        "Parser": uniswap_v2
        },

    "sushiswap_v2": {
            # SushiSwap V2 uses the same swap event format as Uniswap V2.
            # The factory address is different to SushiSwap pools from Uniswap pools.
            "Keccak": Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex(),
            "Protocol": "sushiswap_v2",
            "Version": "v2",
            "FactoriesByChain": {
                1: [
                    "0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac",
                    ],
                },
            "FactoryAbi": [
                {
                    "name": "getPair",
                    "type": "function",
                    "inputs": [
                        {"name": "tokenA", "type": "address"},
                        {"name": "tokenB", "type": "address"},
                        ],
                    "outputs": [{"name": "pair", "type": "address"}],
                    "stateMutability": "view",
                    }
                ],
            "PairAbi": [
                {
                    "name": "token0", "type": "function",
                    "inputs": [], "outputs": [{"name": "", "type": "address"}],
                    "stateMutability": "view", "constant": True,
                    },
                {
                    "name": "token1", "type": "function",
                    "inputs": [], "outputs": [{"name": "", "type": "address"}],
                    "stateMutability": "view", "constant": True,
                    },
                ],
            "Parser": uniswap_v2
            },

    "uniswap_v3": {
            "Keccak": Web3.keccak(
                text="Swap(address,address,int256,int256,uint160,uint128,int24)"
                ).hex(),
            "Protocol": "uniswap_v3",
            "Version":  "v3",
            "FactoriesByChain": {
                1: [
                    "0x1F98431c8aD98523631AE4a59f267346ea31F984",
                    ],
                # 11155111 is Ethereum Sepolia testnet.
                11155111: [
                    "0x0227628f3F023bb0B980b67D528571c95c6DaC1c",
                    ],
                },
            "FactoryAbi": [
                {
                    "name": "getPool",
                    "type": "function",
                    "inputs": [
                        {"name": "tokenA", "type": "address"},
                        {"name": "tokenB", "type": "address"},
                        {"name": "fee",    "type": "uint24"},
                        ],
                    "outputs": [{"name": "pool", "type": "address"}],
                    "stateMutability": "view",
                    }
                ],
            "PairAbi": [
                {
                    "name": "token0", "type": "function",
                    "inputs": [], "outputs": [{"name": "", "type": "address"}],
                    "stateMutability": "view", "constant": True,
                    },
                {
                    "name": "token1", "type": "function",
                    "inputs": [], "outputs": [{"name": "", "type": "address"}],
                    "stateMutability": "view", "constant": True,
                    },
                {
                    "name": "fee", "type": "function",
                    "inputs": [], "outputs": [{"name": "", "type": "uint24"}],
                    "stateMutability": "view", "constant": True,
                    },
                ],
            "Parser": uniswap_v3
            },
}
