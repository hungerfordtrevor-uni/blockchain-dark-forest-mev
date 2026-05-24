# Blockchain Dark Forest – MEV Analysis

## Important instructions

[To be reviewed] `config.yaml` also controls which DEX parsers are enabled through `allowed-dexes`. If `allowed-dexes` is missing or empty, no DEX parsers will run.

---

## Overview

This project explores Miner Extractable Value (MEV) in blockchain environments.  
The goal is to identify adversarial transaction behaviour ("Dark Forest" activity), analyse extraction patterns, and quantify potential value impact.

This work is completed as part of the UniSA Capstone Project.

---

## Environment variables

This project expects at least one set of environment variables to be present, these are an API key, Rate limit, and url.

If you create a .env file in the project root and add them in there, the software will pick this up and load them into the environment during runtime.

- Valid API Key variables are API_ALCHEMY, API_ETHERSCAN, API_INFURA
- Valid Rate limit variables are RATE_ALCHEMY, RATE_ETHERSCAN, RATE_INFURA
- Valid URL variables are URL_ALCHEMY, URL_ETHERSCAN, URL_INFURA

Api keys are comma separated lists, allowing multiple api keys to be used in case one fails

Rate limits are also comma separated lists, and are expected to be the same length as the matching api provider API keys. Each value is written in the form of {quantity}/{timeframe}, with valid timeframes being:
- s, sec, second
- min, minute,
- h, hour
- d, day
- w, week
- m, month

The URL expects all keys from that API provider to be compatible with it. If the api provider includes the API keys in the url, these must be separated from it.

### Example:
.env file
```
API_ALCHEMY=apikey1,apikey2
RATE_ALCHEMY=3/sec,500/min
URL_ALCHEMY=https://eth-mainnet.g.alchemy.com/v2/
```

---

## Project Objectives

- Collect and structure public blockchain transaction data
- Detect potential MEV patterns (e.g. sandwich attacks, frontrunning)
- Analyse frequency and financial impact
- Visualise trends and findings
- Propose mitigation insights

---

## Team Members

- Trevor Hungerford  
- Timothy Lotus
- Akalahandi Pasan De Silva
- Demi Buch
---

## Project Structure
