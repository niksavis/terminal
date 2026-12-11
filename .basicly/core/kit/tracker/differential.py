from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

_HERE = Path(__file__).resolve().parent
_SHAPING_MODULE_NAME = "basicly_tracker_kit_shaping"


def _load_kit(file_name: str, module_name: str) -> ModuleType:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise DifferentialError(
            f"the tracker kit's {file_name} is missing from beside differential.py"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_shaping():
    cached = sys.modules.get(_SHAPING_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_SHAPING_MODULE_NAME, _HERE / "shaping.py")
    if spec is None or spec.loader is None:
        raise DifferentialError(
            "the tracker kit's shaping.py is missing from beside differential.py"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[_SHAPING_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


ledger_keys = _load_kit("ledger_keys.py", "basicly_tracker_kit_ledger_keys")
events = _load_kit("events.py", "basicly_tracker_kit_events")
migrate = SimpleNamespace(
    PROVENANCE_KEY=ledger_keys.PROVENANCE_KEY,
    RESERVED_KEYS=ledger_keys.RESERVED_KEYS,
    EDGE_FROM=ledger_keys.EDGE_FROM,
    EDGE_TO=ledger_keys.EDGE_TO,
    EDGE_TYPE=ledger_keys.EDGE_TYPE,
    KIND_EDGE=events.KIND_EDGE,
)
shaping = _load_shaping()

_DERIVATION_MODULE_NAME = "basicly_tracker_kit_derivation"


def _load_derivation() -> ModuleType:

    cached = sys.modules.get(_DERIVATION_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_DERIVATION_MODULE_NAME, _HERE / "derivation.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("the tracker kit's derivation.py is missing from beside differential.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DERIVATION_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


derivation = _load_derivation()

_PROVENANCE_MODULE_NAME = "basicly_tracker_kit_provenance"


def _load_provenance() -> ModuleType:

    cached = sys.modules.get(_PROVENANCE_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_PROVENANCE_MODULE_NAME, _HERE / "provenance.py")
    if spec is None or spec.loader is None:
        raise DifferentialError("the tracker kit's provenance.py is missing from beside this file")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_PROVENANCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


provenance = _load_provenance()

_EDGE_KEYS = provenance.labels.DIALECT_KEYS


DifferentialError = derivation.DifferentialError
Vocabulary = derivation.Vocabulary
DEFAULT_VOCABULARY = derivation.DEFAULT_VOCABULARY
GateRow = derivation.GateRow
Edge = derivation.Edge
RecordView = derivation.RecordView
GateVerdict = derivation.GateVerdict
Verdict = derivation.Verdict
QUERY_PHASE = derivation.QUERY_PHASE
QUERY_READY = derivation.QUERY_READY
QUERY_GATES = derivation.QUERY_GATES
QUERIES = derivation.QUERIES
marker_matches = derivation.marker_matches
checkpoint_marker = derivation.checkpoint_marker
approved_checkpoints = derivation.approved_checkpoints
worktree_bound = derivation.worktree_bound
gate_verdict = derivation.gate_verdict
derive_phase = derivation.derive_phase
is_dispatchable = derivation.is_dispatchable
children_of = derivation.children_of
open_children = derivation.open_children
is_ready = derivation.is_ready
blocker_holds = derivation.blocker_holds
verdicts = derivation.verdicts


KIND_GATE = events.KIND_GATE
GATE_NAME_KEY = "gate"
GATE_PROVIDER_KEY = "provider"
GATE_PASSED_KEY = "passed"


def views_from_events(ledger_events: Iterable[Any]) -> dict[str, RecordView]:

    collected = list(ledger_events)
    folded = events.fold(collected)
    edges: dict[str, dict[Edge, bool]] = {}
    gates: dict[str, dict[tuple[str, str], GateRow]] = {}
    for event in events.canonical_order(collected):
        if event.kind in (events.KIND_EDGE, events.KIND_EDGE_RETRACTED):
            target, edge_type = _edge_fields(event.payload)
            if isinstance(target, str) and isinstance(edge_type, str):
                held = edges.setdefault(event.record, {})
                held[Edge(target=target, type=edge_type)] = event.kind == events.KIND_EDGE
        elif event.kind == KIND_GATE:
            gate = event.payload.get(GATE_NAME_KEY)
            provider = event.payload.get(GATE_PROVIDER_KEY)
            if isinstance(gate, str) and isinstance(provider, str):
                row = GateRow(gate, provider, bool(event.payload.get(GATE_PASSED_KEY)))
                gates.setdefault(event.record, {})[(gate, provider)] = row
    views: dict[str, RecordView] = {}
    for record, state in folded.records.items():
        external_ref = state.fields.get("external_ref")
        views[record] = RecordView(
            record=record,
            status=state.status or "",
            external_ref=external_ref if isinstance(external_ref, str) else "",
            comments=tuple(state.comments),
            dependencies=tuple(edge for edge, held in edges.get(record, {}).items() if held),
            gates=tuple(gates.get(record, {}).values()),
            tombstoned=state.tombstoned,
            resolution=str(state.fields.get("close_resolution") or ""),
        )
    return views


def _edge_fields(payload: Any) -> tuple[object, object]:

    keys = _EDGE_KEYS[provenance.edge_dialect(payload)]
    return payload.get(keys[0]), payload.get(keys[1])


def edge_dialects(ledger_events: Iterable[Any]) -> tuple[str, ...]:

    seen = {
        provenance.edge_dialect(event.payload)
        for event in ledger_events
        if getattr(event, "kind", "") in (events.KIND_EDGE, events.KIND_EDGE_RETRACTED)
    }
    return tuple(sorted(seen))


class QuarantinedLineError(ValueError):
    pass


def _fsck_command(directory: Path) -> str:
    vault_config = _load_kit("vault_config.py", "basicly_tracker_kit_vault_config")
    config = vault_config.load(directory.resolve())
    if config is None:
        return f"`fsck {directory.as_posix()}`"
    vault = config.vault
    return f"`fsck --vault {vault}`"


def read_ledger(directory: Path | str) -> list[Any]:

    found, quarantined = events.read_events(directory)
    if quarantined:
        named = ", ".join(f"{bad.path.name}:{bad.line_number}" for bad in quarantined)
        raise QuarantinedLineError(
            f"the ledger holds {len(quarantined)} line(s) that are not events ({named}), so its "
            f"records cannot be read whole; run {_fsck_command(Path(directory))} to see each "
            "line, then restore the file from git or remove the merge-conflict lines"
        )
    return found
