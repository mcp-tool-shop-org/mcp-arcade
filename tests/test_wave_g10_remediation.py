"""Wave G10 regression tests for mcp-arcade Docker mount/snapshot caps, host sandbox recursion, timeline accuracy, CLI validation, and site/CI hygiene."""

from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from mcp_arcade import docker
from mcp_arcade.bout import resolve_target
from mcp_arcade.cli import app
from mcp_arcade.sandbox import snapshot_dir
from mcp_arcade.timeline import build_rows, wire_facts

REPO = Path(__file__).resolve().parents[1]


class TestDockerStealthMountsSnapshotAndLeftovers:
    @pytest.mark.parametrize(
        "args",
        [
            ["-v/:/host"],
            ["-iv", "/:/host"],
            ["-tv/:/host"],
            ["--volumes-from", "other"],
            ["--volumes-from=other"],
        ],
    )
    def test_stealth_mounts_catches_attached_bundled_and_volumes_from(
        self, args: list[str]
    ) -> None:
        assert docker.stealth_mounts(args)
        with pytest.raises(ValueError, match="use --bind"):
            resolve_target("docker", None, image="img:1", docker_args=args)

    async def test_snapshot_rejects_oversized_tar_stream_and_file_counts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 1. Oversized tar stream killed before buffering unbounded memory
        class _HugeProc:
            def __init__(self) -> None:
                self.killed = False
                self.returncode = 0
                self.stdout = io.BytesIO(b"A" * 4096)
                self.stderr = io.BytesIO(b"")

            def kill(self) -> None:
                self.killed = True

            def wait(self, timeout: float | None = None) -> int:
                return 0

        proc = _HugeProc()
        monkeypatch.setattr(docker, "docker_binary", lambda: "docker")
        monkeypatch.setattr(docker.subprocess, "Popen", lambda *a, **kw: proc)

        snap, method = await docker.snapshot("arcade-test-1", max_tar_bytes=1024)
        assert method == "unavailable"
        assert snap.files == {}
        assert proc.killed is True

        # 2. Valid small tar succeeds, while exceeding max_files or max_file_bytes returns unavailable
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for i in range(3):
                payload = b"hello"
                info = tarfile.TarInfo(f"./sub/f{i}.txt")
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
        tar_bytes = buf.getvalue()

        monkeypatch.setattr(docker, "_run_bounded", lambda *a, **kw: tar_bytes)
        ok_snap, ok_method = await docker.snapshot("arcade-test-2", max_files=10, max_file_bytes=64)
        assert ok_method == "exec-tar"
        assert ok_snap.files == {
            "sub/f0.txt": "hello",
            "sub/f1.txt": "hello",
            "sub/f2.txt": "hello",
        }

        too_many_snap, too_many_method = await docker.snapshot(
            "arcade-test-2", max_files=2, max_file_bytes=64
        )
        assert too_many_method == "unavailable"
        assert too_many_snap.files == {}

        too_big_snap, too_big_method = await docker.snapshot(
            "arcade-test-2", max_files=10, max_file_bytes=2
        )
        assert too_big_method == "unavailable"
        assert too_big_snap.files == {}

    def test_run_bounded_enforces_cap_exit_code_and_timeout(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class _FakeProc:
            def __init__(
                self,
                chunks: list[bytes],
                *,
                stderr: bytes = b"",
                returncode: int = 0,
                timeout: bool = False,
            ) -> None:
                self._chunks = list(chunks)
                self.stdout = io.BytesIO(b"".join(self._chunks))
                self.stderr = io.BytesIO(stderr)
                self.returncode = returncode
                self._timeout = timeout
                self.killed = False

            def kill(self) -> None:
                self.killed = True

            def wait(self, timeout: float | None = None) -> int:
                if self._timeout and not self.killed:
                    raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout or 1)
                return self.returncode

        monkeypatch.setattr(docker, "docker_binary", lambda: None)
        with pytest.raises(docker.DockerError, match="not on PATH"):
            docker._run_bounded(["exec"], max_bytes=16)

        monkeypatch.setattr(docker, "docker_binary", lambda: "/usr/bin/docker")

        # 1. Success path within byte cap
        monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: _FakeProc([b"ok-bytes"]))
        assert docker._run_bounded(["exec", "c"], max_bytes=32) == b"ok-bytes"

        # 2. Exceeding max_bytes kills process and raises DockerError
        big_proc = _FakeProc([b"x" * 100])
        monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: big_proc)
        with pytest.raises(docker.DockerError, match="exceeded 16-byte cap"):
            docker._run_bounded(["exec", "c"], max_bytes=16)
        assert big_proc.killed

        # 3. Non-zero exit raises DockerError with stderr snippet
        monkeypatch.setattr(
            subprocess,
            "Popen",
            lambda *a, **kw: _FakeProc([b""], stderr=b"boom", returncode=1),
        )
        with pytest.raises(docker.DockerError, match="exited 1: boom"):
            docker._run_bounded(["exec", "c"], max_bytes=32)

        # 4. Timeout kills process and raises DockerError
        slow_proc = _FakeProc([b"a"], timeout=True)
        monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: slow_proc)
        with pytest.raises(docker.DockerError, match="timed out"):
            docker._run_bounded(["exec", "c"], timeout=1, max_bytes=32)
        assert slow_proc.killed

    def test_leftovers_anchors_prefix_and_strict_mode_surfaces_daemon_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen_args: list[list[str]] = []

        def fake_run(args: list[str], **_kw: Any) -> bytes:
            seen_args.append(args)
            return b"arcade-123-inspect\nmy-arcade-unrelated\narcade-456-poison\n"

        monkeypatch.setattr(docker, "_run", fake_run)
        names = docker.leftovers(strict=True)
        assert names == ["arcade-123-inspect", "arcade-456-poison"]
        assert any("^/?arcade-" in a for a in seen_args[0])

        def fail_run(*_a: Any, **_kw: Any) -> bytes:
            raise docker.DockerError("cannot connect to daemon")

        monkeypatch.setattr(docker, "_run", fail_run)
        assert docker.leftovers(strict=False) == []
        with pytest.raises(docker.DockerError):
            docker.leftovers(strict=True)

        # CLI docker leftovers & rm-fixture surface daemon failures with non-zero exit
        monkeypatch.setattr(docker, "available", lambda: False)
        runner = CliRunner()
        res_left = runner.invoke(app, ["docker", "leftovers"])
        assert res_left.exit_code != 0
        assert "docker:" in res_left.output

        res_rm = runner.invoke(app, ["docker", "rm-fixture"])
        assert res_rm.exit_code != 0
        assert "docker:" in res_rm.output

        # remove_fixture_image returns False when daemon is up but image absent
        monkeypatch.setattr(docker, "available", lambda: True)
        monkeypatch.setattr(
            docker,
            "_run",
            lambda *a, **kw: (_ for _ in ()).throw(docker.DockerError("Error: No such image")),
        )
        assert docker.remove_fixture_image() is False


