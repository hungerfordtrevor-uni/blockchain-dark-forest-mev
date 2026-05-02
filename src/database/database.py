import sqlite3
from typing import TypedDict

DB_NAME = "mev_data.db"


class pool(TypedDict):
    exists: bool
    pool_address: str
    protocol: str
    token0: str
    token1: str
    fee_tier: str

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
            CREATE TABLE IF NOT EXISTS swaps (
                swap_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_hash TEXT,
                pair_address TEXT,
                sender TEXT,
                to_address TEXT,
                token0 TEXT,
                token1 TEXT,
                token_in TEXT,
                token_out TEXT,
                amount_in TEXT,
                amount_out TEXT,
                protocol TEXT,
                direction TEXT,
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

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tokens (
                address     TEXT PRIMARY KEY,
                symbol      TEXT,
                decimals    INTEGER,
                is_verified INTEGER DEFAULT 0
            )
        ''')

        conn.commit()
        return conn
    # ==========================================
    # C - CREATE (Inserts for Trevor's Scraper)
    # ==========================================

    def insert_block(self, block_number: int, block_timestamp: int, block_hash: str):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO blocks (block_number, block_timestamp, block_hash)
            VALUES (?, ?, ?)
        ''', (block_number, block_timestamp, block_hash))
        self.conn.commit()

    def insert_transaction(self, tx_hash: str, block_number: int, from_address: str,
                           to_address: str, gas_used: int, gas_price_gwei: float, tx_index: int):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO transactions (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index))
        self.conn.commit()

    def insert_swap(self, tx_hash: str, pair_address: str, sender: str, to_address: str, token0: str,
                    token1: str, token_in: str, token_out: str, amount_in: str, amount_out: str, fee_tier: str, direction: str, protocol: str = ""):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO swaps (tx_hash, pair_address, sender, to_address, token0, token1, token_in, token_out, amount_in, amount_out, fee_tier, protocol, direction)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (tx_hash, pair_address, sender, to_address, token0, token1, token_in, token_out, amount_in, amount_out, fee_tier, protocol, direction))
        self.conn.commit()

    def insert_pool(self, pool_address: str, protocol: str, token0: str, token1: str, fee_tier: str):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO pools (pool_address, protocol, token0, token1, fee_tier)
            VALUES (?, ?, ?, ?, ?)
        ''', (pool_address, protocol, token0, token1, fee_tier))
        self.conn.commit()

    def insert_token(self, address: str, symbol: str, decimals: int, is_verified: int):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO tokens (address, symbol, decimals, is_verified)
            VALUES (?, ?, ?, ?)
        ''', (address, symbol, decimals, is_verified))
        self.conn.commit()

        # ==========================================
    # R - READ (Data extractors requested by Tim)
    # ==========================================

    def get_distinct_blocks_in_range(self, start_timestamp: int, end_timestamp: int):
        """Returns a list of distinct block numbers between two UNIX timestamps."""
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT DISTINCT block_number, block_timestamp 
            FROM blocks 
            WHERE block_timestamp >= ? AND block_timestamp <= ?
            ORDER BY block_number ASC
        ''', (start_timestamp, end_timestamp))
        return cursor.fetchall()

    def get_transactions_in_range(self, start_timestamp: int, end_timestamp: int):
        """Returns all transactions that occurred between two UNIX timestamps."""
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT t.* FROM transactions t
            JOIN blocks b ON t.block_number = b.block_number
            WHERE b.block_timestamp >= ? AND b.block_timestamp <= ?
        ''', (start_timestamp, end_timestamp))
        return cursor.fetchall()

    def get_transactions_for_block(self, block_number: int):
        cursor = self.conn.cursor()
    
        cursor.execute('''
            SELECT tx_hash
            FROM transactions
            WHERE block_number = ?
            ORDER BY tx_index ASC
        ''', (block_number,))
    
        rows = cursor.fetchall()
        tx_hashes = [row[0] for row in rows]
    
        if not tx_hashes:
            print(f"\n[!] No stored transactions found for block {block_number}")
        return tx_hashes

    def get_pool(self, pool_address: str) -> pool:
        """
        Returns a dict with all the pool info. Always check if the value of key "exists" is True
        before reading the pool address or other values

        Returns:
            TypedDict {
                'exists': bool,
                'pool_address': str,
                'protocol': str,
                'token0': str,
                'token1': str,
                'fee_tier': str
                }
        """
        cursor = self.conn.cursor()

        cursor.execute('''
            SELECT pool_address, protocol, token0, token1, fee_tier
            FROM pools
            WHERE pool_address = ?
            LIMIT 1
        ''', (pool_address,))

        row = cursor.fetchone()

        if row is not None:
            p: pool = {
                'exists': True,
                'pool_address': row[0],
                'protocol': row[1],
                'token0': row[2],
                'token1': row[3],
                'fee_tier': row[4]
                }
        else:
            p: pool = {
                'exists': False,
                'pool_address': '',
                'protocol': '',
                'token0': '',
                'token1': '',
                'fee_tier': ''
                }

        return p

    # ==========================================
    # U - UPDATE
    # ==========================================

    def update_pool_fee(self, pool_address: str, new_fee_tier: str):
        """Basic update function as requested."""
        cursor = self.conn.cursor()
        cursor.execute('''
            UPDATE pools 
            SET fee_tier = ? 
            WHERE pool_address = ?
        ''', (new_fee_tier, pool_address))
        self.conn.commit()

    # ==========================================
    # D - DELETE
    # ==========================================

    def delete_data_in_range(self, start_timestamp: int, end_timestamp: int):
        """
        Deletes blocks within a specific time range. 
        Because PRAGMA foreign_keys = ON and ON DELETE CASCADE are set, 
        this will automatically delete all associated transactions and swaps.
        """
        cursor = self.conn.cursor()
        cursor.execute('''
            DELETE FROM blocks 
            WHERE block_timestamp >= ? AND block_timestamp <= ?
        ''', (start_timestamp, end_timestamp))
        self.conn.commit()

    def close(self):
        self.conn.close()
