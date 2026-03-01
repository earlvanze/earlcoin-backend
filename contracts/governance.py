from pyteal import *

# Governance contract with per-proposal voting periods
# Stores proposal metadata + snapshot hash on-chain.

ADMIN = Bytes("admin")
EARL_ASA = Bytes("earl_asa")
QUORUM_BPS = Bytes("quorum_bps")
MIN_PROP = Bytes("min_prop")
NEXT_ID = Bytes("next_id")

META_SIZE = Int(128)   # proposer(32) + start(8) + end(8) + option_count(8) + status(8) + file_hash(32) + snapshot_hash(32)
RESULTS_SIZE = Int(80) # 10 * uint64


def _proposal_key(pid: Expr) -> Expr:
    return Concat(Bytes("p"), Itob(pid))


def _results_key(pid: Expr) -> Expr:
    return Concat(Bytes("r"), Itob(pid))


def _vote_key(pid: Expr) -> Expr:
    return Concat(Bytes("v"), Itob(pid), Txn.sender())


def approval() -> Expr:
    on_create = Seq(
        Assert(Txn.application_args.length() >= Int(3)),
        App.globalPut(ADMIN, Txn.sender()),
        App.globalPut(EARL_ASA, Btoi(Txn.application_args[0])),
        App.globalPut(QUORUM_BPS, Btoi(Txn.application_args[1])),
        App.globalPut(MIN_PROP, Btoi(Txn.application_args[2])),
        App.globalPut(NEXT_ID, Int(1)),
        Approve(),
    )

    def asset_balance_ge(min_amount: Expr) -> Expr:
        bal = AssetHolding.balance(Txn.sender(), App.globalGet(EARL_ASA))
        return Seq(bal, And(bal.hasValue(), bal.value() >= min_amount))

    # propose(file_hash: bytes32, start_ts: u64, end_ts: u64, option_count: u64)
    pid = App.globalGet(NEXT_ID)
    meta = Concat(
        Txn.sender(),
        Itob(Btoi(Txn.application_args[2])),
        Itob(Btoi(Txn.application_args[3])),
        Itob(Btoi(Txn.application_args[4])),
        Itob(Int(0)),  # status 0 = active
        Txn.application_args[1],
        BytesZero(Int(32)),
    )

    on_propose = Seq(
        Assert(Txn.application_args.length() == Int(5)),
        Assert(asset_balance_ge(App.globalGet(MIN_PROP))),
        Assert(Len(Txn.application_args[1]) == Int(32)),
        Assert(Btoi(Txn.application_args[2]) < Btoi(Txn.application_args[3])),
        Assert(Btoi(Txn.application_args[4]) >= Int(2)),
        Assert(Btoi(Txn.application_args[4]) <= Int(10)),
        Assert(Len(meta) == META_SIZE),
        Assert(App.box_create(_proposal_key(pid), META_SIZE)),
        App.box_put(_proposal_key(pid), meta),
        Assert(App.box_create(_results_key(pid), RESULTS_SIZE)),
        App.box_put(_results_key(pid), BytesZero(RESULTS_SIZE)),
        App.globalPut(NEXT_ID, pid + Int(1)),
        Approve(),
    )

    # vote(proposal_id: u64, choice: u64)
    vote_pid = Btoi(Txn.application_args[1])
    vote_choice = Btoi(Txn.application_args[2])
    vote_meta = App.box_get(_proposal_key(vote_pid))
    vote_meta_bytes = vote_meta.value()
    vote_start = Btoi(Extract(vote_meta_bytes, Int(32), Int(8)))
    vote_end = Btoi(Extract(vote_meta_bytes, Int(40), Int(8)))
    vote_option_count = Btoi(Extract(vote_meta_bytes, Int(48), Int(8)))
    vote_status = Btoi(Extract(vote_meta_bytes, Int(56), Int(8)))
    vote_box = App.box_get(_vote_key(vote_pid))

    on_vote = Seq(
        Assert(Txn.application_args.length() == Int(3)),
        vote_meta,
        Assert(vote_meta.hasValue()),
        Assert(vote_status == Int(0)),
        Assert(vote_choice < vote_option_count),
        Assert(Global.latest_timestamp() >= vote_start),
        Assert(Global.latest_timestamp() <= vote_end),
        # must hold >= 1 EARL at vote time
        Assert(asset_balance_ge(Int(1))),
        vote_box,
        Assert(vote_box.hasValue() == Int(0)),
        App.box_put(_vote_key(vote_pid), Itob(vote_choice)),
        Approve(),
    )

    # finalize(proposal_id: u64, results_blob: bytes(80), snapshot_hash: bytes32, total_votes: u64)
    fin_pid = Btoi(Txn.application_args[1])
    fin_results = Txn.application_args[2]
    fin_snapshot = Txn.application_args[3]
    fin_total_votes = Btoi(Txn.application_args[4])
    fin_meta = App.box_get(_proposal_key(fin_pid))
    fin_meta_bytes = fin_meta.value()
    fin_start = Btoi(Extract(fin_meta_bytes, Int(32), Int(8)))
    fin_end = Btoi(Extract(fin_meta_bytes, Int(40), Int(8)))
    fin_option_count = Btoi(Extract(fin_meta_bytes, Int(48), Int(8)))
    fin_status = Btoi(Extract(fin_meta_bytes, Int(56), Int(8)))
    fin_file_hash = Extract(fin_meta_bytes, Int(64), Int(32))
    fin_total_supply = AssetParam.total(App.globalGet(EARL_ASA))
    fin_required = (fin_total_supply.value() * App.globalGet(QUORUM_BPS)) / Int(10000)
    fin_new_meta = Concat(
        Extract(fin_meta_bytes, Int(0), Int(32)),
        Itob(fin_start),
        Itob(fin_end),
        Itob(fin_option_count),
        Itob(Int(1)),
        fin_file_hash,
        fin_snapshot,
    )

    on_finalize = Seq(
        Assert(Txn.application_args.length() == Int(5)),
        Assert(Len(fin_results) == RESULTS_SIZE),
        Assert(Len(fin_snapshot) == Int(32)),
        fin_meta,
        Assert(fin_meta.hasValue()),
        Assert(fin_status == Int(0)),
        Assert(Global.latest_timestamp() > fin_end),
        fin_total_supply,
        Assert(fin_total_supply.hasValue()),
        Assert(fin_total_votes >= fin_required),
        App.box_put(_results_key(fin_pid), fin_results),
        App.box_put(_proposal_key(fin_pid), fin_new_meta),
        Approve(),
    )

    on_call = Cond(
        [Txn.application_args[0] == Bytes("propose"), on_propose],
        [Txn.application_args[0] == Bytes("vote"), on_vote],
        [Txn.application_args[0] == Bytes("finalize"), on_finalize],
    )

    return Cond(
        [Txn.application_id() == Int(0), on_create],
        [Txn.on_completion() == OnComplete.NoOp, on_call],
        [Txn.on_completion() == OnComplete.DeleteApplication, Return(Txn.sender() == App.globalGet(ADMIN))],
        [Txn.on_completion() == OnComplete.UpdateApplication, Return(Txn.sender() == App.globalGet(ADMIN))],
        [Txn.on_completion() == OnComplete.OptIn, Approve()],
        [Txn.on_completion() == OnComplete.CloseOut, Approve()],
        [Txn.on_completion() == OnComplete.ClearState, Approve()],
    )


def clear() -> Expr:
    return Approve()
