# deploy_governance.py
import os, base64
from dotenv import load_dotenv
from algosdk.v2client import algod
from algosdk import account, mnemonic
from algosdk.transaction import ApplicationCreateTxn, OnComplete, StateSchema

load_dotenv()

# Config
ALGOD_ADDRESS = os.getenv("ALGOD_ADDRESS", "https://testnet-api.algonode.cloud")
ALGOD_TOKEN   = os.getenv("ALGOD_TOKEN", "")
# Use the VNFT mnemonic provided by user
MNEMONIC      = os.getenv("VNFT_ADMIN_MNEMONIC") or os.getenv("MNEMONIC")

if not MNEMONIC:
    raise SystemExit("Error: VNFT_ADMIN_MNEMONIC or MNEMONIC not set in environment.")

EARL_ASA_ID   = 747899490
QUORUM_BPS    = 6000 # 60%
MIN_PROP      = 1_000_000 # 1 EARL (assuming 6 decimals)

def compile_program(client, source_code):
    compile_response = client.compile(source_code)
    return base64.b64decode(compile_response['result'])

client = algod.AlgodClient(ALGOD_TOKEN, ALGOD_ADDRESS)
sk = mnemonic.to_private_key(MNEMONIC)
addr = account.address_from_private_key(sk)

with open("build/governance/approval.teal", "r") as f:
    approval_source = f.read()
with open("build/governance/clear.teal", "r") as f:
    clear_source = f.read()

approval_prog = compile_program(client, approval_source)
clear_prog = compile_program(client, clear_source)

# 4 Ints (earl_asa, quorum_bps, min_prop, next_id), 1 Byte (admin)
global_schema = StateSchema(num_uints=4, num_byte_slices=1)
local_schema = StateSchema(num_uints=0, num_byte_slices=0)

params = client.suggested_params()

# create(earl_asa, quorum_bps, min_prop)
args = [
    EARL_ASA_ID.to_bytes(8, 'big'),
    QUORUM_BPS.to_bytes(8, 'big'),
    MIN_PROP.to_bytes(8, 'big')
]

txn = ApplicationCreateTxn(
    sender=addr,
    sp=params,
    on_complete=OnComplete.NoOpOC,
    approval_program=approval_prog,
    clear_program=clear_prog,
    global_schema=global_schema,
    local_schema=local_schema,
    app_args=args
)

signed_txn = txn.sign(sk)
tx_id = client.send_transaction(signed_txn)
print(f"Deploying Governance App. TX ID: {tx_id}")

# Wait for confirmation
import time
while True:
    info = client.pending_transaction_info(tx_id)
    if info.get("confirmed-round", 0) > 0:
        app_id = info['application-index']
        print(f"Governance App Deployed! APP ID: {app_id}")
        break
    time.sleep(1)
