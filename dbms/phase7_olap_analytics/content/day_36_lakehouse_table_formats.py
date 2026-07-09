"""
=============================================================================
Day 36 — Lakehouse & Table Formats: Iceberg, Delta, Hudi — ACID on a Data Lake
=============================================================================

Probed at: Netflix (built Iceberg), Databricks (built Delta), Uber (built Hudi),
Apple/AWS (Iceberg at scale), and every modern data-platform loop. This is the
capstone concept of the phase: it takes the cheap object storage of a data LAKE
and bolts on the guarantees of a data WAREHOUSE — ACID, snapshot isolation, time
travel, safe schema evolution — via a METADATA LAYER over the Parquet files. That
combination is the "lakehouse."

A table format is NOT a file format. Parquet/ORC are file formats; a table format
(Iceberg/Delta/Hudi) is a METADATA LAYER that turns "a directory of Parquet files"
into a table with atomic commits, snapshot isolation, schema evolution and time
travel. The one thing a practitioner says that a reader doesn't: the entire ACID
story reduces to a POINTER SWAP. A commit writes new data files and new metadata
listing the new file set, then ATOMICALLY swaps the current-pointer — a
`_delta_log/N.json` in Delta, a metadata-file pointer in the Iceberg catalog. A
reader resolves the pointer ONCE and sees a consistent snapshot for the whole
query. Everything else — isolation, time travel, rollback — falls out of "keep the
old files and old pointers around". And the recurring operational headache is the
mirror image of that elegance: frequent commits produce a swarm of SMALL FILES and
a bloated metadata log, and planning slows to a crawl until you compact and
checkpoint.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No S3, no Spark, no network. We
model the state machine being examined:
  1. A table = a LOG OF SNAPSHOTS; each snapshot names the set of data files that
     make up the table at that version. A COMMIT atomically appends a snapshot.
  2. SNAPSHOT ISOLATION: readers pin a snapshot; a concurrent writer's in-flight
     files are invisible until its commit lands.
  3. OPTIMISTIC CONCURRENCY: two writers race; the one whose base snapshot moved
     must retry — that's how you get ACID with no lock on object storage.
  4. TIME TRAVEL and SCHEMA EVOLUTION BY COLUMN ID.
We deliberately omit the real manifest tree, Parquet encoding, and the catalog's
compare-and-swap machinery.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
THE MECHANISM, END TO END. The table's current state is named by a single
CURRENT-POINTER held in a catalog or the storage layer. A commit does three
things in order: (1) write new immutable data files (Parquet) to object storage;
(2) write new METADATA that lists the full file set for the new version; (3)
ATOMICALLY swap the current-pointer from version N to N+1. Step 3 is the only step
that must be atomic, and it is a single tiny operation, which is what makes ACID
achievable on object storage.

WRITE PATH (Delta): append `add`/`remove` actions describing files, write them as
`_delta_log/<N>.json`, and the commit succeeds iff `<N>.json` did not already
exist (create-if-absent is the atomic primitive). Every ~10 commits Delta writes a
Parquet CHECKPOINT that folds the log into one file so readers don't replay the
whole JSON history. READ PATH (Delta): find the latest checkpoint, then replay only
the JSON commits after it to reconstruct the current file set; resolve that set
once and scan.

WRITE PATH (Iceberg): the metadata is a TREE — a metadata file points to a
MANIFEST LIST, which points to MANIFESTS, which list DATA FILES (each with column
stats). A commit writes new manifests + a new metadata file, then the CATALOG
swaps its pointer to the new metadata file via a compare-and-swap. HIDDEN
PARTITIONING stores the partition transform (e.g. `day(ts)`) in metadata, so users
never write `dt=` predicates and partitioning can EVOLVE without rewriting old
data.

WRITE PATH (Hudi): built for UPSERTS. Record-level indexes map keys to file
groups; a write either rewrites the file (copy-on-write) or appends a delta log
(merge-on-read). A timeline of "instants" orders commits/compactions.

-----------------------------------------------------------------------------
1a. THE THREE FORMATS, ON THE AXES THAT MATTER
-----------------------------------------------------------------------------
  DELTA (Databricks -> Linux Foundation): transaction log = an ORDERED sequence of
      JSON commit actions in `_delta_log/`, plus periodic Parquet CHECKPOINTS.
      Tightest Spark/Databricks integration; MERGE/upsert, time travel (VERSION AS
      OF), OPTIMIZE/Z-ORDER clustering.
  ICEBERG (Netflix -> Apache): metadata TREE (metadata file -> manifest list ->
      manifests -> data files). HIDDEN PARTITIONING (no partition predicate needed)
      and PARTITION EVOLUTION. Engine-agnostic — Spark/Trino/Flink/Snowflake all
      read it. The current momentum leader.
  HUDI (Uber -> Apache): built for UPSERTS and INCREMENTAL/CDC pulls. COPY-ON-WRITE
      vs MERGE-ON-READ table types, record-level indexes for fast upserts, a
      timeline of instants.

-----------------------------------------------------------------------------
1b. COPY-ON-WRITE vs MERGE-ON-READ — the central trade (a guaranteed question)
-----------------------------------------------------------------------------
This is the single trade you are most likely to be asked to reason about:
  COPY-ON-WRITE (CoW): an update REWRITES the whole data file(s) containing the
      touched rows. WRITES ARE SLOW (rewrite a big file to change one row), READS
      ARE FAST (no merge — the file is already current). Pick it for read-heavy
      tables updated in bulk/infrequently.
  MERGE-ON-READ (MoR): an update writes a small DELETE VECTOR / delta log ALONGSIDE
      the base file and merges at READ time; a background COMPACTION later folds
      deltas into the base. WRITES ARE FAST/low-latency, READS ARE SLOWER (pay the
      merge) until compaction runs. Pick it for write/CDC-heavy tables.
The decision rule is the write-vs-read ratio: high write rate + tolerable read
latency -> MoR; read-dominated -> CoW. See demo_copy_on_write_vs_merge_on_read_cost.

-----------------------------------------------------------------------------
1c. CONCURRENCY — optimistic, and why S3 needed a lock table
-----------------------------------------------------------------------------
All three use OPTIMISTIC concurrency. Each writer reads a BASE snapshot, writes its
files, then attempts to commit at version N+1. If two writers race, one wins the
pointer swap; the loser must CHECK WHETHER ITS READ SET ACTUALLY CONFLICTS
(Iceberg/Delta compare the files/partitions each touched) and, if the writes are
disjoint, RETRY against the new base rather than fail. The atomic swap needs the
catalog/store to provide a COMPARE-AND-SWAP or mutual-exclusion primitive. This is
exactly why plain S3 — which historically had no atomic rename and only eventual
consistency — needed an external metastore/lock: a DynamoDB lock table for Delta on
S3, or Iceberg's catalog CAS. (S3 now offers strong read-after-write and
conditional writes, which finally give the primitive natively.)

-----------------------------------------------------------------------------
THE PROBLEM WITH HIVE-STYLE PARTITIONING (Day 32 recap)
-----------------------------------------------------------------------------
A Hive table IS a set of directories; "the table" is "whatever files are in those
dirs right now". That has ugly gaps:
  - NO ATOMICITY: a job writing 100 files that dies at file 60 leaves the table
    half-updated; readers see a torn write.
  - NO ISOLATION: a reader listing the dir mid-write sees partial data.
  - SLOW METADATA: listing millions of partitions/files on S3 is painfully slow.
  - UNSAFE SCHEMA CHANGES: rename a column and old files silently mismatch.
  - NO TIME TRAVEL, no rollback, no reliable deletes/upserts.

-----------------------------------------------------------------------------
THE FIX: a metadata layer that tracks FILES, not directories
-----------------------------------------------------------------------------
Instead of "the table = the directory", the table = a METADATA POINTER to a
SNAPSHOT that explicitly lists the data files (plus per-file stats for pruning).
Writing = create new data files, then ATOMICALLY swap the pointer to a new
snapshot that includes them. Because the swap is a single atomic operation:
  - a failed write leaves the OLD snapshot intact (atomicity),
  - readers on the old snapshot never see in-flight files (isolation),
  - you can point at ANY past snapshot (time travel / rollback),
  - schema is versioned in the metadata (safe evolution).

-----------------------------------------------------------------------------
THE THREE FORMATS (know who made each and its angle)
-----------------------------------------------------------------------------
  ICEBERG (Netflix, now Apache): engine-agnostic (Spark/Trino/Flink/Snowflake all
      read it), HIDDEN PARTITIONING (partition transforms live in metadata, so
      queries don't need a partition predicate and you can EVOLVE partitioning),
      manifest-file metadata tree for fast pruning. The current momentum leader.
  DELTA LAKE (Databricks, now Linux Foundation): a transaction log (`_delta_log/`)
      of JSON commit actions + Parquet checkpoints; tightest Spark/Databricks
      integration; MERGE/upsert, time travel, OPTIMIZE/Z-ORDER clustering.
  HUDI (Uber, Apache): built for UPSERTS and INCREMENTAL pulls (CDC into the
      lake). Two table types: COPY-ON-WRITE (rewrite files on update — read-fast)
      vs MERGE-ON-READ (write deltas, merge at read — write-fast). Record-level
      indexes for fast upserts.

-----------------------------------------------------------------------------
THE FORMATS SIDE BY SIDE (accurate, non-partisan — all three converge)
-----------------------------------------------------------------------------
  Aspect      | Delta Lake   | Apache Iceberg   | Apache Hudi
  ------------+--------------+------------------+--------------
  Metadata    | JSON txn log | metadata tree    | timeline of
  approach    | + Parquet    | of manifest      | commits +
              | checkpoints  | list files       | file groups
  Concurrency | optimistic   | optimistic       | optimistic;
  control     | (log commit) | (swap ptr)       | MVCC + locks
  Schema      | add/rename/  | safe, by         | add/evolve;
  evolution   | drop cols    | column ID        | supported
  Best-fit    | Spark-heavy, | engine-agnostic, | upserts, CDC,
  workload    | batch+stream | large tables     | incremental
  Primary     | Databricks   | Netflix          | Uber
  sponsor     | (now LF)     | (now Apache)     | (now Apache)

  (LF = Linux Foundation. All three now offer ACID, time travel, and schema
  evolution; the ANGLE each historically optimized for is what differs, and
  the feature gaps between them keep narrowing release over release.)

-----------------------------------------------------------------------------
COPY-ON-WRITE vs MERGE-ON-READ (the Hudi/Iceberg update tradeoff)
-----------------------------------------------------------------------------
  COPY-ON-WRITE: an update REWRITES the affected data files. Reads are fast (no
      merge), writes are expensive. Good for read-heavy tables.
  MERGE-ON-READ: an update writes a small DELETE/delta file; reads MERGE base +
      deltas on the fly (and a background compaction folds them in). Writes are
      cheap/low-latency, reads pay a merge cost until compaction. Good for
      write/CDC-heavy tables.

-----------------------------------------------------------------------------
1d. THE NAMED PATHOLOGY — the small-files problem plus metadata bloat
-----------------------------------------------------------------------------
The tell of experience with these systems. Streaming or frequent commits produce
MANY SMALL DATA FILES (a few KB each) and THOUSANDS OF LOG ENTRIES/metadata files.
Two things then degrade: query PLANNING slows (the engine must list and read a huge
metadata log/manifest set before it can even start scanning), and scans THRASH
(opening thousands of tiny files has enormous per-file overhead relative to the
bytes read). The cure is three maintenance operations:
  - OPTIMIZE / compaction: rewrite many small files into few large ones (Delta
    `OPTIMIZE`, Iceberg `rewrite_data_files`, Hudi compaction).
  - CHECKPOINTING: fold the commit log into a checkpoint so readers replay a short
    tail, not the whole history (Delta Parquet checkpoints every ~10 commits).
  - VACUUM / expire-snapshots: delete data files no live snapshot references, to
    reclaim storage held by old versions.
THE TRAP: `VACUUM` with too SHORT a retention BREAKS TIME TRAVEL — it physically
deletes files that older snapshots (and long-running readers) still need, so a
query-as-of-an-old-version, or an in-flight reader pinned to a now-expired
snapshot, fails with a missing-file error. Retention must exceed your longest
time-travel window AND your longest-running query. See demo_vacuum_breaks_time_travel.

SECOND PATHOLOGY — concurrent-writer commit storms. Because concurrency is
optimistic, many writers hammering ONE table livelock: each reads a base, writes,
loses the pointer swap, re-reads, retries, and the retry rate climbs with writer
count. The fix is to PARTITION WRITE OWNERSHIP (one writer per partition, or a
queue) so commits don't contend. Iceberg/Delta's partition-level conflict checks
help — disjoint writers don't falsely conflict — but they don't remove contention
on a genuinely hot table.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
  - You have a data LAKE (cheap object storage, open Parquet) and need WAREHOUSE
    guarantees: atomic multi-file commits, snapshot isolation, time travel,
    rollback, and safe schema/partition evolution.
  - Batch + streaming pipelines writing to the same table (exactly-once via atomic
    commits; readers never see torn writes).
  - CDC / upserts / GDPR deletes into the lake (Hudi, or Delta/Iceberg MERGE with
    MoR delete files).
  - Multi-engine access: many query engines reading one open table without copying
    it into a proprietary warehouse (Iceberg's engine-agnostic angle).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
  - AS AN OLTP TABLE: per-row updates are file rewrites (CoW) or read-time merges
    (MoR); either way it is orders of magnitude slower than a row store. Use
    Postgres/DynamoDB for transactional point writes.
  - FOR SUB-SECOND SERVING at high QPS: reach for real-time OLAP (Day 35, Pinot/
    Druid/ClickHouse); a lakehouse plans over metadata and scans object storage,
    which is seconds, not milliseconds.
  - WHEN A SINGLE WRITER + PLAIN PARQUET IS ENOUGH: if one job writes the table and
    nobody needs isolation/time travel, the metadata layer is pure overhead — don't
    add Iceberg for a nightly single-writer dump.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
  - FILE COUNT and AVERAGE FILE SIZE per partition — the LEADING INDICATOR of the
    small-files problem; average file size trending below ~100MB is the warning
    that planning/scan cost is about to climb.
  - NUMBER OF COMMITS / LOG ENTRIES SINCE THE LAST CHECKPOINT (Delta) — if
    checkpointing stalls, log replay time grows on every read.
  - COMMIT CONFLICT / RETRY RATE — a rising retry rate is the commit-storm signal;
    left unattended it becomes a livelock. THIS is the 3am page on a hot table.
  - SNAPSHOT COUNT and STORAGE HELD BY EXPIRED SNAPSHOTS — the lagging cost signal;
    tells you when to expire-snapshots/VACUUM (and warns you not to over-trim).
  - PLANNING TIME (time from query submit to first byte scanned) — the
    user-visible symptom that ties all of the above together.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: How do you get ACID on S3 when it has no atomic rename?
A: A POINTER SWAP plus a compare-and-swap in the catalog/store. A commit writes
   new files + new metadata listing them, then atomically flips the current-pointer
   (create-if-absent on `_delta_log/N.json`, or a catalog CAS in Iceberg).
   Historically S3's missing atomic rename forced an external lock (a DynamoDB lock
   table); S3 conditional writes now provide the primitive natively.

Q: (MISCONCEPTION) "Time travel is basically free."
A: No. Time travel is just RETAINED FILES — every old snapshot's data files still
   sit in storage costing money. VACUUM/expire-snapshots reclaims them, and the
   moment it does, that history is GONE: you trade storage for the ability to query
   the past. There is no free lunch, only a retention knob.

Q: Copy-on-write vs merge-on-read — how do you choose?
A: By the write-vs-read ratio. CoW rewrites whole files on update: slow writes,
   fast reads — read-heavy tables. MoR appends delta/delete files and merges at
   read: fast writes, slower reads until compaction — write/CDC-heavy tables.

Q: Two jobs commit to the same table at once — what happens?
A: Optimistic concurrency: one wins the pointer swap; the other checks whether its
   read set actually conflicts (partition/file level) and retries against the new
   base if the writes were disjoint, or fails if they truly overlap. Many writers
   on one hot table livelock — partition write ownership.

Q: My table has millions of tiny files and queries got slow — why, and what do you
   do?
A: The small-files problem: frequent commits create many small files + a bloated
   metadata log, so planning and scans thrash. Run OPTIMIZE/compaction, ensure
   checkpointing is keeping up, and expire old snapshots — but keep VACUUM retention
   longer than your time-travel and long-query windows.

Q: (WHEN NOT TO PICK THIS) When is a table format the wrong tool?
A: As an OLTP store (per-row writes are file rewrites/merges), for sub-second
   high-QPS serving (use real-time OLAP), and when a single writer + plain Parquet
   already meets the need — then the metadata layer is just overhead.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code below models the log-of-snapshots table (TableFormat) with atomic commit,
snapshot isolation, optimistic-concurrency conflict, rollback, and schema evolution
by column id; copy-on-write vs merge-on-read updates; VACUUM that expires snapshots
and thereby breaks time travel; and a checkpoint that shortens log replay. It omits
the real manifest tree, Parquet encoding, partition-level conflict granularity, and
the catalog's compare-and-swap machinery — we model the DECISIONS, not the bytes.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# The table format: a log of snapshots, each listing its data files.
# =============================================================================

@dataclass
class Snapshot:
    snapshot_id: int
    data_files: frozenset      # the exact set of files that ARE the table here
    schema_version: int
    parent_id: int | None


class TableFormat:
    """An Iceberg/Delta/Hudi-style table: metadata is a LOG of snapshots. The
    'current' pointer names the live snapshot. Commits append atomically with
    OPTIMISTIC concurrency (commit fails if the base snapshot has moved)."""

    def __init__(self):
        self._snapshots: list[Snapshot] = [
            Snapshot(0, frozenset(), schema_version=0, parent_id=None)
        ]
        self._current_id = 0
        self._schemas = {0: {0: "id", 1: "amount"}}   # schema_version -> {col_id: name}
        self._next_schema_version = 1
        self._expired: set[int] = set()   # snapshots VACUUM has reclaimed files for
        self._checkpoint_at = 0           # last log offset folded into a checkpoint

    # -- reads ---------------------------------------------------------------

    def current_snapshot(self) -> Snapshot:
        return self._snapshots[self._current_id]

    def files_at(self, snapshot_id: int) -> frozenset:
        """TIME TRAVEL: the files that made up the table at ANY past snapshot.

        After VACUUM has expired a snapshot, its unique data files are physically
        gone, so time-travelling to it must FAIL rather than return files that no
        longer exist. Un-vacuumed snapshots are unaffected (backward compatible)."""
        if snapshot_id in self._expired:
            raise SnapshotExpired(
                f"snapshot v{snapshot_id} was VACUUMed; its files are reclaimed — "
                f"time travel to it is no longer possible")
        return self._snapshots[snapshot_id].data_files

    # -- writes (optimistic concurrency) ------------------------------------

    def commit_append(self, base_snapshot_id: int,
                      new_files: set) -> int:
        """Append new data files as a new snapshot, IF the table is still at the
        base the writer read. If someone else committed first, the base moved and
        this commit is REJECTED — the writer must re-read and retry. That check is
        exactly how ACID is achieved on storage with no locks."""
        if base_snapshot_id != self._current_id:
            raise ConflictError(
                f"commit conflict: base={base_snapshot_id} but current="
                f"{self._current_id}; re-read and retry")
        base = self._snapshots[base_snapshot_id]
        new_id = len(self._snapshots)
        snap = Snapshot(new_id, base.data_files | frozenset(new_files),
                        base.schema_version, parent_id=base_snapshot_id)
        self._snapshots.append(snap)
        self._current_id = new_id          # the ATOMIC pointer swap
        return new_id

    def rollback_to(self, snapshot_id: int) -> None:
        """Roll the live pointer back to an earlier snapshot (undo a bad write)."""
        self._current_id = snapshot_id

    # -- schema evolution by COLUMN ID --------------------------------------

    def evolve_schema_rename(self, col_id: int, new_name: str) -> int:
        """Rename a column by its stable COLUMN ID. Old data files reference the
        ID, not the name, so the rename can't silently mismatch data (the Hive
        failure mode). Returns the new schema version."""
        base = dict(self._schemas[self.current_snapshot().schema_version])
        base[col_id] = new_name
        v = self._next_schema_version
        self._schemas[v] = base
        self._next_schema_version += 1
        # bump the current snapshot's schema pointer (new snapshot in reality)
        cur = self.current_snapshot()
        self._snapshots[cur.snapshot_id] = Snapshot(
            cur.snapshot_id, cur.data_files, v, cur.parent_id)
        return v

    def schema(self, schema_version: int) -> dict:
        return self._schemas[schema_version]

    # -- maintenance: vacuum + checkpoint -----------------------------------

    def vacuum(self, retain_last: int) -> list[int]:
        """VACUUM / expire-snapshots. Keep the current snapshot plus the most
        recent `retain_last` others; EXPIRE the rest (their unique files are
        reclaimed). Returns the expired snapshot ids. Expiring too aggressively is
        what BREAKS time travel — see files_at and demo_vacuum_breaks_time_travel."""
        keep = set(range(max(0, self._current_id - retain_last + 1),
                         self._current_id + 1))
        keep.add(self._current_id)
        expired = []
        for snap in self._snapshots:
            if snap.snapshot_id not in keep:
                self._expired.add(snap.snapshot_id)
                expired.append(snap.snapshot_id)
        return expired

    def log_length(self) -> int:
        """Number of commits appended so far (Delta: entries in `_delta_log/`)."""
        return self._current_id

    def checkpoint(self) -> None:
        """Fold the commit log up to the current version into a CHECKPOINT, so a
        reader replays only commits AFTER it (Delta's Parquet checkpoints)."""
        self._checkpoint_at = self._current_id

    def log_replay_cost(self) -> int:
        """Commits a reader must replay = those after the last checkpoint. This is
        why checkpointing matters: without it, replay cost grows with every commit."""
        return self._current_id - self._checkpoint_at


class ConflictError(Exception):
    """Raised when an optimistic commit loses the race."""


class SnapshotExpired(Exception):
    """Raised when time-travelling to a snapshot VACUUM has already reclaimed."""


# =============================================================================
# Copy-on-write vs merge-on-read: two ways to apply an update.
# =============================================================================

def copy_on_write_update(files: dict, file_id: str, updates: dict) -> dict:
    """Rewrite the whole file with updates applied. Read-fast, write-expensive."""
    new = dict(files)
    rewritten = dict(new[file_id])
    rewritten.update(updates)
    new[file_id] = rewritten          # a brand-new file replaces the old
    return new


def merge_on_read_update(base: dict, delta_log: list, file_id: str,
                         updates: dict) -> list:
    """Append a small DELTA instead of rewriting. Write-cheap; reads must merge."""
    return delta_log + [(file_id, updates)]


def read_merge_on_read(base: dict, delta_log: list, file_id: str) -> dict:
    """A read reconstructs the row: base file + all deltas applied in order."""
    row = dict(base[file_id])
    for fid, upd in delta_log:
        if fid == file_id:
            row.update(upd)
    return row


# --- Demos ------------------------------------------------------------------

def demo_atomic_commit_and_isolation() -> None:
    print("Demo 1: snapshot isolation — a reader doesn't see an in-flight writer")
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})            # table now has f1
    reader_pinned = t.current_snapshot().snapshot_id   # reader pins v1
    # A writer prepares f2 and commits a NEW snapshot v2.
    v2 = t.commit_append(v1, {"f2.parquet"})
    # The pinned reader still sees ONLY f1 (its snapshot is immutable).
    assert t.files_at(reader_pinned) == frozenset({"f1.parquet"})
    assert t.current_snapshot().data_files == frozenset({"f1.parquet", "f2.parquet"})
    print(f"  reader pinned to v{reader_pinned} sees {set(t.files_at(reader_pinned))}")
    print(f"  live table at v{v2} sees {set(t.current_snapshot().data_files)}")
    print("  [ok] the commit is an ATOMIC pointer swap — no torn reads")


