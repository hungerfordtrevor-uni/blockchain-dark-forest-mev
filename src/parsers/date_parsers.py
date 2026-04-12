from datetime import datetime

def parse_date(value, fmt) -> datetime:
    try:
        return datetime.strptime(value, fmt)
    except ValueError:
        raise ValueError(f"❌ Invalid date format: {value} (expected {fmt})")

def is_date_valid(value, fmt) -> bool:
    try:
        datetime.strptime(value, fmt)
        return True
    except ValueError:
        return False

