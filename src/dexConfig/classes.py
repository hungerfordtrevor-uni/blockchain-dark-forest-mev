from typing import Callable, List, Protocol, TypedDict, NotRequired

from web3 import Web3
from web3.types import LogReceipt

# These are classes for the allowed dict data and ensures dicts are typed for
# type safety and autocomplete functionality


###########################################################################
#                             General
###########################################################################

# The dict for a token return
class TokenReturn(TypedDict):
    address:    str
    symbol:     str
    decimals:   int


###########################################################################
#                             CHAIN
###########################################################################

class ChainConfig(TypedDict):
    native_token: str
    stable_symbols: set
    reference_token: str

###########################################################################
#                             ABI
###########################################################################

# This is for the input in any ABIs
class AbiInput(TypedDict):
    name: str
    type: str

# This is for the output in any ABIs
class AbiOutput(TypedDict):
    name: str
    type: str

# This is the structure of an ABI field
class AbiEntry(TypedDict):
    name:            str
    type:            str
    inputs:          list[AbiInput]
    outputs:         list[AbiOutput]
    stateMutability: str
    constant:        NotRequired[bool]

# This is the structure of a factory ABI. This is for using getPool() / getPair()
# to check if it is a valid / allowed swap. It will also allow us to identify
# between DEX's such as uniswap_v2 and sushiswap, which have the same keccak but
# originate from different factories
class FactoryAbiEntry(TypedDict):
    name:            str
    type:            str
    inputs:          list[AbiInput]
    outputs:         list[AbiOutput]
    stateMutability: str


###########################################################################
#                             Parser
###########################################################################

# Record for data required to insert a swap. It's really just for type safety
# and to not make a giant tuple return in SwapParser
class SwapRecord(TypedDict):
    tx_hash: str
    swap_index: NotRequired[int]
    pair_address: str
    sender: str
    to_address: str
    token0: str
    token1: str
    token_in: TokenReturn
    token_out: TokenReturn
    amount_in: str
    amount_out: str
    fee_tier: str
    direction: str
    protocol: NotRequired[str]
    price_token1_per_token0: NotRequired[str]
    price_token0_per_token1: NotRequired[str]
    base_value: NotRequired[str|None]
    base_value_type: NotRequired[str|None]
    base_value_token: NotRequired[TokenReturn|None]
    base_value_role: NotRequired[str|None] 
    normaisation_status: NotRequired[str|None]

# This is the standard format for any parser. This opens up our model to being
# extensible
class SwapParser(Protocol):
    def __call__(
        self,
        log:           LogReceipt,
        tx_hash:       str,
        w3:            Web3,
        abi:           list[AbiEntry],
        token0:        TokenReturn,
        token1:        TokenReturn,
        chain_config:  ChainConfig
    ) -> SwapRecord | None:
        ...

###########################################################################
#                             DEX
###########################################################################

# Overall high level structure of the DEX config
class DexConfig(TypedDict):
    Keccak:      str
    FactoriesByChain: dict[int, list[str]]
    FactoryAbi:  list[FactoryAbiEntry]
    PairAbi:     list[AbiEntry]
    Protocol:    str
    Parser:      SwapParser
    Version:     str