def demo_optimistic_concurrency() -> None:
    print("\nDemo 2: optimistic concurrency — two writers race, one retries")
    t = TableFormat()
    base = t.current_snapshot().snapshot_id            # both writers read base=0
    # Writer A commits first and wins.
    a = t.commit_append(base, {"a.parquet"})
    print(f"  writer A committed -> v{a}")
    # Writer B tries to commit against the STALE base -> conflict.
    try:
        t.commit_append(base, {"b.parquet"})
        raise AssertionError("B should have conflicted")
    except ConflictError as e:
        print(f"  writer B (stale base) -> {e}")
    # B re-reads the new base and retries -> succeeds.
    b = t.commit_append(t.current_snapshot().snapshot_id, {"b.parquet"})
    assert t.current_snapshot().data_files == frozenset({"a.parquet", "b.parquet"})
    print(f"  writer B retried against v{a} -> v{b}; table has both files")
    print("  [ok] no locks on S3 — atomic pointer swap + retry gives serializable commits")


def demo_time_travel_and_rollback() -> None:
    print("\nDemo 3: time travel and rollback")
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})
    v2 = t.commit_append(v1, {"bad.parquet"})          # oops, a bad write
    print(f"  as of v{v1}: {set(t.files_at(v1))}")
    print(f"  as of v{v2}: {set(t.files_at(v2))}")
    assert "bad.parquet" in t.files_at(v2)
    # Roll the live table back to v1 — the bad write is undone (metadata only).
    t.rollback_to(v1)
    assert t.current_snapshot().data_files == frozenset({"f1.parquet"})
    print(f"  rollback_to(v{v1}) -> live table {set(t.current_snapshot().data_files)}")
    print("  [ok] query-as-of and rollback fall out of keeping every snapshot")


