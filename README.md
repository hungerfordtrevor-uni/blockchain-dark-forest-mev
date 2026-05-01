# Blockchain Dark Forest – MEV Analysis

## Important instructions

Upon cloning this repository, ensure you run the below command to ensure the config file is not tracked. This is to prevent any accidental publishing of api keys to the repository

`git update-index --skip-worktree config.yaml`

`config.yaml` also controls which DEX parsers are enabled through `allowed-dexes`. If `allowed-dexes` is missing or empty, no DEX parsers will run.

---

## Overview

This project explores Miner Extractable Value (MEV) in blockchain environments.  
The goal is to identify adversarial transaction behaviour ("Dark Forest" activity), analyse extraction patterns, and quantify potential value impact.

This work is completed as part of the UniSA Capstone Project.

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
- Rameen Qureshi  
- Demi Buch
---

## Project Structure
