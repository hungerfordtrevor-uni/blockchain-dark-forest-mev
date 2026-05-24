import unittest
from unittest.mock import MagicMock, patch

import src.scraper.scraper as scraper


class TestBlockLimit(unittest.TestCase):
    @patch("src.scraper.scraper.fetch_and_store_swaps_for_block_range", return_value=0)
    @patch("src.scraper.scraper.fetch_and_store_block")
    @patch("src.scraper.scraper.print_block_progress")
    def test_process_block_range_respects_max_blocks(
        self,
        mock_print_progress,
        mock_fetch_block,
        mock_fetch_swaps,
    ):
        # Range is 100-110 (11 blocks) but we cap it at 3.
        # No real network calls — w3 and conn are fakes.
        w3 = MagicMock()
        conn = MagicMock()

        scraper.process_block_range(w3, conn, 100, 110, max_blocks=3)

        # Should have fetched exactly 3 blocks, not all 11
        self.assertEqual(mock_fetch_block.call_count, 3)
        # Should be the first 3 blocks in the range
        mock_fetch_block.assert_any_call(w3, conn, 100)
        mock_fetch_block.assert_any_call(w3, conn, 101)
        mock_fetch_block.assert_any_call(w3, conn, 102)
        # Swap fetcher should have been called once, covering the same 3 blocks
        mock_fetch_swaps.assert_called_once_with(w3, conn, 100, 102)

    @patch("src.scraper.scraper.fetch_and_store_swaps_for_block_range", return_value=0)
    @patch("src.scraper.scraper.fetch_and_store_block")
    @patch("src.scraper.scraper.print_block_progress")
    def test_process_block_range_uses_full_range_when_no_cap(
        self,
        mock_print_progress,
        mock_fetch_block,
        mock_fetch_swaps,
    ):
        # No cap given — the scraper should process every block in the range (200, 201, 202).
        # No real network calls — w3 and conn are fakes.
        w3 = MagicMock()
        conn = MagicMock()

        scraper.process_block_range(w3, conn, 200, 202)

        # All 3 blocks should have been fetched, nothing skipped
        self.assertEqual(mock_fetch_block.call_count, 3)
        mock_fetch_block.assert_any_call(w3, conn, 200)
        mock_fetch_block.assert_any_call(w3, conn, 201)
        mock_fetch_block.assert_any_call(w3, conn, 202)
        # Swap fetcher should cover the full range in one call
        mock_fetch_swaps.assert_called_once_with(w3, conn, 200, 202)

    @patch("src.scraper.scraper.fetch_and_store_swaps_for_block_range", return_value=0)
    @patch("src.scraper.scraper.fetch_and_store_block")
    @patch("src.scraper.scraper.print_block_progress")
    def test_process_blocks_handles_non_contiguous_blocks(
        self,
        mock_print_progress,
        mock_fetch_block,
        mock_fetch_swaps,
    ):
        # Blocks 100, 104, 109 have gaps between them — they aren't a clean sequence.
        # Each gap means a separate swap fetch call since they can't be batched together.
        # No real network calls — w3 and conn are fakes.
        w3 = MagicMock()
        conn = MagicMock()

        scraper.process_blocks(w3, conn, [100, 104, 109])

        # All 3 blocks should still be individually fetched
        self.assertEqual(mock_fetch_block.call_count, 3)
        mock_fetch_block.assert_any_call(w3, conn, 100)
        mock_fetch_block.assert_any_call(w3, conn, 104)
        mock_fetch_block.assert_any_call(w3, conn, 109)
        # Because there are gaps, each block gets its own swap fetch call
        self.assertEqual(mock_fetch_swaps.call_count, 3)
        mock_fetch_swaps.assert_any_call(w3, conn, 100, 100)
        mock_fetch_swaps.assert_any_call(w3, conn, 104, 104)
        mock_fetch_swaps.assert_any_call(w3, conn, 109, 109)

    @patch("src.scraper.scraper.fetch_and_store_swaps_for_block_range", return_value=0)
    @patch("src.scraper.scraper.fetch_and_store_block")
    @patch("src.scraper.scraper.print_block_progress")
    def test_process_blocks_does_nothing_when_list_is_empty(
        self,
        mock_print_progress,
        mock_fetch_block,
        mock_fetch_swaps,
    ):
        # Passing an empty list — there's nothing to do, so nothing should be called.
        # No real network calls — w3 and conn are fakes.
        w3 = MagicMock()
        conn = MagicMock()

        scraper.process_blocks(w3, conn, [])

        # No blocks fetched, no swaps fetched, no progress printed
        mock_fetch_block.assert_not_called()
        mock_fetch_swaps.assert_not_called()
        mock_print_progress.assert_not_called()


if __name__ == "__main__":
    unittest.main()
