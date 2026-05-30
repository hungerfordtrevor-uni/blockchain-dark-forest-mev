import sqlite3
from typing import TypedDict

from pydantic_core.core_schema import none_schema

from src.dexConfig.classes import TokenReturn

DB_NAME = "mev_data.db"


class pool(TypedDict):
    exists: bool
    pool_address: str
    protocol: str
    token0: str
    token1: str
    fee_tier: str


class token(TypedDict):
    exists: bool
    address: str
    symbol: str
    decimals: int
    is_verified: int


class BlockDataCompleteness(TypedDict):
    complete: bool
    requested_start_timestamp: int
    requested_end_timestamp: int
    expected_start_block: int | None
    expected_end_block: int | None
    first_stored_block: int | None
    last_stored_block: int | None
    stored_block_count: int
    expected_block_count: int | None
    missing_blocks: list[int]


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
                tx_hash                   TEXT     PRIMARY KEY,
                block_number              INTEGER,
                from_address              TEXT,
                to_address                TEXT,
                gas_used                  INTEGER,
                gas_price_gwei            REAL,
                tx_index                  INTEGER,
                value_usd_notional        REAL,
                value_usd_volume          REAL,
                value_usd_profit          REAL,
                value_usd_profit_address  TEXT,
                FOREIGN KEY (block_number) REFERENCES blocks (block_number) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS swaps (
                swap_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_hash TEXT,
                block_number INTEGER,
                swap_index INTEGER,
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
                price_token1_per_token0 TEXT,
                price_token0_per_token1 TEXT,
                base_value TEXT,
                base_value_type TEXT,
                base_value_token TEXT,
                base_value_role TEXT,
                FOREIGN KEY (tx_hash) REFERENCES transactions (tx_hash) ON DELETE CASCADE
            )
        ''')
        self._ensure_column(conn, "swaps", "swap_index", "INTEGER")
        self._ensure_column(conn, "swaps", "price_token1_per_token0", "TEXT")
        self._ensure_column(conn, "swaps", "price_token0_per_token1", "TEXT")
        self._ensure_column(conn, "swaps", "normalised_usd_value", "REAL")
        self._ensure_column(conn, "swaps", "normalisation_status", "TEXT")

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

        # If the old single-loop schema is still present, wipe it so the
        # CREATE TABLE below rebuilds it correctly.  The arbitrage data is
        # fully regenerated each time the detector runs, so dropping it is safe.
        self._migrate_arbitrage_events_schema(conn)

        # Stores confirmed arbitrage events detected by the arbitrage detector.
        # One transaction can produce MORE THAN ONE row now — each sub-loop gets
        # its own row, identified by (tx_hash, loop_index) together.
        # 'id' is just an auto-numbered row ID so SQLite has a simple primary key.
        # The UNIQUE constraint on (tx_hash, loop_index) means re-running the
        # detector on the same data safely replaces the existing rows rather than
        # creating duplicates.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS arbitrage_events (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_hash          TEXT NOT NULL,
                loop_index       INTEGER NOT NULL DEFAULT 0,
                block_number     INTEGER,
                sender           TEXT,
                path             TEXT,
                num_hops         INTEGER,
                profit_usd       REAL,
                token_type       TEXT,
                pattern          TEXT,
                swap_index_start INTEGER,
                swap_index_end   INTEGER,
                UNIQUE(tx_hash, loop_index),
                FOREIGN KEY (tx_hash) REFERENCES transactions (tx_hash) ON DELETE CASCADE
            )
        ''')

        # Stores confirmed sandwich attacks detected by the sandwich detector.
        # We use a UNIQUE constraint on the combination of the three transaction hashes.
        # This ensures that if the detector is run multiple times over the same blocks,
        # we don't duplicate the attack records in the database.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sandwich_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                block_number INTEGER,
                pair_address TEXT,
                attacker TEXT,
                victim TEXT,
                frontrun_tx TEXT,
                victim_tx TEXT,
                backrun_tx TEXT,
                token_type TEXT,
                pattern TEXT,
                UNIQUE(frontrun_tx, victim_tx, backrun_tx),
                FOREIGN KEY (frontrun_tx) REFERENCES transactions (tx_hash) ON DELETE CASCADE
            )
        ''')

        # This table will be used to aggregate the total tokens in / out by token by transaction
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transaction_token_flows (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_hash         TEXT NOT NULL REFERENCES transactions(tx_hash),
                address         TEXT NOT NULL,
                token_address   TEXT NOT NULL,
                token_symbol    TEXT,
                decimals        INTEGER,
                raw_amount_in   TEXT,
                raw_amount_out  TEXT,
                amount_in       TEXT,
                amount_out      TEXT,
                net_amount      TEXT,
                usd_price       REAL,
                usd_net         REAL,
                UNIQUE(tx_hash, token_address, address)
            )
            ''')

        conn.commit()
        return conn

    @staticmethod
    def _ensure_column(conn, table_name: str, column_name: str, column_type: str):
        cursor = conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name})")
        existing_columns = {row[1] for row in cursor.fetchall()}
        if column_name in existing_columns:
            return

        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
        conn.commit()

    @staticmethod
    def _migrate_arbitrage_events_schema(conn):
        """
        One-time migration: if the arbitrage_events table still has the OLD design
        (where tx_hash was the sole primary key and loop_index didn't exist), drop it.
        The CREATE TABLE below will then rebuild it with the new multi-loop schema.
        This is safe because the detector regenerates all arbitrage data from scratch
        on every run — there's nothing in this table we can't recreate.
        """
        cursor = conn.cursor()

        # Check whether the table exists at all — nothing to migrate if it doesn't.
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='arbitrage_events'")
        if cursor.fetchone() is None:
            return

        # Read the current column names out of the table.
        cursor.execute("PRAGMA table_info(arbitrage_events)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        # The new schema has a 'loop_index' column.  If it's missing, this is the
        # old single-loop table — drop it so it gets recreated correctly.
        if 'loop_index' not in existing_columns:
            cursor.execute("DROP TABLE arbitrage_events")
            conn.commit()
            return

        # If swap_index_start/end columns are missing, drop and recreate so the
        # visualisation can filter swaps to only the ones in each detected loop.
        if 'swap_index_start' not in existing_columns:
            cursor.execute("DROP TABLE arbitrage_events")
            conn.commit()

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

    def insert_transactions(self, transactions):
        if not transactions:
            return

        cursor = self.conn.cursor()
        cursor.executemany('''
            INSERT OR IGNORE INTO transactions (tx_hash, block_number, from_address, to_address, gas_used, gas_price_gwei, tx_index)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', transactions)
        self.conn.commit()

    def insert_transaction_flows(self, transaction_flows):
        if not transaction_flows:
            return

        cursor = self.conn.cursor()
        cursor.executemany('''
            INSERT OR REPLACE INTO transaction_token_flows
                (tx_hash, token_address, token_symbol, decimals, address,
                 raw_amount_in, raw_amount_out, amount_in, amount_out,
                 net_amount, usd_price, usd_net)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', [
            (
                flow['tx_hash'], flow['token_address'], flow['token_symbol'], flow['decimals'],
                flow['address'], flow['raw_amount_in'], flow['raw_amount_out'],
                flow['amount_in'], flow['amount_out'], flow['net_amount'],
                flow['usd_price'], flow['usd_net'],
            )
            for flow in transaction_flows
        ])
        self.conn.commit()

    def insert_swap(self, tx_hash: str, block_number: int, pair_address: str, sender: str, to_address: str, token0: str,
                    token1: str, token_in: str, token_out: str, amount_in: str, amount_out: str, fee_tier: str, direction: str, protocol: str = "",
                    price_token1_per_token0: str = "", price_token0_per_token1: str = "", base_value: str | None = None, base_value_type: str | None = None,
                    base_value_token: TokenReturn | None = None, base_value_role: str | None = None, normalised_usd_value: float | None = None,
                    normalisation_status: str | None = None, swap_index: int = 0):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO swaps (
                tx_hash, swap_index, pair_address, sender, to_address, token0, token1, token_in, token_out,
                amount_in, amount_out, fee_tier, protocol, direction,
                price_token1_per_token0, price_token0_per_token1, 
                block_number, base_value, base_value_type, base_value_token, base_value_role, normalised_usd_value, normalisation_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            tx_hash, swap_index, pair_address, sender, to_address, token0, token1, token_in, token_out,
            amount_in, amount_out, fee_tier, protocol, direction,
            price_token1_per_token0, price_token0_per_token1, block_number,
            base_value, base_value_type, base_value_token['symbol'] if base_value_token is not None else None,
            base_value_role, normalised_usd_value, normalisation_status,
        ))
        self.conn.commit()

    def insert_swaps(self, swaps):
        if not swaps:
            return

        cursor = self.conn.cursor()
        cursor.executemany('''
            INSERT INTO swaps (
                tx_hash, swap_index, pair_address, sender, to_address, token0, token1, token_in, token_out,
                amount_in, amount_out, fee_tier, protocol, direction,
                price_token1_per_token0, price_token0_per_token1,
                block_number, base_value, base_value_type, base_value_token, base_value_role,
                normalised_usd_value, normalisation_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', swaps)
        self.conn.commit()

    def insert_arbitrage_events(self, events: list[dict]):
        """
        Saves a list of detected arbitrage events to the database.
        Each event dict must include a 'loop_index' so the database can tell apart
        multiple loops that came from the same transaction.
        If the same (tx_hash, loop_index) pair already exists — e.g. from re-running
        the detector on overlapping dates — the existing row is replaced with fresh data.
        """
        if not events:
            return

        cursor = self.conn.cursor()
        cursor.executemany('''
            INSERT OR REPLACE INTO arbitrage_events
                (tx_hash, loop_index, block_number, sender, path, num_hops,
                 profit_usd, token_type, pattern, swap_index_start, swap_index_end)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', [
            # loop_index tells us which sub-loop this row represents within the transaction
            (e['tx_hash'], e['loop_index'], e['block_number'], e['sender'], e['path'],
             e['num_hops'], e['profit_usd'], e['token_type'], e['pattern'],
             e.get('swap_index_start'), e.get('swap_index_end'))
            for e in events
        ])
        self.conn.commit()

    def insert_sandwich_events(self, events: list[dict]):
        """
        Bulk inserts detected sandwich attacks into the database.
        Uses INSERT OR REPLACE to ensure idempotency; if the exact same attack 
        (matching frontrun, victim, and backrun hashes) is detected again, 
        it updates the row rather than creating a duplicate.
        """
        if not events:
            return

        cursor = self.conn.cursor()

        # Prepare the list of tuples for executemany to optimize database write speeds
        rows = [
            (
                e['block_number'], e['pair_address'], e['attacker'], e['victim'],
                e['frontrun_tx'], e['victim_tx'], e['backrun_tx'], e['token_type'], e['pattern']
            ) for e in events
        ]

        cursor.executemany('''
            INSERT OR REPLACE INTO sandwich_events 
            (block_number, pair_address, attacker, victim, frontrun_tx, victim_tx, backrun_tx, token_type, pattern)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', rows)

        self.conn.commit()

    def insert_pool(self, pool_address: str, protocol: str, token0: str, token1: str, fee_tier: str):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO pools (pool_address, protocol, token0, token1, fee_tier)
            VALUES (?, ?, ?, ?, ?)
        ''', (pool_address, protocol, token0, token1, fee_tier))
        self.conn.commit()

    def insert_token(self, address: str, symbol: str, decimals: int, is_verified: int) -> token:
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO tokens (address, symbol, decimals, is_verified)
            VALUES (?, ?, ?, ?)
        ''', (address, symbol, decimals, is_verified))
        self.conn.commit()
        return self.get_token(address)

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

    def get_blocks_for_timestamp_range(self, start_timestamp: int, end_timestamp: int):
        """Returns stored blocks between two UNIX timestamps."""
        return self.get_distinct_blocks_in_range(start_timestamp, end_timestamp)

    def get_blocks_in_block_range(self, start_block: int, end_block: int):
        """Returns stored blocks between two block numbers."""
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT block_number, block_timestamp
            FROM blocks
            WHERE block_number >= ? AND block_number <= ?
            ORDER BY block_number ASC
        ''', (start_block, end_block))
        return cursor.fetchall()

    def get_missing_blocks_in_block_range(self, start_block: int, end_block: int) -> list[int]:
        """SCRUM-75: Returns block numbers not currently stored in the requested block range."""
        if start_block > end_block:
            raise ValueError(
                "start_block must be earlier than or equal to end_block")

        rows = self.get_blocks_in_block_range(start_block, end_block)
        stored_block_numbers = {row[0] for row in rows}
        return self._missing_block_numbers(stored_block_numbers, start_block, end_block)

    @staticmethod
    def _missing_block_numbers(stored_block_numbers: set[int], start_block: int, end_block: int) -> list[int]:
        return [
            block_number
            for block_number in range(start_block, end_block + 1)
            if block_number not in stored_block_numbers
        ]

    def check_block_data_complete(
        self,
        start_timestamp: int,
        end_timestamp: int,
        expected_start_block: int | None = None,
        expected_end_block: int | None = None,
    ) -> BlockDataCompleteness:
        """
        Checks whether stored block data is complete for a timestamp request.

        When expected_start_block and expected_end_block are supplied, the
        checker verifies the exact block range resolved from the timestamps.
        Without them, it checks the stored blocks returned by timestamp and
        reports gaps inside the stored range.
        """
        if start_timestamp > end_timestamp:
            raise ValueError(
                "start_timestamp must be earlier than or equal to end_timestamp")

        if (expected_start_block is None) != (expected_end_block is None):
            raise ValueError(
                "expected_start_block and expected_end_block must be supplied together")

        if expected_start_block is not None and expected_end_block is not None:
            if expected_start_block > expected_end_block:
                raise ValueError(
                    "expected_start_block must be earlier than or equal to expected_end_block")
            rows = self.get_blocks_in_block_range(
                expected_start_block, expected_end_block)
            check_start_block = expected_start_block
            check_end_block = expected_end_block
            expected_block_count = expected_end_block - expected_start_block + 1
        else:
            rows = self.get_blocks_for_timestamp_range(
                start_timestamp, end_timestamp)
            if rows:
                check_start_block = rows[0][0]
                check_end_block = rows[-1][0]
                expected_block_count = check_end_block - check_start_block + 1
            else:
                check_start_block = None
                check_end_block = None
                expected_block_count = None

        stored_block_numbers = {row[0] for row in rows}
        if check_start_block is None or check_end_block is None:
            missing_blocks: list[int] = []
        else:
            missing_blocks = self._missing_block_numbers(
                stored_block_numbers,
                check_start_block,
                check_end_block,
            )

        first_stored_block = rows[0][0] if rows else None
        last_stored_block = rows[-1][0] if rows else None

        return {
            "complete": bool(rows) and not missing_blocks,
            "requested_start_timestamp": start_timestamp,
            "requested_end_timestamp": end_timestamp,
            "expected_start_block": expected_start_block,
            "expected_end_block": expected_end_block,
            "first_stored_block": first_stored_block,
            "last_stored_block": last_stored_block,
            "stored_block_count": len(rows),
            "expected_block_count": expected_block_count,
            "missing_blocks": missing_blocks,
        }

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
            print(
                f"\n[!] No stored transactions found for block {block_number}")
        return tx_hashes

    def get_token(self, address: str) -> token:
        """
        Returns token metadata for an address. Always check if "exists" is True
        before reading the token values.
        """
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT address, symbol, decimals, is_verified
            FROM tokens
            WHERE address = ?
            LIMIT 1
        ''', (address,))

        row = cursor.fetchone()

        if row is not None:
            t: token = {
                'exists': True,
                'address': row[0],
                'symbol': row[1],
                'decimals': row[2],
                'is_verified': row[3]
            }
        else:
            t: token = {
                'exists': False,
                'address': '',
                'symbol': '',
                'decimals': 0,
                'is_verified': 0
            }

        return t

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

    def get_token_data(self, token_address: str) -> TokenReturn | None:
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT address, symbol, decimals
            FROM tokens
            WHERE address = ?
            LIMIT 1
            ''', (token_address,))

        row = cursor.fetchone()
        if row is not None:
            p: TokenReturn = {'address': row[0],
                              'symbol': row[1], 'decimals': row[2]}
            return p
        else:
            return None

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

    def update_swap_normalisation(
        self,
        swap_id: int,
        normalised_usd_value: float | None,
        normalisation_status: str
    ):
        """
        Update a swap row with normalised USD values
        and processing status.
        """

        cursor = self.conn.cursor()
        cursor.execute('''
            UPDATE swaps
            SET normalised_usd_value = ?,
                normalisation_status = ?
            WHERE swap_id = ?
            ''',
                       (
                           normalised_usd_value,
                           normalisation_status,
                           swap_id
                       )
                       )
        self.conn.commit()

    def update_transaction_usd_values(self, rows):
        """
        Bulk-update transactions with the aggregated USD metrics.
        Each row must be a tuple of (value_usd_notional, value_usd_volume,
        value_usd_profit, value_usd_profit_address, tx_hash) — in that order
        to match the SQL below.
        """
        if not rows:
            return

        cursor = self.conn.cursor()
        cursor.executemany('''
            UPDATE transactions
            SET value_usd_notional       = ?,
                value_usd_volume         = ?,
                value_usd_profit         = ?,
                value_usd_profit_address = ?
            WHERE tx_hash = ?
        ''', rows)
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
