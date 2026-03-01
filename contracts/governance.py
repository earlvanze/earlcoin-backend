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
        return Seq(bal, bal.hasValue(), bal.value() >= min_amount)

    # propose(file_hash: bytes32, start_ts: u64, end_ts: u64, option_count: u64)
    on_propose = Seq(
        Assert(Txn.application_args.length() == Int(5)),
        Assert(asset_balance_ge(App.globalGet(MIN_PROP))),
        (file_hash := Txn.application_args[1]),
        (start_ts := Btoi(Txn.application_args[2])),
        (end_ts := Btoi(Txn.application_args[3])),
        (option_count := Btoi(Txn.application_args[4])),
        Assert(Len(file_hash) == Int(32)),
        Assert(start_ts < end_ts),
        Assert(option_count >= Int(2)),
        Assert(option_count <= Int(10)),
        (pid := App.globalGet(NEXT_ID)),
        (meta := Concat(
            Txn.sender(),
            Itob(start_ts),
            Itob(end_ts),
            Itob(option_count),
            Itob(Int(0)),  # status 0 = active
            file_hash,
            BytesZero(Int(32)),
        )),
        Assert(Len(meta) == META_SIZE),
        App.box_create(_proposal_key(pid), META_SIZE),
        App.box_put(_proposal_key(pid), meta),
        App.box_create(_results_key(pid), RESULTS_SIZE),
        App.box_put(_results_key(pid), BytesZero(RESULTS_SIZE)),
        App.globalPut(NEXT_ID, pid + Int(1)),
        Approve(),
    )

    # vote(proposal_id: u64, choice: u64)
    on_vote = Seq(
        Assert(Txn.application_args.length() == Int(3)),
        (pid := Btoi(Txn.application_args[1])),
        (choice := Btoi(Txn.application_args[2])),
        (meta := App.box_get(_proposal_key(pid))),
        Assert(meta.hasValue()),
        (meta_bytes := meta.value()),
        (start_ts := Btoi(Extract(meta_bytes, Int(32), Int(8)))),
        (end_ts := Btoi(Extract(meta_bytes, Int(40), Int(8)))),
        (option_count := Btoi(Extract(meta_bytes, Int(48), Int(8)))),
        (status := Btoi(Extract(meta_bytes, Int(56), Int(8)))),
        Assert(status == Int(0)),
        Assert(choice < option_count),
        Assert(Global.latest_timestamp() >= start_ts),
        Assert(Global.latest_timestamp() <= end_ts),
        # must hold >= 1 EARL at vote time
        Assert(asset_balance_ge(Int(1))),
        (vote_box := App.box_get(_vote_key(pid))),
        Assert(vote_box.hasValue() == Int(0)),
        App.box_put(_vote_key(pid), Itob(choice)),
        Approve(),
    )

    # finalize(proposal_id: u64, results_blob: bytes(80), snapshot_hash: bytes32, total_votes: u64)
    on_finalize = Seq(
        Assert(Txn.application_args.length() == Int(5)),
        (pid := Btoi(Txn.application_args[1])),
        (results_blob := Txn.application_args[2]),
        (snapshot_hash := Txn.application_args[3]),
        (total_votes := Btoi(Txn.application_args[4])),
        Assert(Len(results_blob) == RESULTS_SIZE),
        Assert(Len(snapshot_hash) == Int(32)),
        (meta := App.box_get(_proposal_key(pid))),
        Assert(meta.hasValue()),
        (meta_bytes := meta.value()),
        (start_ts := Btoi(Extract(meta_bytes, Int(32), Int(8)))),
        (end_ts := Btoi(Extract(meta_bytes, Int(40), Int(8)))),
        (option_count := Btoi(Extract(meta_bytes, Int(48), Int(8)))),
        (status := Btoi(Extract(meta_bytes, Int(56), Int(8)))),
        (file_hash := Extract(meta_bytes, Int(64), Int(32))),
        Assert(status == Int(0)),
        Assert(Global.latest_timestamp() > end_ts),
        # quorum check: total_votes >= total_supply * quorum_bps / 10000
        (total_supply := AssetParam.total(App.globalGet(EARL_ASA))),
        Assert(total_supply.hasValue()),
        (required := (total_supply.value() * App.globalGet(QUORUM_BPS)) / Int(10000)),
        Assert(total_votes >= required),
        # update results + metadata
        App.box_put(_results_key(pid), results_blob),
        (new_meta := Concat(
            Extract(meta_bytes, Int(0), Int(32)),
            Itob(start_ts),
            Itob(end_ts),
            Itob(option_count),
            Itob(Int(1)),
            file_hash,
            snapshot_hash,
        )),
        App.box_put(_proposal_key(pid), new_meta),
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
