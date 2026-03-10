import sqlite3

DB_NAME = "mev_data.db"


def setup_database():
    # just dumping it locally so we don't hit API limits
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS blocks (
            block_number INTEGER PRIMARY KEY,
            block_timestamp INTEGER,
            block_hash TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            tx_hash TEXT PRIMARY KEY,
            block_number INTEGER,
            from_address TEXT,
            to_address TEXT,
            gas_used INTEGER,
            gas_price_gwei REAL,
            tx_index INTEGER,
            FOREIGN KEY (block_number) REFERENCES blocks (block_number)
        )
    ''')

    # matches the updated v2/v3 schema tim added to the doc
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS uniswap_swaps (
            swap_id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_hash TEXT,
            pair_address TEXT,
            sender TEXT,
            token0 TEXT,
            token1 TEXT,
            token_in TEXT,
            token_out TEXT,
            amount_in TEXT,
            amount_out TEXT,
            fee_tier TEXT,
            FOREIGN KEY (tx_hash) REFERENCES transactions (tx_hash)
        )
    ''')

    # caching this so we don't have to constantly query the node
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pools (
            pool_address TEXT PRIMARY KEY,
            protocol TEXT,
            token0 TEXT,
            token1 TEXT,
            fee_tier TEXT
        )
    ''')

    conn.commit()
    return conn


def main():
    print("[*] Initializing DB schema...")
    conn = setup_database()
    print("[+] DB setup complete.")
    conn.close()


if __name__ == "__main__":
    main()
