import os
import unittest
from unittest.mock import patch, MagicMock

from src.credentials.credentials import Credentials


# These are the environment variable values our tests will inject.
# Using fake values means we never touch a real API key in tests.
ENV = {
    "URL_ALCHEMY": "https://eth-mainnet.g.alchemy.com/v2/",
    "API_ALCHEMY": "test-api-key",
    "RATE_ALCHEMY": "300/s",
}


def mock_rpc_success():
    """
    Builds a fake HTTP response that looks like a successful Alchemy RPC call.
    MagicMock lets us create an object that pretends to be a requests.Response
    without making any real network request.
    https://docs.python.org/3/library/unittest.mock-examples.html
    """
    response = MagicMock()
    response.status_code = 200
    # .json() is what the code calls to read the response body.
    # We tell the mock to return a dict that looks like a real eth_blockNumber reply.
    response.json.return_value = {"result": "0x1234567"}
    return response


class TestCredentials(unittest.TestCase):

    # @patch temporarily replaces a real function with a fake one for the
    # duration of this test. The replaced functions are passed in as arguments
    # in reverse order (bottom decorator = first argument after self).
    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_valid_credential_loads_successfully(self, mock_post, _mock_dotenv):
        # Tell requests.post to return our fake success response
        # instead of making a real HTTP call.
        mock_post.return_value = mock_rpc_success()

        # patch.dict temporarily adds our fake env vars into os.environ.
        # clear=False means we only add/override these keys, leaving
        # everything else in the environment untouched.
        with patch.dict(os.environ, ENV, clear=False):
            creds = Credentials()

        # Assert that the three public attributes were set correctly
        # from the env vars we injected above.
        self.assertEqual(creds.provider, "Alchemy")
        self.assertEqual(creds.url, "https://eth-mainnet.g.alchemy.com/v2/")
        self.assertEqual(creds.api_key, "test-api-key")


    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_failed_http_status_drops_credential(self, mock_post, _mock_dotenv):
        # Simulate a 401 Unauthorized response from the API endpoint.
        # This is what happens when an API key is invalid or expired.
        failed_response = MagicMock()
        failed_response.status_code = 401

        mock_post.return_value = failed_response

        # assertRaises checks that the code inside the 'with' block raises
        # the specified exception. If it doesn't raise, the test fails.
        with patch.dict(os.environ, ENV, clear=False):
            with self.assertRaises(ValueError) as ctx:
                Credentials()

        # Also verify the exact error message so we know it failed for the
        # right reason (no valid credentials), not something unrelated.
        self.assertEqual(str(ctx.exception), "There are no valid credentials to use")


    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_rpc_error_in_response_drops_credential(self, mock_post, _mock_dotenv):
        # This test covers a different failure mode to test 2.
        # The HTTP status is 200 (the network request succeeded), but the
        # JSON body contains an "error" key — which is how Ethereum RPC nodes
        # report problems like an invalid API key or rate limiting.
        rpc_error_response = MagicMock()
        rpc_error_response.status_code = 200
        rpc_error_response.json.return_value = {
            "error": {"message": "invalid api-key"}
        }

        mock_post.return_value = rpc_error_response

        with patch.dict(os.environ, ENV, clear=False):
            with self.assertRaises(ValueError) as ctx:
                Credentials()

        self.assertEqual(str(ctx.exception), "There are no valid credentials to use")


    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_missing_env_vars_skips_provider(self, mock_post, _mock_dotenv):
        # Only provide the URL — omit API_ALCHEMY and RATE_ALCHEMY.
        # The code checks for each env var in order and skips the entire
        # provider if any are missing, so no credentials should be built.
        partial_env = {
            "URL_ALCHEMY": "https://eth-mainnet.g.alchemy.com/v2/",
        }

        with patch.dict(os.environ, partial_env, clear=False):
            with self.assertRaises(ValueError) as ctx:
                Credentials()

        self.assertEqual(str(ctx.exception), "There are no valid credentials to use")

        # Because the provider was skipped before reaching the connection test,
        # requests.post should never have been called at all.
        # assert_not_called() is a built-in MagicMock helper for exactly this.
        mock_post.assert_not_called()


    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_fastest_rate_selected_first(self, mock_post, _mock_dotenv):
        # Provide two API keys with different rate limits.
        # Comma-separated values are split by the credentials loader,
        # so this is how you tell it about multiple keys.
        multi_key_env = {
            "URL_ALCHEMY": "https://eth-mainnet.g.alchemy.com/v2/",
            "API_ALCHEMY": "slow-key,fast-key",
            "RATE_ALCHEMY": "100/s,300/s",
        }

        # Both keys pass the connection test — we want to isolate the
        # sorting behaviour, not the validation behaviour.
        mock_post.return_value = mock_rpc_success()

        with patch.dict(os.environ, multi_key_env, clear=False):
            creds = Credentials()

        # The 300/s key should be selected as the active credential
        # because it has the higher rate limit.
        self.assertEqual(creds.api_key, "fast-key")


    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_one_fails_one_valid_loads_valid_key(self, mock_post, _mock_dotenv):
        multi_key_env = {
            "URL_ALCHEMY": "https://eth-mainnet.g.alchemy.com/v2/",
            "API_ALCHEMY": "fail-key,valid-key",
            "RATE_ALCHEMY": "300/s,300/s",
        }

        fail_response = MagicMock()
        fail_response.status_code = 401

        # side_effect accepts a list of return values, one per call in order.
        # First call to requests.post gets fail_response, second gets the success.
        # This lets us simulate different keys getting different results.
        mock_post.side_effect = [fail_response, mock_rpc_success()]

        with patch.dict(os.environ, multi_key_env, clear=False):
            creds = Credentials()

        # The failed key should have been dropped, leaving only the valid one.
        self.assertEqual(creds.api_key, "valid-key")