def demo_schema_evolution() -> None:
    print("\nDemo 4: safe schema evolution by COLUMN ID (not name)")
    t = TableFormat()
    t.commit_append(0, {"f1.parquet"})
    before = t.schema(t.current_snapshot().schema_version)
    print(f"  schema before: {before}")
    # Rename column id=1 from 'amount' to 'revenue'. Old files reference id=1, so
    # they still read correctly — no silent mismatch like Hive's name-based rename.
    v = t.evolve_schema_rename(col_id=1, new_name="revenue")
    after = t.schema(v)
    print(f"  schema after rename (col_id=1 -> 'revenue'): {after}")
    assert after[1] == "revenue" and after[0] == "id"
    print("  [ok] stable column IDs make rename/drop/reorder safe across old files")


def demo_cow_vs_mor() -> None:
    print("\nDemo 5: copy-on-write vs merge-on-read (Hudi's update tradeoff)")
    files = {"f1": {"id": 1, "amount": 10.0}}
    # COW: rewrite the file (read-fast).
    cow = copy_on_write_update(files, "f1", {"amount": 99.0})
    assert cow["f1"]["amount"] == 99.0 and files["f1"]["amount"] == 10.0
    print(f"  COW update -> rewrote file: {cow['f1']} (base untouched: {files['f1']})")
    # MOR: append a delta (write-fast), merge at read.
    delta = merge_on_read_update(files, [], "f1", {"amount": 99.0})
    merged = read_merge_on_read(files, delta, "f1")
    assert merged["amount"] == 99.0 and len(delta) == 1
    print(f"  MOR update -> wrote 1 delta; read merges base+delta -> {merged}")
    print("  [ok] COW = read-fast/write-heavy; MOR = write-fast/read-merges")


