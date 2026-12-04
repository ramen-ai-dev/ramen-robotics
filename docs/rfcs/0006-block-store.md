# RFC 0006: opt-in block candidate store for `RoboticsGate`

| Field | Value |
|---|---|
| Stage | core |
| Module | `src/ramen_robotics/gate/` (`block_store.py`, `sqlite_block_store.py`, `block_capture.py`) |
| Status | Accepted for implementation |
| Builds on | `ramen_robotics.gate.RoboticsGate`, `ramen_robotics.gate.scrub` |
| Used by | RFC 0002 (`workcell_gate`), RFC 0003 (`ros2_bridge`), RFC 0001 and RFC 0004 once implemented |

## Problem

Every module ends up with the same material: verified BLOCK verdicts and local holds that
repeat with small variations. Without a shared place to keep them, each module would write its
own file format, and a repeated block would appear hundreds of times. A shared, opt-in store
keeps one canonical candidate per distinct block, with an occurrence count, and exports the
candidates as JSONL for offline review.

## Design

```python
class BlockStore(Protocol):
    def record(self, observation: BlockObservation) -> RecordResult | None: ...
    def export_candidates(self, destination, *, min_occurrences=1, layer=None, since=None) -> int: ...
    def close(self) -> None: ...

RoboticsGate(..., block_store: BlockStore | None = None)
RoboticsGate.record_local_block(tool_name, arguments, findings) -> None
```

`block_store=None` is the default. With no store the gate performs one `is None` check, opens
no file and writes nothing.

### What is recorded

| Layer | Source | Condition |
|---|---|---|
| 2 | Live verdict | `Outcome.BLOCKED` and `receipt_verified` is true |
| 1 | Local hold | A module pre-check or the gate's own validator holds the call; modules call `RoboticsGate.record_local_block` |

- Unverified receipts are skipped. Verified trial receipts are recorded with
  `receipt_class: "trial"`; keyed receipts with `"production"`.
- ALLOW observations are never recorded. The store returns before any scrubbing or I/O.
- The gate captures after it has released its lock. A store error is scrubbed and logged. It
  never changes an outcome.
- For layer 1 there is no evaluated text. The recorded text is the canonical JSON of
  `{"tool", "arguments", "findings"}`, where tokens are already reduced to digests.

### Privacy

- `scrub_for_storage` runs before anything is written: values under credential-like key names
  (`token`, `secret`, `password`, `api_key`, `authorization`, `signature`, `credential`,
  `cookie`) are replaced, then `gate.scrub` runs, then extra rules for evidence tokens, JWTs,
  common provider and repository token formats and PEM blocks. The gate passes its own
  secrets in; the store scrubs again on its own, which is idempotent.
- Receipts and signatures are never stored; only the last receipt id and the receipt class.
- Scrubbed argument values are stored verbatim. The database and every export hold
  operational data. The file is created with mode `0o600` and new directories with `0o700`.
  Place it on storage with matching access controls.

### Deduplication

1. Normalize the scrubbed text: lowercase; mask UUIDs, ISO timestamps, hex runs of 12 or more,
   runs of six or more digits and identifier-like tokens. Short physical numbers stay.
2. Fingerprint: SHA-256 of `(bundle_id, tool_name, sorted top-level argument keys,
   anchor_or_finding, steering_stem)`. The stem is the first 12 word tokens of the normalized
   steering text.
3. Shingles: 3-word shingles of the normalized text, hashed to 64 bits (blake2b).
4. Inside `BEGIN IMMEDIATE`, read up to 64 rows with the same fingerprint, newest first. An
   identical normalized text hash merges. Otherwise the best Jaccard score at or above the
   threshold (default 0.80, inclusive, configurable within (0, 1]) merges.
5. A merge increments `occurrence_count` and updates `last_seen_at` and `last_receipt_id`. The
   first occurrence stays the canonical text. Otherwise a new row is inserted.
6. `max_candidates` (default 10,000) evicts the least recently seen rows.

The fingerprint and the similarity must both match. Changing one short number in a payload
usually stays above 0.80 and merges; changing two usually does not.

### Storage and export

`SqliteBlockStore` uses the standard library `sqlite3` only, with WAL and
`synchronous=NORMAL`. It avoids features newer than SQLite 3.24 so Python 3.10 builds work.
`PRAGMA user_version` is 1; a database with a newer version is refused.

`export_candidates` writes JSONL with owner-only permissions and refuses to overwrite.
Each line carries `schema` (`ramen-robotics.block-candidates/1`), `candidate_id`,
`bundle_id`, `tool_name`, `scrubbed_evaluated_text`, `steering`, `statutory_anchors`, `layer`,
`occurrence_count`, `first_seen_at`, `last_seen_at`, `fingerprint` and `receipt_class`. Readers
ignore unknown keys. `candidate_id` is a UUID derived from the fingerprint and the text hash,
so it is stable across machines.

`block_capture.py` builds the observations from gate results and keeps store problems from
escaping; it is the only file that knows the gate's decision shape.

### Promotion to ramen foundry

`block_store.py` imports only the standard library and `.scrub`, and the scrubber is
injectable, so the protocol and the pure functions can move upstream unchanged. Names follow
ramen foundry's memory module where they overlap (`steering` corresponds to
`steering_directive`, `first_seen_at` to `created_at`).

### CLI

`add_gate_arguments` gains an optional `--block-store PATH`. There is no environment
variable; the store is on only when a path or an object is passed.

## Acceptance criteria

1. With `block_store=None` no file is created and no store method is called.
2. A verified BLOCK is stored once; an ALLOW leaves the database unchanged.
3. Identical and near-identical blocks produce one row with the right count and timestamps;
   a different tool, bundle or anchor produces another row.
4. Seeded credentials, evidence tokens and key-named values appear in no byte of the database,
   its WAL and shared-memory files, or an export.
5. The database file and its sidecar files are `0o600`.
6. A failing store never changes an outcome; an unwritable path fails at construction.
7. 16 concurrent writers of one block produce one row with `occurrence_count == 16`.
8. `block_store.py` imports only the standard library and `.scrub`.

## Out of scope

Recording ALLOW payloads, remote stores, and any schema other than the one above.

`vla_guard` (RFC 0001) records chunk-filter holds as layer 1 candidates through a deferred reporter, so
the control path never waits on the store.
