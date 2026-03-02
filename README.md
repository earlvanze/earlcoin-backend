# EarlCoin Backend (Governance Contracts)

This repository contains the Algorand governance smart contract and helper scripts for the EarlCoin DAO.

## Contents
- `contracts/governance.py` — PyTeal governance contract (propose/vote/finalize)
- `compile_governance.py` — compiles TEAL to `build/governance/`
- `deploy_governance.py` — deploys the governance app
- `make_proposal.py` — submits on-chain proposals

## Requirements
- Python 3.10+
- PyTeal + Algorand SDK

## Quick Start
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python compile_governance.py
```

## Environment
Set the following env vars as needed:
- `VNFT_ADMIN_MNEMONIC` (deployer)
- `ALGOD_ADDRESS`
- `ALGOD_TOKEN`
- `EARL_ASA_ID`

## Notes
- TEAL output lands in `build/governance/`
- This repo is focused on on-chain governance only.