def demo_copy_on_write_vs_merge_on_read_cost() -> None:
    print("\nDemo 6: copy-on-write vs merge-on-read — the write/read cost trade")
    file_rows = 1000                       # rows in the data file we update
    n_updates = 50
    # CoW: each update rewrites the WHOLE file -> write cost scales with file size.
    cow_write_cost = n_updates * file_rows
    cow_read_cost = file_rows              # read is just the current file, no merge
    # MoR: each update appends ONE small delta -> cheap writes; read merges them.
    mor_write_cost = n_updates * 1
    mor_read_cost = file_rows + n_updates  # base + all uncompacted deltas
    assert mor_write_cost < cow_write_cost      # MoR wins on writes
    assert cow_read_cost < mor_read_cost        # CoW wins on reads
    print(f"  {n_updates} updates to a {file_rows}-row file:")
    print(f"    CoW  write={cow_write_cost:,} (rewrite file each time)  read={cow_read_cost:,}")
    print(f"    MoR  write={mor_write_cost:,} (one delta each)          read={mor_read_cost:,}")
    # After compaction, MoR's read cost drops back to base size.
    mor_read_after_compaction = file_rows
    assert mor_read_after_compaction == cow_read_cost
    print("  [ok] CoW = slow writes/fast reads; MoR = fast writes/slow reads until compaction")


