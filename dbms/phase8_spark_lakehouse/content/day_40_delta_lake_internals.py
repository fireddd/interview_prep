"""
=============================================================================
Day 40 — Delta Lake Internals: the Transaction Log IS the Table
=============================================================================

Probed at: Databricks (their format — expect a whiteboard walk of _delta_log),
Uber, Netflix, Snowflake (they'll ask you to compare). Day 36 gave the
30,000-ft view of table formats (snapshot log + optimistic commits, Iceberg/
Delta/Hudi compared). TODAY we build Delta specifically, at the JSON-action
level a Databricks interviewer actually probes: what's IN a commit file, how
two writers race on version N+1, how time travel is just a log fold, why
checkpoints exist, what OPTIMIZE and Z-ORDER physically do, and how schema
enforcement/evolution ride the same log.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION: the "object store" is a dict
of IMMUTABLE blobs with one atomic primitive — put-if-absent. That primitive
is the entire concurrency story. (Fun fact worth saying: S3 lacked it until
conditional writes shipped in late 2024, which is why Delta-on-S3 needed a
DynamoDB-based commit coordinator while ADLS/GCS worked natively.)

-----------------------------------------------------------------------------
THE LAYOUT (what `ls` shows on a real Delta table)
-----------------------------------------------------------------------------
    my_table/
      part-00000-....parquet          <- data files: immutable, never edited
      part-00001-....parquet
      _delta_log/
        00000000000000000000.json     <- commit 0: protocol, metaData, add...
        00000000000000000001.json     <- commit 1: add / remove / commitInfo
        ...
        00000000000000000010.checkpoint.parquet   <- folded state every N commits
        _last_checkpoint                          <- pointer to newest checkpoint

    THE TABLE = the result of FOLDING the log:  files you've ADDed minus files
    you've REMOVEd, plus the latest metaData.  Data files are never mutated —
    every change is new files + a new log entry.

THE ACTIONS (know these five):
    protocol    minReaderVersion/minWriterVersion — clients too old must refuse
    metaData    schema (JSON), partition columns, table id
    add         path, size, partitionValues, stats{numRecords,minValues,maxValues},
                dataChange (true = new data; false = rearrangement like OPTIMIZE)
    remove      path, deletionTimestamp, dataChange
    commitInfo  operation ('WRITE'/'DELETE'/'OPTIMIZE'...), who, when — audit + AQE

-----------------------------------------------------------------------------
OPTIMISTIC CONCURRENCY: version N+1 is a put-if-absent race
-----------------------------------------------------------------------------
A writer: (1) reads the table at version N, (2) writes its DATA files (safe —
nobody references them yet), (3) tries to CREATE _delta_log/N+1.json. Exactly
one creator wins — that atomic create IS the commit point. The loser re-reads
the winner's commit and asks "does what they did invalidate what I did?" by
OPERATION TYPE:
    blind APPEND  vs  anything that didn't change schema  -> safe, retry at N+2
    my DELETE/OPTIMIZE read files the winner REMOVED       -> ConcurrentDelete, abort
    my DELETE     vs  winner APPENDed rows my predicate might hit -> ConcurrentAppend
No locks, no coordinator (given atomic create) — ACID from a filesystem primitive.

-----------------------------------------------------------------------------
WAR STORIES THIS FILE ENCODES
-----------------------------------------------------------------------------
CONCURRENT WRITERS: two nightly jobs pointed at one Hive-style dir used to
either double-write or silently clobber; on Delta one wins version N+1 and the
other retries or aborts LOUDLY. Demo 2 is that incident, deterministically.
SMALL FILES: a streaming job committing every 30s wrote ~100k tiny files;
queries spent longer LISTING and OPENING than scanning. OPTIMIZE (compaction)
rewrites them into few big files with dataChange=false — same rows, so
concurrent readers and the change feed are undisturbed. Demo 4.
=============================================================================
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


# =============================================================================
# 0. The "object store": immutable blobs + atomic put-if-absent.
# =============================================================================

class ObjectStore:
    """A dict standing in for S3/ADLS/GCS. Blobs are IMMUTABLE once written;
    `put_if_absent` is the single atomic primitive Delta's commit needs."""

    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}
        self.get_count = 0                       # instrumentation for demos

    def put_if_absent(self, path: str, data: bytes) -> bool:
        """Atomic create-if-not-exists — the commit point. Returns False if
        someone else already created `path` (you lost the race)."""
        if path in self._blobs:
            return False
        self._blobs[path] = data
        return True

    def put_new(self, path: str, data: bytes) -> None:
        """For data files, whose names are unique by construction."""
        assert path not in self._blobs, f"immutable store: {path} exists"
        self._blobs[path] = data

    def get(self, path: str) -> bytes:
        self.get_count += 1
        return self._blobs[path]

    def exists(self, path: str) -> bool:
        return path in self._blobs

    def list(self, prefix: str) -> list[str]:
        return sorted(p for p in self._blobs if p.startswith(prefix))


