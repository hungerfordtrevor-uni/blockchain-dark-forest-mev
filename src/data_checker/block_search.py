from datetime import datetime

def get_block_by_timestamp(w3, target_timestamp):
    """
    Use binary search to find the block number closest to the target timestamp.

    Args:
    w3: Active Web3 connection instance
    target_timestamp (int): Unix timestamp to search for

    Returns:
    int: Closest matching block number

    """
    print(f"[*] Running binary search for timestamp {target_timestamp}...")
    low = 0
    high = w3.eth.block_number

    while low <= high:
        mid = (low + high) // 2
        block = w3.eth.get_block(mid)

        if block.timestamp == target_timestamp:
            return mid
        elif block.timestamp < target_timestamp:
            low = mid + 1
        else:
            high = mid - 1

    return max(high, 0)


def get_block_range_for_dates(w3, start_date, end_date):
    """
    Resolve a datetime range into a corresponding block number range
    using a Web3 provider connection.

    NOTE:
        This function requires an active Web3 (w3) connection.
        It is not currently used until Web3 integration is complete.

    TODO:
        Enable this function once Web3 connection is configured in the main workflow.
    """
    if start_date > end_date:
        raise ValueError("start_date must be before end_date")
    
    start_ts = int(start_date.timestamp())
    end_ts = int(end_date.timestamp())

    start_block = get_block_by_timestamp(w3, start_ts)
    end_block = get_block_by_timestamp(w3, end_ts)

    return start_block, end_block