def demo_concurrent_commit_one_wins_other_retries() -> None:
    print("\nDemo 7: two concurrent commits — one wins the swap, the other retries")
    t = TableFormat()
    base = t.current_snapshot().snapshot_id       # both writers read the same base
    winner = t.commit_append(base, {"writerA.parquet"})   # A wins the pointer swap
    print(f"  writer A won the swap -> v{winner}")
    # B committed against the now-stale base -> optimistic conflict.
    try:
        t.commit_append(base, {"writerB.parquet"})
        raise AssertionError("B should have conflicted on the stale base")
    except ConflictError as e:
        print(f"  writer B (stale base v{base}) -> conflict: retrying")
        assert "retry" in str(e)
    # B re-reads the new base and retries; its write was disjoint, so it lands.
    retried = t.commit_append(t.current_snapshot().snapshot_id, {"writerB.parquet"})
    assert t.current_snapshot().data_files == frozenset(
        {"writerA.parquet", "writerB.parquet"})
    print(f"  writer B retried against v{winner} -> v{retried}; both files present")
    print("  [ok] optimistic concurrency: atomic swap picks a winner, loser retries")


def demo_vacuum_breaks_time_travel() -> None:
    print("\nDemo 8: VACUUM with too-short retention BREAKS time travel")
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})
    v2 = t.commit_append(v1, {"f2.parquet"})
    v3 = t.commit_append(v2, {"f3.parquet"})
    # Before vacuum, time travel to the oldest version works.
    assert t.files_at(v1) == frozenset({"f1.parquet"})
    print(f"  before VACUUM: time travel to v{v1} -> {set(t.files_at(v1))}")
    # VACUUM keeping only the last snapshot expires v0..v2; their files are gone.
    expired = t.vacuum(retain_last=1)
    print(f"  VACUUM retain_last=1 expired snapshots {expired}")
    # The live table is fine, but querying an expired snapshot now FAILS.
    assert t.current_snapshot().data_files == frozenset(
        {"f1.parquet", "f2.parquet", "f3.parquet"})
    try:
        t.files_at(v1)
        raise AssertionError("time travel to an expired snapshot must fail")
    except SnapshotExpired as e:
        print(f"  time travel to v{v1} -> {type(e).__name__}: files reclaimed")
    print("  [ok] time travel is retained files; VACUUM reclaims them and destroys history")