# =============================================================================
# 1. The Delta table: data files + a _delta_log of JSON actions.
# =============================================================================

class ConcurrentDeleteError(Exception):
    """A file this transaction read/removed was removed by a winner."""


class ConcurrentAppendError(Exception):
    """A winner appended data this transaction's predicate might have read."""


class SchemaEnforcementError(Exception):
    """Row shape doesn't match the table schema (write-time enforcement)."""


@dataclass
class Snapshot:
    """Table state at one version = the fold of the log up to it."""
    version: int
    files: dict                                  # path -> add-action dict
    schema: dict                                 # col -> type name
    log_files_read: int = 0

    def rows(self, store: ObjectStore) -> list[dict]:
        out = []
        for path in sorted(self.files):
            for row in json.loads(store.get(path)):
                # schema evolution: old files lack new columns -> null-fill
                out.append({c: row.get(c) for c in self.schema})
        return out


CHECKPOINT_INTERVAL = 10
PY_TYPES = {"int": int, "str": str}


class DeltaTable:
    def __init__(self, store: ObjectStore, path: str):
        self.store = store
        self.path = path

    # ------------------------------------------------------------------ util
    def _log_path(self, version: int) -> str:
        return f"{self.path}/_delta_log/{version:020d}.json"

    def _checkpoint_path(self, version: int) -> str:
        return f"{self.path}/_delta_log/{version:020d}.checkpoint.json"

    @staticmethod
    def _encode(actions: list[dict]) -> bytes:
        return "\n".join(json.dumps(a, sort_keys=True) for a in actions).encode()

    @staticmethod
    def _decode(blob: bytes) -> list[dict]:
        return [json.loads(line) for line in blob.decode().splitlines()]

    # ---------------------------------------------------------------- create
    @classmethod
    def create(cls, store: ObjectStore, path: str, schema: dict) -> "DeltaTable":
        t = cls(store, path)
        actions = [
            {"protocol": {"minReaderVersion": 1, "minWriterVersion": 2}},
            {"metaData": {"id": "tbl-0001", "schemaString": json.dumps(schema),
                          "partitionColumns": []}},
            {"commitInfo": {"operation": "CREATE TABLE", "version": 0}},
        ]
        created = store.put_if_absent(t._log_path(0), cls._encode(actions))
        assert created, f"table already exists at {path}"
        return t

    def latest_version(self) -> int:
        logs = [p for p in self.store.list(f"{self.path}/_delta_log/")
                if p.endswith(".json") and "checkpoint" not in p]
        return int(logs[-1].rsplit("/", 1)[1].split(".")[0])

    # ------------------------------------------------- snapshot = a log fold
    def snapshot(self, version: int | None = None) -> Snapshot:
        """Reconstruct table state at `version` (default: latest) by folding
        actions oldest -> newest, starting from the newest checkpoint <= it."""
        if version is None:
            version = self.latest_version()
        files: dict = {}
        schema: dict = {}
        reads = 0
        start = 0
        # start from a checkpoint if one exists at or before `version`
        lc_path = f"{self.path}/_delta_log/_last_checkpoint"
        if self.store.exists(lc_path):
            cp_version = json.loads(self.store.get(lc_path))["version"]
            reads += 1
            if cp_version <= version:
                for a in self._decode(self.store.get(self._checkpoint_path(cp_version))):
                    if "add" in a:
                        files[a["add"]["path"]] = a["add"]
                    elif "metaData" in a:
                        schema = json.loads(a["metaData"]["schemaString"])
                reads += 1
                start = cp_version + 1
        for v in range(start, version + 1):
            for a in self._decode(self.store.get(self._log_path(v))):
                if "add" in a:
                    files[a["add"]["path"]] = a["add"]
                elif "remove" in a:
                    files.pop(a["remove"]["path"], None)
                elif "metaData" in a:
                    schema = json.loads(a["metaData"]["schemaString"])
            reads += 1
        return Snapshot(version=version, files=files, schema=schema,
                        log_files_read=reads)

    def read(self, version: int | None = None) -> list[dict]:
        return self.snapshot(version).rows(self.store)

    # --------------------------------------- the optimistic commit protocol
    def _commit(self, op: str, actions: list[dict], read_version: int,
                read_files: frozenset = frozenset()) -> int:
        """Try to create _delta_log/{read_version+1}.json; on losing the race,
        run the conflict check against each winner and retry or abort."""
        attempt = read_version + 1
        while True:
            payload = self._encode(
                actions + [{"commitInfo": {"operation": op, "version": attempt}}])
            if self.store.put_if_absent(self._log_path(attempt), payload):
                return attempt                       # WE are version `attempt`
            # Lost: someone else IS version `attempt`. Reconcile by op type.
            winner = self._decode(self.store.get(self._log_path(attempt)))
            self._check_conflict(op, read_files, winner)
            attempt += 1                             # safe -> retry on top

    @staticmethod
    def _check_conflict(my_op: str, my_read_files: frozenset,
                        winner_actions: list[dict]) -> None:
        winner_removed = {a["remove"]["path"] for a in winner_actions if "remove" in a}
        winner_added_data = any(
            "add" in a and a["add"].get("dataChange", True) for a in winner_actions)
        if my_op == "append":
            return                                   # blind append reads nothing
        # DELETE / OPTIMIZE read table state at read_version:
        if my_read_files & winner_removed:
            raise ConcurrentDeleteError(
                f"{my_op}: files {sorted(my_read_files & winner_removed)} "
                "were removed by a concurrent commit")
        if my_op == "delete" and winner_added_data:
            raise ConcurrentAppendError(
                "delete: a concurrent append added rows the predicate might match")
        # OPTIMIZE vs append is fine: compaction only touches files it read.

    # -------------------------------------------------------------- writes
    def _write_data_file(self, rows: list[dict], version_hint: int,
                         seq: int, data_change: bool) -> dict:
        path = f"{self.path}/part-{version_hint:05d}-{seq:04d}.json"
        self.store.put_new(path, json.dumps(rows).encode())
        cols = rows[0].keys()
        stats = {"numRecords": len(rows),
                 "minValues": {c: min(r[c] for r in rows) for c in cols},
                 "maxValues": {c: max(r[c] for r in rows) for c in cols}}
        return {"add": {"path": path, "size": len(json.dumps(rows)),
                        "stats": stats, "dataChange": data_change}}

    def _enforce_schema(self, rows: list[dict], schema: dict) -> None:
        """Write-time enforcement — the lakehouse's answer to swamp data.
        Extra columns or wrong types are REJECTED (missing columns read as null)."""
        for row in rows:
            extra = set(row) - set(schema)
            if extra:
                raise SchemaEnforcementError(
                    f"columns {sorted(extra)} not in schema "
                    f"{sorted(schema)} — use evolve_schema() to add them")
            for col, val in row.items():
                if val is not None and not isinstance(val, PY_TYPES[schema[col]]):
                    raise SchemaEnforcementError(
                        f"{col}={val!r} is not {schema[col]}")

    def append(self, rows: list[dict], rows_per_file: int = 10**9) -> int:
        """A blind append: write data files, then commit adds optimistically."""
        read_version = self.latest_version()
        snap = self.snapshot(read_version)
        self._enforce_schema(rows, snap.schema)
        actions = [self._write_data_file(rows[i:i + rows_per_file],
                                         read_version + 1, seq, data_change=True)
                   for seq, i in enumerate(range(0, len(rows), rows_per_file))]
        return self._commit("append", actions, read_version)

    def delete_where(self, col: str, lo, hi) -> int:
        """DELETE rows with lo <= col <= hi: rewrite affected files (copy-on-
        write), remove originals. Data skipping picks the files to touch."""
        read_version = self.latest_version()
        snap = self.snapshot(read_version)
        actions: list[dict] = []
        touched: set[str] = set()
        seq = 0
        for path, add in sorted(snap.files.items()):
            s = add["stats"]
            if s["maxValues"][col] < lo or s["minValues"][col] > hi:
                continue                               # file can't contain a hit
            touched.add(path)
            survivors = [r for r in json.loads(self.store.get(path))
                         if not (lo <= r[col] <= hi)]
            actions.append({"remove": {"path": path, "dataChange": True}})
            if survivors:
                actions.append(self._write_data_file(
                    survivors, read_version + 1, 9000 + seq, data_change=True))
                seq += 1
        return self._commit("delete", actions, read_version,
                            read_files=frozenset(touched))

    def optimize(self, zorder_cols: tuple = (), rows_per_file: int = 10**9) -> int:
        """OPTIMIZE (compaction), optionally with Z-ORDER clustering. Rewrites
        the same rows into fewer/better files: dataChange=false throughout, so
        streams and concurrent readers see no new data."""
        read_version = self.latest_version()
        snap = self.snapshot(read_version)
        rows = snap.rows(self.store)
        if zorder_cols:
            rows = zorder_sort(rows, *zorder_cols)
        actions: list[dict] = [{"remove": {"path": p, "dataChange": False}}
                               for p in sorted(snap.files)]
        for seq, i in enumerate(range(0, len(rows), rows_per_file)):
            actions.append(self._write_data_file(
                rows[i:i + rows_per_file], read_version + 1, seq, data_change=False))
        return self._commit("optimize", actions, read_version,
                            read_files=frozenset(snap.files))

    def evolve_schema(self, new_col: str, type_name: str) -> int:
        """Schema EVOLUTION: additive change committed as a new metaData action
        (mergeSchema). Old data files stay as-is; readers null-fill."""
        read_version = self.latest_version()
        snap = self.snapshot(read_version)
        schema = dict(snap.schema)
        schema[new_col] = type_name
        action = {"metaData": {"id": "tbl-0001",
                               "schemaString": json.dumps(schema),
                               "partitionColumns": []}}
        return self._commit("evolve_schema", [action], read_version)

    # ------------------------------------------------------------ checkpoint
    def checkpoint(self) -> int:
        """Fold the log once, persist the folded state, point _last_checkpoint
        at it. New readers replay checkpoint + tail instead of every commit."""
        v = self.latest_version()
        snap = self.snapshot(v)
        actions = [{"metaData": {"id": "tbl-0001",
                                 "schemaString": json.dumps(snap.schema),
                                 "partitionColumns": []}}]
        actions += [{"add": add} for _, add in sorted(snap.files.items())]
        self.store.put_new(self._checkpoint_path(v), self._encode(actions))
        self.store._blobs[f"{self.path}/_delta_log/_last_checkpoint"] = \
            json.dumps({"version": v}).encode()      # tiny mutable pointer file
        return v

    # ---------------------------------------------- incremental change feed
    def changes(self, from_version: int) -> list[tuple[int, str, list[dict]]]:
        """What a streaming reader consumes: per commit > from_version, the
        rows in files added with dataChange=true. OPTIMIZE commits contribute
        NOTHING (dataChange=false) — compaction must not replay old data."""
        out = []
        for v in range(from_version + 1, self.latest_version() + 1):
            actions = self._decode(self.store.get(self._log_path(v)))
            op = next(a["commitInfo"]["operation"] for a in actions if "commitInfo" in a)
            new_rows: list[dict] = []
            for a in actions:
                if "add" in a and a["add"].get("dataChange", True):
                    new_rows.extend(json.loads(self.store.get(a["add"]["path"])))
            out.append((v, op, new_rows))
        return out


