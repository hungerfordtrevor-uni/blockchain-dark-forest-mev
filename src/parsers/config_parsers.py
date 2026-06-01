from pathlib import Path

import yaml


DEX_ALIASES = {
    "uniswap": "uniswap",
    "uniswap v2": "uniswap",
    "uniswap_v2": "uniswap",
    "uniswapv2": "uniswap",
    "uniswap v3": "uniswap",
    "uniswap_v3": "uniswap",
    "uniswapv3": "uniswap",
    "sushiswap": "sushiswap",
    "sushi": "sushiswap",
    "sushiswap_v2": "sushiswap",
    "sushiswapv2": "sushiswap",
    "sushiswap v2": "sushiswap",
    "balancer": "balancer",
}


def normalize_dex_name(dex_name: str) -> str:
    if not dex_name or not dex_name.strip():
        return ""

    normalized_name = " ".join(dex_name.strip().lower().split())
    return DEX_ALIASES.get(normalized_name, normalized_name)


def is_dex_allowed(dex_name: str, config_path: str = "config.yaml") -> bool:
    """
    Return True when the supplied DEX name appears in the config allowlist.
    Missing config files, missing keys, and invalid values are treated as disallowed.
    """
    normalized_name = normalize_dex_name(dex_name)
    if not normalized_name:
        return False

    try:
        with Path(config_path).open("r", encoding="utf-8") as file:
            config = yaml.safe_load(file) or {}
    except (FileNotFoundError, yaml.YAMLError, OSError):
        return False

    allowed_dexes = config.get("allowed-dexes", [])
    if not isinstance(allowed_dexes, list):
        return False

    normalized_allowlist = {
        normalize_dex_name(dex)
        for dex in allowed_dexes
        if isinstance(dex, str) and normalize_dex_name(dex)
    }
    return normalized_name in normalized_allowlist
