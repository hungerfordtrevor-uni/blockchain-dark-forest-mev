############################################################
#                 Imports
############################################################

from web3 import Web3

############################################################
#                 General
############################################################

SWAP_BLOCK_CHUNK_SIZE = 5
DB_NAME = "mev_data.db"

STATUS_LINE_WIDTH = 140
ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"

############################################################
#                 Scraper
############################################################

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

############################################################
#                 Transformers
############################################################

Q96 = 2 ** 96
PRICE_PRECISION = 78

ETHEREUM_MAINNET = 1
FALLBACK_WETH_PRICE = None

############################################################
#                 Parsers
############################################################


############################################################
#                 Detectors
############################################################

OUTPUT_COLUMNS = [
    'tx_hash',
    'loop_index',
    'block_number',
    'sender',
    'path',
    'num_hops',
    'profit_usd',
    'token_type',
    'pattern',
]