# =============================================================================
# 2. Z-ORDER: interleave bits so ONE sort order serves range queries on BOTH
#    columns — that's what makes per-file min/max stats prune multi-dim.
# =============================================================================

def interleave_bits(x: int, y: int, bits: int = 16) -> int:
    """Morton/Z-value: bit i of x -> bit 2i, bit i of y -> bit 2i+1. Nearby
    (x, y) points get nearby z-values, so contiguous files cover small TILES
    of (x, y) space instead of thin slices of one dimension."""
    z = 0
    for i in range(bits):
        z |= ((x >> i) & 1) << (2 * i)
        z |= ((y >> i) & 1) << (2 * i + 1)
    return z


def zorder_sort(rows: list[dict], col_x: str, col_y: str) -> list[dict]:
    return sorted(rows, key=lambda r: interleave_bits(r[col_x], r[col_y]))


def files_read_for_range(snap: Snapshot, col: str, lo, hi) -> tuple[int, int]:
    """Data skipping: consult each add-action's min/max stats; count
    (files_read, files_skipped) for `lo <= col <= hi`."""
    read = skipped = 0
    for add in snap.files.values():
        s = add["stats"]
        if s["maxValues"][col] < lo or s["minValues"][col] > hi:
            skipped += 1
        else:
            read += 1
    return read, skipped


