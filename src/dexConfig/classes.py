from typing import Callable, TypedDict, NotRequired

# These are classes for the allowed dict data and ensures dicts are typed for
# type safety and autocomplete functionality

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
#                             DEX
###########################################################################

# Overall high level structure of the DEX config
class DexConfig(TypedDict):
    Keccak:      str
    Factories:   list[str]
    FactoryAbi:  list[FactoryAbiEntry]
    PairAbi:     list[AbiEntry]
    Protocol:    str
    Parser:      Callable
    Version:     str