class TestRateParser(unittest.TestCase):
    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_seconds_unit_applies_95_percent_capacity(self, mock_post, _mock_dotenv):
        mock_post.return_value = mock_rpc_success()

        with patch.dict(os.environ, ENV, clear=False):
            creds = Credentials()

        # "100/s" should give 95.0 — the full per-second rate scaled down to 95%
        # so we never run the key right at its hard limit.
        # All three spellings of "second" should produce the same result.
        self.assertAlmostEqual(creds.__rate_parser__("100/s"),      95.0)
        self.assertAlmostEqual(creds.__rate_parser__("100/sec"),    95.0)
        self.assertAlmostEqual(creds.__rate_parser__("100/second"), 95.0)

    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_minutes_and_hours_convert_to_per_second(self, mock_post, _mock_dotenv):
        mock_post.return_value = mock_rpc_success()

        with patch.dict(os.environ, ENV, clear=False):
            creds = Credentials()

        # 60 requests per minute = 1 per second, then scaled to 95%
        self.assertAlmostEqual(creds.__rate_parser__("60/min"),    0.95)
        self.assertAlmostEqual(creds.__rate_parser__("60/minute"), 0.95)
        # 3600 requests per hour = 1 per second, then scaled to 95%
        self.assertAlmostEqual(creds.__rate_parser__("3600/h"),    0.95)
        self.assertAlmostEqual(creds.__rate_parser__("3600/hour"), 0.95)

    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_day_week_month_convert_to_per_second(self, mock_post, _mock_dotenv):
        mock_post.return_value = mock_rpc_success()

        with patch.dict(os.environ, ENV, clear=False):
            creds = Credentials()

        # 86400 requests per day = 1 per second, then scaled to 95%
        self.assertAlmostEqual(creds.__rate_parser__("86400/d"),   0.95)
        self.assertAlmostEqual(creds.__rate_parser__("86400/day"), 0.95)
        # 604800 requests per week = 1 per second, then scaled to 95%
        self.assertAlmostEqual(creds.__rate_parser__("604800/w"),    0.95)
        self.assertAlmostEqual(creds.__rate_parser__("604800/week"), 0.95)
        # 2419200 requests per month (28 days) = 1 per second, then scaled to 95%
        self.assertAlmostEqual(creds.__rate_parser__("2419200/m"),     0.95)
        self.assertAlmostEqual(creds.__rate_parser__("2419200/month"), 0.95)

    @patch("src.credentials.credentials.dotenv.load_dotenv")
    @patch("src.credentials.credentials.requests.post")
    def test_faster_unit_wins_cross_unit_comparison(self, mock_post, _mock_dotenv):
        # Two keys with rates in different units — 3/s vs 30/min.
        # 3/s = 2.85 effective, 30/min = 0.475 effective, so 3/s should win.
        cross_unit_env = {
            "URL_ALCHEMY": "https://eth-mainnet.g.alchemy.com/v2/",
            "API_ALCHEMY": "slow-key,fast-key",
            "RATE_ALCHEMY": "30/min,3/s",
        }

        # Both keys pass the connection test so only the sorting is being checked
        mock_post.return_value = mock_rpc_success()

        with patch.dict(os.environ, cross_unit_env, clear=False):
            creds = Credentials()

        # The 3/s key should be selected as the active credential
        self.assertEqual(creds.api_key, "fast-key")


if __name__ == "__main__":
    unittest.main()
