from pathlib import Path

import yaml


def is_dex_allowed(dex_name: str, config_path: str = "config.yaml") -> bool:
    """
    Return True when the supplied DEX name appears in the config allowlist.
    Missing config files, missing keys, and invalid values are treated as disallowed.
    """
    if not dex_name or not dex_name.strip():
        return False

    try:
        with Path(config_path).open("r", encoding="utf-8") as file:
            config = yaml.safe_load(file) or {}
    except (FileNotFoundError, yaml.YAMLError, OSError):
        return False

    allowed_dexes = config.get("allowed-dexes", [])
    if not isinstance(allowed_dexes, list):
        return False

    normalized_name = dex_name.strip().lower()
    normalized_allowlist = {
        dex.strip().lower()
        for dex in allowed_dexes
        if isinstance(dex, str) and dex.strip()
    }
    return normalized_name in normalized_allowlist
