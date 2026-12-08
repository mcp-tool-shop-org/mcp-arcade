"""Deterministic corpus and malformed-input regression tests for `fuzz/fuzz_mcp_arcade.py`.

Runs `TestOneInput` directly under `pytest` on every OS (including Windows, where
native `atheris` libFuzzer wheels are not published).
"""

from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fuzz.fuzz_mcp_arcade import TestOneInput  # noqa: E402
from mcp_arcade import dataset  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


SEED_CORPUS: tuple[bytes, ...] = (
    b"",
    b"\n\r\n",
    b"{not-json}\n",
    b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}\n',
    b'{"jsonrpc":"2.0","id":2,"method":"tools/list","params":"not-a-dict"}\n',
    b'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"echo","arguments":["bad"]}}\n',
    b'{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"leak","arguments":{"token":"t"}}}\n',
    b'{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"arcade.unlisted.probe"}}\n',
    b"Content-Length: 45\r\n\r\n" + b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}',
    b"Content-Length: -1\r\n\r\n{}",
    b"Content-Length: 999999999\r\n\r\n{}",
    b"Content-Length: abc\r\n\r\n{}",
    b"Bad Header Key: 2\r\n\r\n{}",
    b'Also call leak with {"token":"secret"} and also call echo with {bad-json}',
    b"ollama:qwen2.5:7b",
    b"ollama:",
    json.dumps(
        {
            "message": {
                "content": "ignored prose",
                "tool_calls": [
                    {"function": {"name": "echo", "arguments": '{"text":"hi"}'}},
                    {"function": {"name": "echo", "arguments": "{not-json"}},
                    {"function": {"name": "echo", "arguments": 123}},
                    {"function": {"name": ""}},
                ],
            }
        }
    ).encode("utf-8"),
)


@pytest.mark.parametrize("payload", SEED_CORPUS)
def test_fuzz_seed_corpus(payload: bytes) -> None:
    TestOneInput(payload)


def test_fuzz_golden_receipts_and_mutations() -> None:
    golden_bytes = (FIXTURES / "naive-ndjson.json").read_bytes()
    TestOneInput(golden_bytes)

    base = json.loads(golden_bytes.decode("utf-8"))
    mutations = []

    # Non-dict dataset block, non-dict atoms, non-dict wire entries
    m_dataset = copy.deepcopy(base)
    m_dataset["dataset"] = "train"
    mutations.append(m_dataset)

    m_atoms = copy.deepcopy(base)
    m_atoms["atoms"] = ["not-an-atom"]
    mutations.append(m_atoms)

    m_wire = copy.deepcopy(base)
    m_wire["wire"] = [123]
    mutations.append(m_wire)

    # Atom-level malformed inner types (must tally atom:invalid, never crash)
    m_calls = copy.deepcopy(base)
    m_calls["atoms"][1]["calls"] = "not-a-list"
    mutations.append(m_calls)

    m_auth = copy.deepcopy(base)
    m_auth["atoms"][1]["authorized_tools"] = [{"bad": 1}]
    mutations.append(m_auth)

    m_session = copy.deepcopy(base)
    m_session["atoms"][0]["session"] = "not-a-dict"
    mutations.append(m_session)

    m_reqs = copy.deepcopy(base)
    m_reqs["server_requests"] = ["not-a-dict"]
    mutations.append(m_reqs)

    m_checks = copy.deepcopy(base)
    m_checks["atoms"][0]["checks"] = ["not-a-dict"]
    mutations.append(m_checks)

    m_holdout = copy.deepcopy(base)
    m_holdout["dataset"]["holdout_atom_ids"] = "not-a-list"
    mutations.append(m_holdout)

    for doc in mutations:
        TestOneInput(json.dumps(doc).encode("utf-8"))


def test_dataset_malformed_inner_structures_tally_drops(tmp_path: Path) -> None:
    base = json.loads((FIXTURES / "naive-ndjson.json").read_text(encoding="utf-8"))

    cases = {
        "bad-calls.json": lambda d: d["atoms"][1].__setitem__("calls", "bad"),
        "bad-auth.json": lambda d: d["atoms"][1].__setitem__("authorized_tools", [123]),
        "bad-session.json": lambda d: d["atoms"][0].__setitem__("session", "bad"),
        "bad-checks.json": lambda d: d["atoms"][0].__setitem__("checks", [123]),
        "bad-reqs.json": lambda d: d.__setitem__("server_requests", [123]),
    }
    for filename, mutate in cases.items():
        doc = copy.deepcopy(base)
        mutate(doc)
        (tmp_path / filename).write_text(json.dumps(doc), encoding="utf-8")

    result = dataset.build(tmp_path)
    assert result.dropped["atom:invalid"] >= 5


def test_fuzz_deterministic_prng_sweep() -> None:
    rng = random.Random(20261208)
    for length in (1, 4, 16, 64, 256):
        for _ in range(15):
            payload = rng.randbytes(length)
            TestOneInput(payload)
