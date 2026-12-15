# RFC 0006: opt-in block candidate store for `RoboticsGate`

| Field | Value |
|---|---|
| Stage | core |
| Module | `src/ramen_robotics/gate/` (`block_hooks.py`; the store, recorder and scrubber are ramen foundry's) |
| Status | Accepted. Amended: the implementation moved to ramen foundry 0.3.0 (`ramen_foundry.core`) |
| Builds on | `ramen_robotics.gate.RoboticsGate`, `ramen_foundry.core` (`SqliteBlockStore`, `BlockRecorder`, `scrub`) |
| Used by | RFC 0002 (`workcell_gate`), RFC 0003 (`ros2_bridge`), RFC 0001 and RFC 0004 once implemented |

## Amendment: the store lives in ramen foundry

ramen robotics builds on ramen foundry and carries no copy of it. The block candidate store, the
observation builders, the recorder and the scrubber shipped in ramen foundry 0.3.0, so the local
copies are gone and `ramen_robotics.gate` re-exports the public names:

| Re-exported name | Source |
|---|---|
| `BlockStore`, `BlockObservation`, `RecordResult`, `BlockStoreError`, `scrub_for_storage` | `ramen_foundry.core.block_store` |
| `SqliteBlockStore` | `ramen_foundry.core.sqlite_block_store` |
| `scrub`, `REDACTED`, `ScrubbingFilter` | `ramen_foundry.core.scrub` |

`from ramen_foundry.core import scrub` returns the module, so the function comes from the
submodule. `.github/scripts/check_hygiene.py` fails on any re-definition of these symbols in this
repository. The current pin is `ramen-foundry>=0.5.0,<0.6`.

What stays here is the gate's side only: `gate/block_hooks.py` decides which dispatch outcome
becomes which store write (`pending_block`) and records a layer 1 candidate for several findings
(`record_local_findings`). It holds no store, scrubbing or fingerprint logic.

Differences from the first version of this RFC, all inherited from ramen foundry:

- The export schema is `ramen-foundry.block-candidates/1`. Lines carry `block_fingerprint` and
  `steering_directive` (earlier `fingerprint` and `steering`), plus `finding`,
  `normalizer_version` and `last_receipt_id`. Candidate ids are unchanged: the id namespace is
  pinned to the earlier schema name.
- `PRAGMA user_version` is 2. A version 1 file is migrated in place when it is opened (this needs
  SQLite 3.25 or newer); a file with a newer version is refused.
- `SqliteBlockStore` waits at most `busy_timeout` seconds (default 0.25) for another process's
  lock. A timeout raises from `record`; the gate catches it, logs a scrubbed warning and never
  lets it change an outcome.
- A store keeps the signed receipt of a production layer 2 block only when it is opened with
  `store_receipts=True`. The default is off, and ramen robotics does not enable it.
- Field lengths are capped before fingerprinting (steering 2000 characters, 16 anchors of 1000
  characters, finding 256 characters).

## Problem

Every module ends up with the same material: verified BLOCK verdicts and local holds that
repeat with small variations. Without a shared place to keep them, each module would write its
own file format, and a repeated block would appear hundreds of times. A shared, opt-in store
keeps one canonical candidate per distinct block, with an occurrence count, and exports the
candidates as JSONL for offline review.

## Design

```python
class BlockStore(Protocol):  # ramen_foundry.core
    def record(self, observation: BlockObservation) -> RecordResult | None: ...
    def export_candidates(self, destination, *, min_occurrences=1, layer=None, since=None, ...) -> int: ...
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
  `cookie`) are replaced, then `scrub` runs, then extra rules for evidence tokens, JWTs, common
  provider and repository token formats and PEM blocks. The gate passes its own secrets in; the
  store scrubs again on its own, which is idempotent.
- Receipts and signatures are not stored by default; only the last receipt id and the receipt
  class. Exports scrub every text field again on the way out.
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
usually stays above 0.80 and merges; changing two usually does not. ramen foundry's tests pin
these functions against shared golden vectors.

### Storage and export

`SqliteBlockStore` uses the standard library `sqlite3` only, with WAL and `synchronous=NORMAL`.
`export_candidates` writes JSONL with owner-only permissions and refuses to overwrite. Each line
carries `schema` (`ramen-foundry.block-candidates/1`), `candidate_id`, `block_fingerprint`,
`bundle_id`, `tool_name`, `layer`, `scrubbed_evaluated_text`, `steering_directive`,
`statutory_anchors`, `finding`, `occurrence_count`, `first_seen_at`, `last_seen_at`,
`normalizer_version`, `receipt_class` and `last_receipt_id`. Readers ignore unknown keys.
`candidate_id` is a UUID derived from the fingerprint and the text hash, so it is stable across
machines and across the move from the first layout.

`gate/block_hooks.py` maps a gate decision onto ramen foundry's `BlockRecorder`; it is the only
file that knows the gate's decision shape.

### CLI

`add_gate_arguments` gains an optional `--block-store PATH`. There is no environment
variable; the store is on only when a path or an object is passed. It opens
`SqliteBlockStore(path)` with ramen foundry's defaults.

## Acceptance criteria

1. With `block_store=None` no file is created and no store method is called.
2. A verified BLOCK is stored once; an ALLOW leaves the database unchanged.
3. Identical and near-identical blocks produce one row with the right count and timestamps;
   a different tool, bundle or anchor produces another row (ramen foundry's suite).
4. Seeded credentials, evidence tokens and key-named values appear in no byte of the database,
   its WAL and shared-memory files, or an export (ramen foundry's suite).
5. The database file and its sidecar files are `0o600` (ramen foundry's suite).
6. A failing store never changes an outcome; an unwritable path fails at construction.
7. 16 concurrent stores on one file produce one row with `occurrence_count == 16`.
8. ramen robotics defines none of these symbols; `check_hygiene.py` rejects a re-definition, and
   the store modules load without LangGraph.
9. A store file written by the first layout opens, migrates, and keeps its `candidate_id`s.

## Out of scope

Recording ALLOW payloads, remote stores, and any schema other than the one above.
`vla_guard` (RFC 0001) records chunk-filter holds as layer 1 candidates through a deferred reporter, so
the control path never waits on the store.