# --- Demos -------------------------------------------------------------------

SCHEMA = {"id": "int", "region": "str", "amount": "int"}


def make_rows(n: int, start: int = 0) -> list[dict]:
    regions = ["US", "EU", "APAC", "LATAM"]
    return [{"id": start + i, "region": regions[(start + i) % 4],
             "amount": ((start + i) * 7) % 1000} for i in range(n)]


def demo_log_anatomy() -> None:
    print("Demo 1: the table IS the log — inspect the actual JSON actions")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    t.append(make_rows(6), rows_per_file=3)          # -> version 1, two files
    log0 = t._decode(store.get(t._log_path(0)))
    log1 = t._decode(store.get(t._log_path(1)))
    print("  _delta_log/...00.json:", [next(iter(a)) for a in log0])
    print("  _delta_log/...01.json:", [next(iter(a)) for a in log1])
    assert [next(iter(a)) for a in log0] == ["protocol", "metaData", "commitInfo"]
    assert [next(iter(a)) for a in log1] == ["add", "add", "commitInfo"]
    add = log1[0]["add"]
    print(f"  an add action: path={add['path']}  stats={add['stats']}")
    assert add["stats"]["numRecords"] == 3 and add["dataChange"] is True
    snap = t.snapshot()
    assert len(snap.files) == 2 and len(t.read()) == 6
    print(f"  fold(log) -> version {snap.version}, {len(snap.files)} live files, "
          f"{len(t.read())} rows")
    print("  [ok] protocol/metaData/add/remove/commitInfo — five actions, whole format")


