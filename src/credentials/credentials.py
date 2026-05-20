import string
import yaml
import requests
import dotenv
import os

class Credentials():
    """
    A class to load, store, and access credentials as defined by the config file.

    Variables:
        *.provider (string): The provider of the API key 
        *.url      (string): The url the API key is for
        *.api_key  (string): The API key

    Functions:
        failCredential(): Update a credential as failed / invalid and cycle to the next available key
    """
    def __init__(self) -> None:
        self.__credentials = []
        
        # Load the environment variables
        dotenv.load_dotenv("../../.env")

        # Load and parse Alchemy keys and rates
        alchemy_keys = os.environ.get("API_ALCHEMY")
        if alchemy_keys is not None:
            alchemy_keys = [x.strip() for x in alchemy_keys.split(",")]
        alchemy_rates = os.environ.get("RATE_ALCHEMY")
        if alchemy_rates is not None:
            alchemy_rates = [x.strip() for x in alchemy_rates.split(",")]
        if alchemy_rates is None or alchemy_keys is None or len(alchemy_rates) != len(alchemy_keys):
            alchemy_keys = []
            alchemy_rates = []

        # Load and parse Etherscan keys and rates
        etherscan_keys = os.environ.get("API_ETHERSCAN")
        if etherscan_keys is not None:
            etherscan_keys = [x.strip() for x in etherscan_keys.split(",")]
        etherscan_rates = os.environ.get("RATE_ETHERSCAN")
        if etherscan_rates is not None:
            etherscan_rates = [x.strip() for x in etherscan_rates.split(",")]
        if etherscan_rates is None or etherscan_keys is None or len(etherscan_rates) != len(etherscan_keys):
            etherscan_keys = []
            etherscan_rates = []

        # Load and parse Infura keys and rates
        infura_keys = os.environ.get("API_INFURA")
        if infura_keys is not None:
            infura_keys = [x.strip() for x in infura_keys.split(",")]
        infura_rates = os.environ.get("RATE_INFURA")
        if infura_rates is not None:
            infura_rates = [x.strip() for x in infura_rates.split(",")]
        if infura_rates is None or infura_keys is None or len(infura_rates) != len(infura_keys):
            infura_keys = []
            infura_rates = []

        # Build credential dict
        url = os.environ.get("URL_ALCHEMY")
        for idx, key in enumerate(alchemy_keys):
            k = {
                    "provider": "Alchemy",
                    "api-key": key,
                    "url": url,
                    "rate-per-second": self.__rate_parser__(alchemy_keys[idx])
                }
            if k['rate-per-second'] == 0.0 or k['url'] == "" or key == "":
                continue
            self.__credentials.append(k)

        url = os.environ.get("URL_ETHERSCAN")
        for idx, key in enumerate(etherscan_keys):
            k = {
                    "provider": "Etherscan",
                    "api-key": key,
                    "url": url,
                    "rate-per-second": self.__rate_parser__(etherscan_keys[idx])
                }
            if k['rate-per-second'] == 0.0 or k['url'] == "" or key == "":
                continue
            self.__credentials.append(k)

        url = os.environ.get("URL_INFURA")
        for idx, key in enumerate(infura_keys):
            k = {
                    "provider": "Infura",
                    "api-key": key,
                    "url": url,
                    "rate-per-second": self.__rate_parser__(infura_keys[idx])
                }
            if k['rate-per-second'] == 0.0 or k['url'] == "" or key == "":
                continue
            self.__credentials.append(k)

        # Sort all the keys by fastest first
        self.__credentials.sort(key=lambda x: x["rate-per-second"], reverse=True)

        # Format each credential with the two following attributes.
        # - A valid flag that disables upon failure. Resets with each run
        # - A normalized per/second rate limit based on the fastest rate. Upon 
        #   reaching the limit, this will failover to the next key.
        for cred in self.__credentials:
            # Check to ensure all required values are in config file
            try:
                if "provider" not in cred.keys() or "api-key" not in cred.keys() or "url" not in cred.keys():
                    raise KeyError("A credential in config file is invalid. It must contain a 'provider', 'api-key', and 'url'")
            except Exception as e:
                print(e)
                cred["is-valid"] = False
                continue

            try:
                # Test API key connection ---
                if not self.__test_connection__(cred):
                    cred["is-valid"] = False
                    continue

                # If API test passes, mark as valid
                cred["is-valid"] = True

            except Exception as e:
                # Print out a warning message about the credential that failed and why
                print(f"Credential failed!\nProvider: {cred['provider']}\nURL: {cred['url']}\n error: {e}")
                cred["is-valid"] = False
                continue

        # Drop all invalid keys
        self.__credentials = [cred for cred in self.__credentials if cred["is-valid"]]
        number_of_credentials = len(self.__credentials)

        # Throw error if there are no valid credentials
        if number_of_credentials == 0:
            raise ValueError("There are no valid credentials to use")

        # Sort valid keys based on rate-per-second
        self.__credentials.sort(key=lambda x: x["rate-per-second"], reverse=True)

        # Save the fastest credential as the currently available one.
        self.__current_credential = 0  # position in the current credentials lest that is being used (0 value list)
        self.__number_of_credentials = number_of_credentials
        
        self.__update_credential__()

    def failCredential(self, reason: str = ''):
        """
        This function updates an api key as invalid and will cycle to the next key. If there are no more keys
        available, it will throw a ValueError
        """
        # Print an error message
        print("API key has failed")
        if reason != '': print("Reason: " + reason)
        print("--- Credential ---")
        print(self)

        # Increment the current credential number and ensure it is valid
        self.__current_credential = self.__current_credential + 1
        if self.__current_credential < self.__number_of_credentials:
            self.__update_credential__()
            print("New credential loaded\n")
        else:
            raise ValueError("No more valid API keys")

    def __update_credential__(self):
        """
        This function will update the class' public credentials that are accessed via:
        - credential.provider
        - credential.url
        - credential.api_key
        """
        self.provider = self.__credentials[self.__current_credential]["provider"]
        self.url = self.__credentials[self.__current_credential]["url"]
        self.api_key = self.__credentials[self.__current_credential]["api-key"]


    def __rate_parser__(self, rate: str):
        """
        This function takes the rate string and parses it into the proper key and value for normalizing
        """

        speed, period = rate.split("/", 1)
        key_capacity = 0.95  # Percentage of max speed that they key should operate at.

        match period:
            case "s"|"sec"|"second":
                return {"rate-limit": {"requests-per-second": int(speed) * key_capacity}}
            case "min"|"minute":
                return {"rate-limit": {"requests-per-second": int(speed) / 60 * key_capacity}}
            case "h"|"hour":
                return {"rate-limit": {"requests-per-second": int(speed) / 60 / 60 * key_capacity}}
            case "d"|"day":
                return {"rate-limit": {"requests-per-second": int(speed) / 24 / 60 / 60 * key_capacity}}
            case "w"|"week":
                return {"rate-limit": {"requests-per-second": int(speed) / 7 / 24 / 60 / 60 * key_capacity}}
            case "m"|"month":
                return {"rate-limit": {"requests-per-second": int(speed) / 28 / 24 / 60 / 60 * key_capacity}}

    def __test_connection__(self, cred: dict) -> bool:
        """
        Test whether an API credential is valid by making a simple Ethereum RPC call.

        Returns:
            True  -> API key is valid and endpoint is working
            False -> API key or endpoint failed
        """

        # Build a lightweight JSON-RPC request.
        # eth_blockNumber is used because it is fast, cheap, and always available.
        payload = {
            "jsonrpc": "2.0",
            "method": "eth_blockNumber",
            "params": [],
            "id": 1
        }

        try:
            # Send POST request to the provider (e.g. Alchemy/Infura)
            # timeout prevents the program from hanging indefinitely
            response = requests.post(cred["url"], json=payload, timeout=5)

            # Check for HTTP-level errors (e.g. 401, 403, 500)
            if response.status_code != 200:
                raise Exception(f"HTTP {response.status_code}")

            # Parse JSON response from the node
            data = response.json()

            # Check for JSON-RPC errors (even if HTTP status was 200)
            # This can indicate invalid API key, rate limiting, etc.
            if "error" in data:
                raise Exception(data["error"].get("message", "RPC error"))

            # Ensure the response contains a valid result field
            # Missing result usually means something went wrong
            if "result" not in data:
                raise Exception("No result returned")

            # If all checks pass, the credential is valid
            return True

        except Exception as e:
            # Catch any failure (network issues, invalid key, bad response, etc.)
            # Print reason for debugging/logging purposes
            print(f"Credential failed validation: {e}")
            return False

    def __str__(self) -> str:
        return f"Provider: {self.provider}\nURL:      {self.url}\nAPI Key:  {self.api_key}\n"
