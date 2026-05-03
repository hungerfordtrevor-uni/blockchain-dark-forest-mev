import tempfile
import unittest
from pathlib import Path

from src.database.database import MEVDatabase


class TestDatabasePool(unittest.TestCase):
    def test_get_pool_returns_token_addresses(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = Path(temp_dir.name) / "mev_data.db"
        conn = MEVDatabase(str(db_path))
        self.addCleanup(conn.close)

        conn.insert_pool(
            "0x0000000000000000000000000000000000000001",
            "uniswap_v3",
            "0x0000000000000000000000000000000000000002",
            "0x0000000000000000000000000000000000000003",
            "500",
        )

        pool = conn.get_pool("0x0000000000000000000000000000000000000001")

        self.assertTrue(pool["exists"])
        self.assertEqual(pool["protocol"], "uniswap_v3")
        self.assertEqual(pool["token0"], "0x0000000000000000000000000000000000000002")
        self.assertEqual(pool["token1"], "0x0000000000000000000000000000000000000003")
        self.assertEqual(pool["fee_tier"], "500")

    def test_get_pool_returns_empty_token_addresses_when_missing(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = Path(temp_dir.name) / "mev_data.db"
        conn = MEVDatabase(str(db_path))
        self.addCleanup(conn.close)

        pool = conn.get_pool("0x0000000000000000000000000000000000000001")

        self.assertFalse(pool["exists"])
        self.assertEqual(pool["token0"], "")
        self.assertEqual(pool["token1"], "")

    def test_insert_swap_stores_v3_price_fields(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = Path(temp_dir.name) / "mev_data.db"
        conn = MEVDatabase(str(db_path))
        self.addCleanup(conn.close)

        conn.insert_block(1, 1700000000, "0xblock")
        conn.insert_transaction("0xtx", 1, "0xfrom", "0xto", 21000, 1.0, 0)
        conn.insert_swap(
            tx_hash="0xtx",
            pair_address="0xpool",
            sender="0xsender",
            to_address="0xto",
            token0="0xtoken0",
            token1="0xtoken1",
            token_in="0xtoken0",
            token_out="0xtoken1",
            amount_in="100",
            amount_out="90",
            fee_tier="500",
            direction="right",
            protocol="uniswap_v3",
            price_token1_per_token0="4",
            price_token0_per_token1="0.25",
        )

        cursor = conn.conn.cursor()
        cursor.execute(
            '''
            SELECT price_token1_per_token0, price_token0_per_token1
            FROM swaps
            WHERE tx_hash = ?
            ''',
            ("0xtx",),
        )

        self.assertEqual(cursor.fetchone(), ("4", "0.25"))

    def test_setup_adds_price_columns_to_existing_swaps_table(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = Path(temp_dir.name) / "mev_data.db"
        conn = MEVDatabase(str(db_path))
        conn.conn.execute("ALTER TABLE swaps RENAME TO swaps_old")
        conn.conn.execute(
            '''
            CREATE TABLE swaps (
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
                fee_tier TEXT
            )
            '''
        )
        conn.conn.execute("DROP TABLE swaps_old")
        conn.conn.commit()
        conn.close()

        upgraded_conn = MEVDatabase(str(db_path))
        self.addCleanup(upgraded_conn.close)

        cursor = upgraded_conn.conn.cursor()
        cursor.execute("PRAGMA table_info(swaps)")
        column_names = {row[1] for row in cursor.fetchall()}

        self.assertIn("price_token1_per_token0", column_names)
        self.assertIn("price_token0_per_token1", column_names)


if __name__ == "__main__":
    unittest.main()