def demo_optimistic_concurrency() -> None:
    print("\nDemo 2: two writers race on version N+1 — one wins, one reconciles")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    t.append(make_rows(4))                                     # version 1

    # Writer A and writer B both read version 1 and prepare commits.
    read_version = t.latest_version()
    a_rows, b_rows = make_rows(2, start=100), make_rows(2, start=200)
    a_actions = [t._write_data_file(a_rows, 90, 0, data_change=True)]
    b_actions = [t._write_data_file(b_rows, 91, 0, data_change=True)]
    va = t._commit("append", a_actions, read_version)          # A wins v2
    vb = t._commit("append", b_actions, read_version)          # B loses, retries
    assert (va, vb) == (2, 3), "B's put_if_absent on v2 failed; append is safe -> v3"
    ids = {r["id"] for r in t.read()}
    assert {100, 101, 200, 201} <= ids, "no lost update: both writers' rows landed"
    print(f"  A committed v{va}; B lost the v2 race, conflict-checked, committed v{vb}")

    # OPTIMIZE and DELETE race, both touching the same files -> loser must ABORT.
    read_version = t.latest_version()
    snap = t.snapshot(read_version)
    t.optimize()                                               # winner: rewrites all files
    try:
        # the delete prepared against `read_version` now conflicts by op type
        t._check_conflict("delete", frozenset(snap.files),
                          t._decode(store.get(t._log_path(read_version + 1))))
        raise AssertionError("conflict should have been detected")
    except ConcurrentDeleteError as e:
        print(f"  DELETE lost to OPTIMIZE -> {type(e).__name__} (retry unsafe: abort)")
    print("  [ok] atomic create of N+1.json is the commit point; ops reconcile by type")


