import sqlite3
import os

DB_NAME = "mev_data.db"


class MEVDatabase:
    """
    CRUD Interface for the MEV SQLite Database.
    Handles all insertions, reads, updates, and deletions for blockchain data.
    """

    def __init__(self, db_path=DB_NAME):
        self.db_path = db_path
        self.conn = self._setup_database()

    def _setup_database(self):
        """Initializes the database and creates tables if they don't exist."""
        conn = sqlite3.connect(self.db_path)

        # Enable foreign keys for cascading deletes
        conn.execute("PRAGMA foreign_keys = ON;")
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
                FOREIGN KEY (block_number) REFERENCES blocks (block_number) ON DELETE CASCADE
            )
        ''')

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
                FOREIGN KEY (tx_hash) REFERENCES transactions (tx_hash) ON DELETE CASCADE
            )
        ''')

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
