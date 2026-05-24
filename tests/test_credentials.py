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


if __name__ == "__main__":
    unittest.main()