def demo_checkpoint_shortens_log_replay() -> None:
    print("\nDemo 9: a checkpoint shortens log replay (Delta's Parquet checkpoints)")
    t = TableFormat()
    prev = 0
    for i in range(10):
        prev = t.commit_append(prev, {f"f{i}.parquet"})
    # A reader with no checkpoint must replay every commit in the log.
    assert t.log_replay_cost() == t.log_length() == 10
    print(f"  {t.log_length()} commits, no checkpoint -> reader replays "
          f"{t.log_replay_cost()} log entries")
    # Checkpoint folds the log; subsequent commits replay only the short tail.
    t.checkpoint()
    prev = t.commit_append(prev, {"f10.parquet"})
    prev = t.commit_append(prev, {"f11.parquet"})
    assert t.log_replay_cost() == 2                # only commits after the checkpoint
    print(f"  after checkpoint + 2 commits -> reader replays {t.log_replay_cost()} entries")
    print("  [ok] checkpointing keeps read planning cheap as the commit log grows")


def demo_how_real_table_formats_differ() -> None:
    print("\nDemo 10: how the real formats differ (one honest note)")
    print("  [note] How the real system differs: this models the current-pointer "
          "as an integer and 'files' as strings, but a real commit writes Parquet "
          "data files and a metadata TREE (Iceberg: metadata file -> manifest list "
          "-> manifests) or an ordered JSON log (Delta), and the atomic swap is a "
          "catalog compare-and-swap / create-if-absent on object storage. Real "
          "conflict checks are partition/file-level (disjoint writers don't falsely "
          "conflict), VACUUM deletes actual bytes with a retention clock, and "
          "checkpoints are real Parquet files — none of which is here. We model the "
          "DECISIONS, not the bytes.")