def demo_time_travel_and_checkpoint() -> None:
    print("\nDemo 3: time travel = fold to V; checkpoints cap the fold cost")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    for batch in range(12):                                    # versions 1..12
        t.append(make_rows(5, start=batch * 5))
    t.delete_where("id", 0, 9)                                 # version 13
    assert len(t.read()) == 50 and len(t.read(version=12)) == 60
    assert len(t.read(version=2)) == 10, "the table AS OF v2"
    print(f"  now: {len(t.read())} rows;  AS OF v12: {len(t.read(version=12))};  "
          f"AS OF v2: {len(t.read(version=2))}")

    cold = t.snapshot().log_files_read
    t.checkpoint()
    t.append(make_rows(5, start=900))
    warm = t.snapshot().log_files_read
    print(f"  log files folded per read: before checkpoint {cold}, after {warm}")
    assert cold == 14 and warm == 3        # _last_checkpoint + checkpoint + 1 tail
    assert len(t.read()) == 55
    print("  [ok] rollback/debug/audit for free; checkpoint keeps replay O(tail)")


def demo_optimize_small_files() -> None:
    print("\nDemo 4: the small-files problem and OPTIMIZE (compaction)")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    for batch in range(20):                       # a chatty streaming writer
        t.append(make_rows(5, start=batch * 5))
    before = t.snapshot()
    assert len(before.files) == 20
    rows_before = sorted(t.read(), key=lambda r: r["id"])
    v = t.optimize()
    after = t.snapshot()
    print(f"  files: {len(before.files)} tiny -> {len(after.files)} compacted (v{v})")
    assert len(after.files) == 1
    assert sorted(t.read(), key=lambda r: r["id"]) == rows_before, "same rows exactly"
    ops = [op for _, op, _ in t.changes(0)]
    changed = [rows for _, op, rows in t.changes(0) if op == "optimize"]
    assert changed == [[]], "dataChange=false: the stream must NOT replay compaction"
    assert ops.count("append") == 20
    print("  change feed sees 20 appends and an EMPTY optimize (dataChange=false)")
    print("  [ok] compaction rearranges bytes, not data — readers/streams undisturbed")


