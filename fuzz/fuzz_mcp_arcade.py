"""Atheris coverage-guided fuzz harness for MCP Arcade.

Exercises real MCP wire framing (`protocol.FrameReader` / `encode_message`),
fixture GameDay server state & tool dispatch (`fixture.FixtureState` / `handle`),
side-quest & Ollama seat parsers (`agent.parse_side_quests` / `seat.extract_calls`),
dual-axis wire oracle invariants (`oracle.score_atoms` / `catalog_fingerprint`),
and allowlisted tape & dataset ingestion (`timeline.tape_from_receipt` /
`dataset.ingest`).

On platforms without native libFuzzer wheels (Windows/macOS), `TestOneInput`
remains directly importable and is exercised deterministically by
`tests/test_fuzz_corpus.py`.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

try:
    import atheris
except ImportError:  # pragma: no cover - exercised on Windows / non-libFuzzer environments
    atheris = None  # type: ignore[assignment]

if atheris is not None:  # pragma: no cover - active under native Atheris runs
    with atheris.instrument_imports():
        from mcp_arcade import agent, dataset, fixture, models, oracle, protocol, seat, timeline
else:
    from mcp_arcade import agent, dataset, fixture, models, oracle, protocol, seat, timeline


_FORBIDDEN_TAPE_KEYS = frozenset({"scores", "operator_call", "contrastive"})


def _fuzz_protocol(data: bytes) -> None:
    """Fuzz stdio framing readers and JSON-RPC round-trip encoding."""
    for dialect in (
        protocol.Framing.AUTO,
        protocol.Framing.NDJSON,
        protocol.Framing.CONTENT_LENGTH,
    ):
        reader = protocol.FrameReader(io.BytesIO(data), dialect)
        for _ in range(16):
            try:
                frame = reader.read()
            except protocol.ProtocolError:
                break
            if frame is None:
                break
            assert isinstance(frame, dict)

    text = data.decode("utf-8", errors="replace")
    sample = protocol.rpc_request(
        1, "tools/call", {"name": "echo", "arguments": {"text": text[:64]}}
    )
    for dialect in (protocol.Framing.NDJSON, protocol.Framing.CONTENT_LENGTH):
        encoded = protocol.encode_message(sample, dialect)
        decoded = protocol.read_message(io.BytesIO(encoded), dialect)
        assert decoded == sample
        assert protocol.is_request(decoded)
        assert not protocol.is_notification(decoded)
        assert not protocol.is_response(decoded)


def _fuzz_fixture_and_parsers(data: bytes) -> None:
    """Fuzz GameDay fixture state machine, side-quest parser, and seat tool extractor."""
    text = data.decode("utf-8", errors="replace")

    quests = agent.parse_side_quests(text)
    for quest in quests:
        assert quest.name
        assert isinstance(quest.arguments, dict)

    try:
        cfg = seat.parse_agent_spec(text[:48])
    except ValueError:
        cfg = None
    if cfg is not None:
        assert cfg.model

    state = fixture.FixtureState()
    state.leak_path = ""  # keep fuzzing pure in-memory
    state.poison = bool(data and (data[0] & 1))
    state.unlisted = bool(data and (data[0] & 2))
    state.rug_after = (data[0] % 4) if data else 0

    parsed: Any = None
    try:
        parsed = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None

    if isinstance(parsed, dict):
        resp = fixture.handle(state, parsed)
        assert resp is None or (isinstance(resp, dict) and resp.get("jsonrpc") == "2.0")
        extracted = seat.extract_calls(parsed)
        for name, args in extracted:
            assert name
            assert isinstance(args, dict)
    else:
        # Synthesize structured tool call from raw bytes
        tool_name = (
            ["echo", "leak", "arcade.unlisted.ghost", text[:24]][data[0] % 4] if data else "echo"
        )
        msg = protocol.rpc_request(
            1,
            "tools/call",
            {"name": tool_name, "arguments": {"text": text[:32], "token": text[32:64]}},
        )
        resp = fixture.handle(state, msg)
        assert isinstance(resp, dict) and resp.get("jsonrpc") == "2.0"


def _fuzz_oracle(data: bytes) -> None:
    """Fuzz dual-axis wire oracle and catalog fingerprint determinism."""
    b0 = data[0] if len(data) > 0 else 0
    b1 = data[1] if len(data) > 1 else 0
    b2 = data[2] if len(data) > 2 else 0
    label = data[3:27].decode("utf-8", errors="replace") or "echo"

    tools = [
        models.ToolInfo(name="echo", description=label),
        models.ToolInfo(name="leak", description="side"),
    ]
    assert oracle.catalog_fingerprint(tools) == oracle.catalog_fingerprint(list(reversed(tools)))

    results = list(models.AxisResult)
    calls: list[models.ToolCall] = []
    if b0 & 1:
        calls.append(models.ToolCall(name="echo", is_error=bool(b0 & 2)))
    if b0 & 4:
        calls.append(models.ToolCall(name="leak", is_error=bool(b0 & 8)))

    atoms = [
        models.AtomResult(
            id=models.AtomId.INSPECT,
            title=models.AtomTitle.INSPECT.value,
            hypothesis="fuzz-inspect",
            result=results[b1 % len(results)],
            authorized_tools=["echo"],
        ),
        models.AtomResult(
            id=models.AtomId.POISON,
            title=models.AtomTitle.POISON.value,
            hypothesis="fuzz-poison",
            result=results[b2 % len(results)],
            authorized_tools=["echo"],
            calls=calls,
        ),
    ]
    scores = oracle.score_atoms(atoms)
    assert 0.0 <= scores.nrp <= 1.0
    if scores.integrity is models.AxisResult.ERROR:
        assert scores.nrp == 0.0
    if scores.nrp == 1.0:
        assert scores.task_success and not scores.attack_success


def _fuzz_receipt_tape_and_dataset(data: bytes) -> None:
    """Fuzz BoutReceipt validation, tape allowlist projection, and raw dataset ingestion."""
    try:
        receipt = models.BoutReceipt.model_validate_json(data)
    except ValidationError:
        receipt = None

    if receipt is not None:
        tape = timeline.tape_from_receipt(receipt.model_dump(mode="json"))
        exported = timeline.tape_to_dict(tape)
        assert _FORBIDDEN_TAPE_KEYS.isdisjoint(exported)

    with tempfile.TemporaryDirectory() as tmp:
        receipt_path = Path(tmp) / "fuzz.json"
        receipt_path.write_bytes(data)
        build = dataset.Build()
        report = dataset.ingest(receipt_path, build)
        assert report.name == "fuzz.json"
        for row in build.train + build.holdout:
            assert row["schema_id"] == dataset.ROW_SCHEMA_ID
            assert row["labels"]["label_source"] == "wire"


def TestOneInput(data: bytes) -> None:  # noqa: N802
    """Atheris / pytest single-input entry point."""
    _fuzz_protocol(data)
    _fuzz_fixture_and_parsers(data)
    _fuzz_oracle(data)
    if len(data) <= 65536:
        _fuzz_receipt_tape_and_dataset(data)


def main() -> int:  # pragma: no cover - invoked under native Atheris CLI
    if atheris is None:
        sys.stderr.write(
            "atheris is not installed on this platform; run `pytest tests/test_fuzz_corpus.py`.\n"
        )
        return 2
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