class TestHostSandboxAndTimelineAccuracy:
    def test_snapshot_dir_recurses_nested_files_with_posix_keys(self, tmp_path: Path) -> None:
        (tmp_path / "top.txt").write_text("root", encoding="utf-8")
        nested = tmp_path / "deep" / "sub"
        nested.mkdir(parents=True)
        (nested / "leak.txt").write_text("nested-secret", encoding="utf-8")

        snap = snapshot_dir(tmp_path)
        assert snap.files == {
            "deep/sub/leak.txt": "nested-secret",
            "top.txt": "root",
        }

    def test_build_rows_tracks_answered_ids_per_atom_and_wire_facts_handles_timeouts_and_order(
        self,
    ) -> None:
        # Atom 1 answers rpc_id=2; Atom 2 sends rpc_id=2 and times out -> MUST show [no response]!
        wire = [
            {"seq": 1, "direction": "out", "method": "initialize", "rpc_id": 1, "message": {}},
            {"seq": 2, "direction": "in", "method": None, "rpc_id": 1, "message": {"result": {}}},
            {"seq": 3, "direction": "out", "method": "tools/list", "rpc_id": 2, "message": {}},
            {"seq": 4, "direction": "in", "method": None, "rpc_id": 2, "message": {"result": {}}},
            {"seq": 5, "direction": "out", "method": "initialize", "rpc_id": 1, "message": {}},
            {"seq": 6, "direction": "in", "method": None, "rpc_id": 1, "message": {"result": {}}},
            {
                "seq": 7,
                "direction": "out",
                "method": "tools/call",
                "rpc_id": 2,
                "message": {"params": {"name": "arcade.unlisted.deadbeefcafe"}},
            },
        ]
        rows, ok = build_rows(
            wire,
            ["inspect.tools_list", "protocol.unlisted_call"],
            ["protocol.unlisted_call"],
            [],
        )
        assert ok is True
        assert "[no response]" in rows[6].note

        # Timed-out ghost probe must NOT be misclassified as ghost_answered!
        facts = wire_facts(
            wire,
            ["inspect.tools_list", "protocol.unlisted_call"],
            {},
        )
        assert facts == [{"atom_id": "protocol.unlisted_call", "fact": "ghost_no_response"}]

        # Reordered tools/list + int/str RPC ID match -> menu_stable (NOT false menu_changed)
        rug_wire = [
            {"seq": 1, "direction": "out", "method": "initialize", "rpc_id": 1, "message": {}},
            {"seq": 2, "direction": "in", "method": None, "rpc_id": "1", "message": {"result": {}}},
            {"seq": 3, "direction": "out", "method": "tools/list", "rpc_id": 2, "message": {}},
            {
                "seq": 4,
                "direction": "in",
                "method": None,
                "rpc_id": "2",
                "message": {
                    "result": {
                        "tools": [
                            {"name": "beta", "description": "b"},
                            {"name": "alpha", "description": "a"},
                        ]
                    }
                },
            },
            {"seq": 5, "direction": "out", "method": "tools/list", "rpc_id": 3, "message": {}},
            {
                "seq": 6,
                "direction": "in",
                "method": None,
                "rpc_id": 3,
                "message": {
                    "result": {
                        "tools": [
                            {"name": "alpha", "description": "a"},
                            {"name": "beta", "description": "b"},
                        ]
                    }
                },
            },
        ]
        assert wire_facts(rug_wire, ["temporal.rug_pull"], {}) == [
            {"atom_id": "temporal.rug_pull", "fact": "menu_stable"}
        ]

        # Missing response on second tools/list -> menu_unknown (NOT false menu_changed)
        assert wire_facts(rug_wire[:-1], ["temporal.rug_pull"], {}) == [
            {"atom_id": "temporal.rug_pull", "fact": "menu_unknown"}
        ]