def demo_zorder_data_skipping() -> None:
    print("\nDemo 5: Z-ORDER — one layout that prunes on BOTH columns")
    # 4096 points covering the full 64x64 (x, y) grid.
    grid = [{"x": i % 64, "y": i // 64} for i in range(4096)]
    schema = {"x": "int", "y": "int"}

    def build(sort_key):
        store = ObjectStore()
        t = DeltaTable.create(store, "pts", schema)
        t.append(sorted(grid, key=sort_key), rows_per_file=256)   # 16 files
        return t

    linear = build(lambda r: (r["x"], r["y"]))                # ORDER BY x
    zorder = build(lambda r: interleave_bits(r["x"], r["y"]))  # Z-ORDER (x, y)

    for t, name in ((linear, "linear sort by x"), (zorder, "z-order (x,y)  ")):
        rx = files_read_for_range(t.snapshot(), "x", 0, 7)
        ry = files_read_for_range(t.snapshot(), "y", 0, 7)
        print(f"  {name}: x in [0,7] -> read {rx[0]:>2}/16 files;  "
              f"y in [0,7] -> read {ry[0]:>2}/16 files")

    lx = files_read_for_range(linear.snapshot(), "x", 0, 7)
    ly = files_read_for_range(linear.snapshot(), "y", 0, 7)
    zx = files_read_for_range(zorder.snapshot(), "x", 0, 7)
    zy = files_read_for_range(zorder.snapshot(), "y", 0, 7)
    assert lx[1] >= 12, "linear layout is great for its own sort column..."
    assert ly[1] == 0, "...and prunes NOTHING on the other column"
    assert zx[1] >= 8 and zy[1] >= 8, "z-order prunes files on BOTH columns"
    # correctness: pruning must never change results
    hits = [r for r in zorder.read() if 0 <= r["y"] <= 7]
    assert len(hits) == sum(1 for p in grid if p["y"] <= 7)
    print("  [ok] interleaved bits -> files cover (x,y) TILES -> min/max prune both dims")


def demo_schema_enforcement_and_evolution() -> None:
    print("\nDemo 6: schema is data — enforced on write, evolved through the log")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    t.append(make_rows(4))
    try:
        t.append([{"id": 99, "region": "EU", "amount": 5, "coupon": "OOPS"}])
        raise AssertionError("extra column must be rejected")
    except SchemaEnforcementError as e:
        print(f"  rejected write: {e}")
    try:
        t.append([{"id": "not-an-int", "region": "EU", "amount": 5}])
        raise AssertionError("type mismatch must be rejected")
    except SchemaEnforcementError:
        print("  rejected write: id='not-an-int' is not int")

    t.evolve_schema("coupon", "str")                          # additive, via metaData
    t.append([{"id": 99, "region": "EU", "amount": 5, "coupon": "SAVE10"}])
    rows = {r["id"]: r for r in t.read()}
    assert rows[99]["coupon"] == "SAVE10"
    assert rows[0]["coupon"] is None, "old files never rewritten; readers null-fill"
    print("  after evolve_schema: new rows carry 'coupon'; old rows read as null")
    print("  [ok] enforcement stops swamp data; evolution is one metaData action")


def demo_change_feed() -> None:
    print("\nDemo 7: incremental reads — the log doubles as a change feed")
    store = ObjectStore()
    t = DeltaTable.create(store, "sales", SCHEMA)
    t.append(make_rows(3))                                     # v1
    consumed_through = t.latest_version()                      # stream is caught up
    t.append(make_rows(3, start=10))                           # v2
    t.optimize()                                               # v3 (no data change)
    t.append(make_rows(2, start=20))                           # v4
    increments = t.changes(consumed_through)
    got = [(v, op, [r["id"] for r in rows]) for v, op, rows in increments]
    print(f"  stream at v{consumed_through} pulls: {got}")
    assert got == [(2, "append", [10, 11, 12]),
                   (3, "optimize", []),
                   (4, "append", [20, 21])]
    print("  [ok] a reader checkpoints a VERSION and consumes exactly-once increments")


def main() -> None:
    demo_log_anatomy()
    demo_optimistic_concurrency()
    demo_time_travel_and_checkpoint()
    demo_optimize_small_files()
    demo_zorder_data_skipping()
    demo_schema_enforcement_and_evolution()
    demo_change_feed()
    print("\nAll demos passed (mini-Delta: log, OCC, time travel, OPTIMIZE, Z-order, "
          "schema, change feed).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW REAL DELTA DIFFERS
# =============================================================================
# - Data files are PARQUET (Day 31), stats live as a JSON string inside the add
#   action and are collected on the first 32 columns by default; checkpoints
#   are Parquet too (plus multi-part and v2 sidecar forms).
# - Conflict detection is finer than our op-type matrix: it re-runs the loser's
#   predicate against the winner's added/removed FILES (partition- and
#   stats-aware), so two DELETEs on disjoint partitions both succeed.
# - Deletion vectors (Delta 3.x): a DELETE can mark rows dead in a bitmap
#   sidecar instead of rewriting files — merge-on-read arriving in Delta,
#   narrowing the gap with Hudi's design (Day 36).
# - The change feed (CDF) materializes row-level pre/post images under
#   _change_data/ for updates/merges; our adds-only feed is the append case.
# - Z-ordering: real OPTIMIZE ZORDER BY uses range-partitioned interleaving on
#   column RANKS (and newer 'liquid clustering' replaces it with incremental
#   Hilbert-curve clustering); our rank-free bit interleave is the same idea.
# - S3 note from the docstring is real: check "S3 conditional writes" /
#   multi-cluster LogStore if asked how Delta commits safely on S3.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A Delta table = immutable data files + _delta_log. The state at version V
#   is a FOLD of JSON actions (protocol, metaData, add, remove, commitInfo)
#   from the latest checkpoint through V. Nothing is ever edited in place.
# - COMMIT = atomically creating _delta_log/N+1.json (put-if-absent). Losers
#   reconcile BY OPERATION TYPE: blind appends retry safely; ops whose read
#   set was invalidated (ConcurrentDelete/ConcurrentAppend) abort loudly.
#   That's ACID on an object store with zero locks.
# - TIME TRAVEL falls out: fold to an older V. CHECKPOINTS (every ~10 commits)
#   keep the fold O(tail), not O(history).
# - add.stats (numRecords/min/max per column) power DATA SKIPPING; Z-ORDER
#   interleaves bits of multiple columns so contiguous files cover tiles of
#   the value space and min/max prunes on EVERY z-ordered column.
# - OPTIMIZE rewrites many small files into few big ones with dataChange=false
#   — same rows, so concurrent readers and the change feed ignore it. The
#   small-files problem is the #1 lakehouse operational incident.
# - Schema ENFORCEMENT rejects nonconforming writes; EVOLUTION is a new
#   metaData action — old files are never rewritten, readers null-fill.
# - The log is also an ordered CHANGE FEED: streamers checkpoint a version and
#   read increments exactly once.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Armbrust et al., "Delta Lake: High-Performance ACID Table Storage over
#   Cloud Object Stores" (2020, VLDB) — the paper: log-structured commits,
#   optimistic concurrency on object stores, checkpoints, data skipping —
#   https://www.vldb.org/pvldb/vol13/p3411-armbrust.pdf
# - Delta Lake PROTOCOL.md — the on-disk spec: the exact JSON actions
#   (protocol/metaData/add/remove/commitInfo), checkpoint & _last_checkpoint —
#   https://github.com/delta-io/delta/blob/master/PROTOCOL.md
# - Databricks — "Diving Into Delta Lake: Unpacking The Transaction Log" — the
#   fold-the-log mental model, put-if-absent commits, time travel, walked slow
#   https://www.databricks.com/blog/2019/08/21/diving-into-delta-lake-unpacking-the-transaction-log.html
# =============================================================================