def main() -> None:
    demo_atomic_commit_and_isolation()
    demo_optimistic_concurrency()
    demo_time_travel_and_rollback()
    demo_schema_evolution()
    demo_cow_vs_mor()
    demo_copy_on_write_vs_merge_on_read_cost()
    demo_concurrent_commit_one_wins_other_retries()
    demo_vacuum_breaks_time_travel()
    demo_checkpoint_shortens_log_replay()
    demo_how_real_table_formats_differ()
    print("\nAll demos passed (in-process table-format model — not real Iceberg/Delta/Hudi).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL FORMATS DIFFER
# =============================================================================
# - Iceberg metadata is a TREE: a table metadata file points at a snapshot, which
#   points at MANIFEST LISTS -> MANIFESTS -> data files, each with column stats for
#   pruning. The atomic commit swaps the metadata file via the catalog (an atomic
#   rename / catalog CAS). Hidden partitioning stores partition transforms in
#   metadata, so queries prune without a partition predicate and partitioning can
#   EVOLVE without rewriting old data.
# - Delta uses a `_delta_log/` of ordered JSON commit actions (add/remove file)
#   with periodic Parquet checkpoints; the atomic unit is writing commit N.json.
#   MERGE, time travel (VERSION AS OF), and OPTIMIZE/Z-ORDER are first-class.
# - Hudi maintains a timeline of instants and record-level indexes for fast
#   UPSERTS; COPY_ON_WRITE vs MERGE_ON_READ is a table-type choice with async
#   compaction folding deltas into base files.
# - Our optimistic commit models the essential CAS; real conflict resolution is
#   finer-grained (serializable vs snapshot isolation, partition-level conflict
#   checks) so non-overlapping writers don't falsely conflict.
# - Deletes: real formats support positional/equality delete files and vacuum/
#   expire-snapshots to actually reclaim storage (old snapshots aren't free forever).
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A LAKEHOUSE puts WAREHOUSE guarantees (ACID, isolation, time travel, safe
#   schema evolution) on top of a cheap object-storage data LAKE, via a METADATA
#   LAYER over Parquet — fixing the Hive "table = a directory of files" model.
# - The core mechanism: the table is a LOG OF SNAPSHOTS, each explicitly listing
#   its data files (+ stats). A commit CREATES new files then ATOMICALLY swaps a
#   metadata pointer to a new snapshot. Atomicity, isolation, time travel, and
#   rollback all fall out of that one design.
# - ACID with no locks on S3 = OPTIMISTIC CONCURRENCY: a writer commits against the
#   base snapshot it read; if the base moved, the commit is rejected and it retries.
# - SCHEMA EVOLUTION is by stable COLUMN ID, not name — so rename/drop/reorder
#   can't silently corrupt reads of old files (the Hive name-based failure mode).
# - The three: ICEBERG (Netflix; engine-agnostic, hidden partitioning, momentum
#   leader), DELTA (Databricks; `_delta_log`, tight Spark integration), HUDI (Uber;
#   upserts/incremental/CDC). COPY-ON-WRITE = read-fast/write-heavy; MERGE-ON-READ
#   = write-fast/reads-merge-until-compaction. Choose by the write-vs-read ratio.
# - THE NAMED PATHOLOGY: the small-files problem + metadata bloat. Frequent commits
#   create many tiny files and a huge log, so planning slows and scans thrash;
#   OPTIMIZE/compaction + checkpointing + expire-snapshots are the cure. Second:
#   concurrent-writer commit storms livelock an optimistic table — partition write
#   ownership. And many writers retrying is the 3am page (watch the retry rate).
# - MISCONCEPTION to correct: time travel is NOT free — it is retained data files
#   costing storage. VACUUM/expire-snapshots reclaims them, but a retention shorter
#   than your time-travel window or longest-running query DELETES files those
#   readers still need and breaks them with missing-file errors.
# - ACID on S3 with no atomic rename = pointer swap + a compare-and-swap in the
#   catalog. That missing primitive is why Delta-on-S3 historically needed a
#   DynamoDB lock table; S3 conditional writes now provide it natively.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Armbrust et al. — "Lakehouse: A New Generation of Open Platforms that
#   Unify Data Warehousing and Advanced Analytics" (CIDR 2021) — the
#   manifesto: metadata layer over open Parquet files —
#   https://www.cidrdb.org/cidr2021/papers/cidr2021_paper17.pdf
# - Armbrust et al. — "Delta Lake: High-Performance ACID Table Storage over
#   Cloud Object Stores" (VLDB 2020) — the transaction log, optimistic
#   concurrency, and time travel over object storage —
#   https://people.eecs.berkeley.edu/~matei/papers/2020/vldb_delta_lake.pdf
# - Apache Iceberg — "Table Spec" — snapshots, manifests, and schema
#   evolution by column ID that give you ACID + time travel —
#   https://iceberg.apache.org/spec/
# - Apache Hudi docs — "Table & Query Types" — copy-on-write vs merge-on-read,
#   compaction, and the timeline — the definitive CoW/MoR reference —
#   https://hudi.apache.org/docs/table_types
# - Databricks docs — "Vacuum a Delta table" — retention thresholds and the
#   explicit warning that too-short retention corrupts time travel and running
#   readers — https://docs.databricks.com/en/delta/vacuum.html
# =============================================================================
