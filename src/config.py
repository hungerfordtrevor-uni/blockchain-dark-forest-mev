# src/config.py

import os
from dotenv import load_dotenv


def get_alchemy_url() -> str:
    load_dotenv()
    url = os.getenv("ALCHEMY_URL")
    if not url:
        raise RuntimeError(
            "ALCHEMY_URL not set. Add it to your .env file."
        )
    return url