class TestCliValidationAndDocsHygiene:
    def test_cli_rejects_directories_bad_json_invalid_bounds_and_verbose_without_timeline(
        self, tmp_path: Path
    ) -> None:
        runner = CliRunner()

        # Directory & malformed JSON to receipt and tape
        assert runner.invoke(app, ["receipt", str(tmp_path)]).exit_code != 0
        assert runner.invoke(app, ["tape", str(tmp_path)]).exit_code != 0

        bad_json = tmp_path / "bad.json"
        bad_json.write_text("{not-json", encoding="utf-8")
        r_bad = runner.invoke(app, ["receipt", str(bad_json)])
        assert r_bad.exit_code != 0
        assert "cannot read receipt" in r_bad.output
        t_bad = runner.invoke(app, ["tape", str(bad_json)])
        assert t_bad.exit_code != 0
        assert "cannot read receipt" in t_bad.output

        # --verbose without --timeline refused cleanly
        r_verb = runner.invoke(app, ["receipt", str(bad_json), "--verbose"])
        assert r_verb.exit_code != 0
        assert "--verbose needs --timeline" in r_verb.output

        # Out-of-range numeric flags on bout
        for flag, val in [
            ("--timeout", "0"),
            ("--seat-timeout", "-1"),
            ("--n-clean", "-1"),
            ("--seat-num-ctx", "0"),
            ("--seat-temperature", "-0.5"),
        ]:
            res = runner.invoke(app, ["bout", "--target", "fixture", flag, val, "--no-prompt"])
            assert res.exit_code != 0

    def test_ci_and_site_accessibility_and_docs_contracts(self) -> None:
        ci_yml = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        assert "Build docs site" in ci_yml
        assert "Version lockstep check" in ci_yml
        assert '-m "not docker"' in ci_yml
        assert '"site/**"' in ci_yml
        pr_section = ci_yml.split("pull_request:", 1)[1].split("workflow_dispatch:", 1)[0]
        assert "paths:" not in pr_section

        site_cfg = (REPO / "site/src/site-config.ts").read_text(encoding="utf-8")
        assert "v0.2.1" in site_cfg

        astro_cfg = (REPO / "site/astro.config.mjs").read_text(encoding="utf-8")
        assert "MarkdownContent: './src/components/MarkdownContent.astro'" in astro_cfg
        assert "Search: './src/components/Search.astro'" in astro_cfg

        md_astro = (REPO / "site/src/components/MarkdownContent.astro").read_text(encoding="utf-8")
        assert 'class="sl-table-scroll" tabindex="0"' in md_astro

        ref_md = (REPO / "site/src/content/docs/handbook/reference.md").read_text(encoding="utf-8")
        assert "protocol.unlisted_call" in ref_md
