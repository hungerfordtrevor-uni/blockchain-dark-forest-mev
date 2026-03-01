# src/config.py

import os
from dotenv import load_dotenv
from datetime import datetime
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "UTC"  # Change to "Australia/Sydney" if desired

def get_alchemy_url() -> str:
    load_dotenv()
    url = os.getenv("ALCHEMY_URL")
    if not url:
        raise RuntimeError("ALCHEMY_URL not set. Add it to your .env file.")
    return url

def get_timezone() -> ZoneInfo:
    return ZoneInfo(DEFAULT_TIMEZONE)

def timestamp_to_datetime(timestamp: int) -> datetime:
    tz = get_timezone()
    return datetime.fromtimestamp(timestamp, tz=tz)