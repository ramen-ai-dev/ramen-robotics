"""Argument structure helpers that mirror how the memory service reads a tool call.

The service looks at names and nesting only. A path is an RFC 6901 JSON Pointer to a leaf, and a
leaf is any value that is not a non-empty object. Arrays are leaves, so a change inside an array is
reported as a change of the whole array. These helpers let a caller check a seed pair before any
request is sent and apply a recalled lesson to a new task.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal, NamedTuple

MAX_ARGUMENT_BYTES = 16_384
MAX_ARGUMENT_DEPTH = 8

DeltaOp = Literal["add", "remove", "replace"]


class DeltaEntry(NamedTuple):
    path: str
    op: DeltaOp


def _normalize(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, Mapping):
        return {str(key): _normalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    return value


def _stable(value: Any) -> str:
    return json.dumps(_normalize(value), sort_keys=True, separators=(",", ":"), default=str)


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _collect(value: Any, pointer: str, out: dict[str, str]) -> None:
    if isinstance(value, Mapping) and len(value) > 0:
        for key, item in value.items():
            _collect(item, f"{pointer}/{_escape(str(key))}", out)
        return
    out[pointer] = _stable(value)


def leaf_map(arguments: Mapping[str, Any]) -> dict[str, str]:
    """Pointer to canonical leaf value, for every leaf of ``arguments``."""
    out: dict[str, str] = {}
    _collect(arguments, "", out)
    out.pop("", None)
    return out


def argument_paths(arguments: Mapping[str, Any]) -> list[str]:
    """Sorted pointers of every argument leaf."""
    return sorted(leaf_map(arguments))


def compute_delta(blocked: Mapping[str, Any], fixed: Mapping[str, Any]) -> list[DeltaEntry]:
    """Which leaf paths were added, removed or replaced between two argument sets."""
    before, after = leaf_map(blocked), leaf_map(fixed)
    delta: list[DeltaEntry] = []
    for path, value in after.items():
        if path not in before:
            delta.append(DeltaEntry(path, "add"))
        elif before[path] != value:
            delta.append(DeltaEntry(path, "replace"))
    delta.extend(DeltaEntry(path, "remove") for path in before if path not in after)
    return sorted(delta)


def validate_arguments(arguments: Mapping[str, Any]) -> str | None:
    """Why the service would refuse ``arguments`` on shape or size, or ``None``."""
    if not isinstance(arguments, Mapping) or not arguments:
        return "arguments must be a non-empty object"
    if _depth(arguments) > MAX_ARGUMENT_DEPTH:
        return f"arguments must be at most {MAX_ARGUMENT_DEPTH} levels deep"
    try:
        size = len(json.dumps(dict(arguments), default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return "arguments must be JSON serializable"
    if size > MAX_ARGUMENT_BYTES:
        return f"arguments must be at most {MAX_ARGUMENT_BYTES} bytes"
    return None


def _depth(value: Any, *, limit: int = MAX_ARGUMENT_DEPTH) -> int:
    """Iterative container depth measurement capped at ``limit + 1`` to prevent stack exhaustion."""
    max_depth = 0
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if isinstance(current, Mapping):
            next_depth = depth + 1
            if next_depth > max_depth:
                max_depth = next_depth
                if max_depth > limit:
                    return max_depth
            for item in current.values():
                if isinstance(item, (Mapping, list, tuple)):
                    stack.append((item, next_depth))
        elif isinstance(current, (list, tuple)):
            next_depth = depth + 1
            if next_depth > max_depth:
                max_depth = next_depth
                if max_depth > limit:
                    return max_depth
            for item in current:
                if isinstance(item, (Mapping, list, tuple)):
                    stack.append((item, next_depth))
    return max_depth


def _tokens(pointer: str) -> list[str]:
    if not pointer.startswith("/") or pointer == "/":
        raise ValueError(f"not a usable JSON Pointer: {pointer!r}")
    return [token.replace("~1", "/").replace("~0", "~") for token in pointer[1:].split("/")]


def get_pointer(document: Mapping[str, Any], pointer: str) -> Any:
    """The value at ``pointer``. Raises ``KeyError`` when a step is missing."""
    node: Any = document
    for token in _tokens(pointer):
        if not isinstance(node, Mapping) or token not in node:
            raise KeyError(pointer)
        node = node[token]
    return node


def set_pointer(document: dict[str, Any], pointer: str, value: Any) -> None:
    """Set ``pointer`` to a copy of ``value``, creating intermediate objects."""
    *parents, last = _tokens(pointer)
    node: Any = document
    for token in parents:
        child = node.get(token)
        if not isinstance(child, dict):
            child = {}
            node[token] = child
        node = child
    node[last] = copy.deepcopy(value)


def delete_pointer(document: dict[str, Any], pointer: str) -> None:
    """Remove ``pointer`` when present."""
    *parents, last = _tokens(pointer)
    node: Any = document
    for token in parents:
        node = node.get(token) if isinstance(node, dict) else None
        if node is None:
            return
    if isinstance(node, dict):
        node.pop(last, None)


def merge_changed_paths(
    arguments: Mapping[str, Any], compliant: Mapping[str, Any], changed_paths: Sequence[str]
) -> dict[str, Any]:
    """Copy ``arguments`` and take only the values at ``changed_paths`` from ``compliant``.

    Every other value, including identifiers, stays as the task had it. A path missing from
    ``compliant`` is removed. An array is replaced whole, so a caller whose lessons change arrays
    supplies its own adapter.
    """
    merged: dict[str, Any] = copy.deepcopy(dict(arguments))
    for path in changed_paths:
        try:
            set_pointer(merged, path, get_pointer(compliant, path))
        except KeyError:
            delete_pointer(merged, path)
    return merged


def _covers(allowed: str, path: str) -> bool:
    return path == allowed or path.startswith(allowed + "/") or allowed.startswith(path + "/")


def paths_outside(before: Mapping[str, Any], after: Mapping[str, Any], allowed: Sequence[str]) -> list[str]:
    """Paths where ``after`` differs from ``before`` that no entry of ``allowed`` covers."""
    return [
        entry.path
        for entry in compute_delta(before, after)
        if not any(_covers(item, entry.path) for item in allowed)
    ]
