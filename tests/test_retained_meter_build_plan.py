"""Offline, synthetic fixture tests for the retained meter proposal only."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "retained_meter_build_plan", ROOT / "scripts" / "plan_retained_meter_build.py"
)
assert spec is not None and spec.loader is not None
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)


def write(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.fixture
def inputs(tmp_path):
    parent, candidate = tmp_path / "parent", tmp_path / "candidate"
    observed = {
        "schema": "szl.retained-meter-parent-observation/v1",
        "repo_id": plan.REPO, "repo_type": "kernel", "revision": plan.PARENT,
        "files": [],
    }
    for path in sorted(plan.PARENT_PATHS):
        raw = f"synthetic before: {path}\n".encode()
        write(parent, path, raw)
        observed["files"].append({"path": path, **plan.record(raw)})
    binding = {
        "schema": "szl.kernel-source-binding.observed/v0", "label": "OBSERVED",
        "repo_id": plan.REPO, "repo_type": "kernel", "hub_revision": plan.RETAINED_CPU,
        "source_repository": plan.ARCHIVE, "source_repository_archived": True,
        "source_commit": plan.ARCHIVE_SHA, "canonical_successor": plan.SUCCESSOR,
        "published_bytes_match_canonical_successor": False, "files": [],
    }
    payload = {}
    for name in plan.MODULES:
        data = f"# synthetic {name}\n".encode()
        rel = f"{plan.PACKAGE}/{name}"
        payload[rel] = data
        binding["files"].append({
            "source_path": f"build/torch-universal/{rel}",
            "hub_path": f"build/torch-cpu/{rel}", "source_sha256": plan.sha256(data),
        })
    binding["files"].append({"source_path": None, "hub_path": "build/torch-cpu/metadata.json"})
    payload["__init__.py"] = plan.ROOT_ENTRY
    for variant in plan.VARIANTS:
        prefix = f"build/{variant}/"
        for relative, raw in payload.items():
            write(candidate, prefix + relative, raw)
        digests = {
            k: base64.b64encode(hashlib.sha256(v).digest()).decode("ascii")
            for k, v in payload.items()
        }
        metadata = {
            "name": "governed-inference-meter",
            "id": f"_{plan.PACKAGE}_{variant.split('-')[1]}_{plan.ARCHIVE_SHA[:12]}",
            "version": 1, "license": "Apache-2.0",
            "source": f"https://github.com/{plan.ARCHIVE}/tree/{plan.ARCHIVE_SHA}",
            "backend": {"type": "cpu"}, "python-depends": [], "kernel-depends": [],
            "digest": {"algorithm": "sha256", "files": digests},
        }
        write(candidate, prefix + "metadata.json", plan.json_bytes(metadata))
    return parent, candidate, observed, binding


def test_stored_observation_exact_identity_and_historical_cpu_readback():
    observed = plan.unique_json(plan.OBSERVATION.read_bytes())
    binding = plan.unique_json(plan.BINDING.read_bytes())
    assert observed["revision"] == plan.PARENT and observed["repo_type"] == "kernel"
    assert observed["repo_id"] == plan.REPO
    assert len(observed["files"]) == 18
    rows = {r["path"]: r for r in observed["files"]}
    assert set(rows) == plan.PARENT_PATHS
    assert rows["contract.json"]["sha256"] == "2e03782473b523fc7cb834873d94f977bb5e9fc63a7026b32de6ed0d8fa68d81"
    for item in binding["files"]:
        assert rows[item["hub_path"]]["sha256"] == item["hub_sha256"]
    for name in plan.MODULES:
        a = rows[f"build/torch-cpu/{plan.PACKAGE}/{name}"]
        b = rows[f"build/torch-universal/{plan.PACKAGE}/{name}"]
        assert {k: a[k] for k in ("size", "sha256", "git_blob")} == {
            k: b[k] for k in ("size", "sha256", "git_blob")
        }


def test_plan_deterministic_and_held_with_complete_rollback(inputs):
    result = plan.build_plan(*inputs)
    assert result == plan.build_plan(*inputs)
    assert result["state"] == "HOLD_PLAN_ONLY"
    for key in ("publication_authorized", "publication_ready", "provider_mutated",
                "current_remote_head_verified"):
        assert result[key] is False
    assert result["expected_parent"] == plan.PARENT
    assert result["retained_cpu_pin"] == plan.RETAINED_CPU
    assert result["source_commit"] == plan.ARCHIVE_SHA
    assert result["source_binding"].startswith("NOT_EMITTED")
    assert len(result["candidate_build_manifest"]) == 16
    assert len(result["proposed_build_tree_with_unchanged_root_files"]) == 20
    assert {row["path"] for row in result["retained_root_files"]} == plan.PRESERVED
    changes = result["proposed_changes"]
    assert {r["path"] for r in changes if r["action"] == "REVIEW_DELETE"} == {plan.NESTED_METADATA}
    assert {r["path"] for r in changes if r["action"] == "REVIEW_ADD"} == {
        "build/torch-cpu/__init__.py", "build/torch-universal/__init__.py",
        "build/torch-universal/metadata.json",
    }
    assert all(row["path"].startswith("build/") for row in changes)
    rollback = result["rollback"]
    assert rollback["requires_review_and_exact_post_publication_parent"] is True
    assert rollback["operations"] == [
        {"path": row["path"], "before": row["after"], "after": row["before"]} for row in changes
    ]


@pytest.mark.parametrize("field,value", [("revision", "a" * 40), ("repo_type", "model"),
                                        ("repo_id", "SZLHOLDINGS/unrelated")])
def test_wrong_parent_identity_fails(inputs, field, value):
    inputs[2][field] = value
    with pytest.raises(ValueError, match="exact retained-meter"):
        plan.build_plan(*inputs)


def test_changed_parent_bytes_block_even_when_candidate_good(inputs):
    (inputs[0] / "README.md").write_bytes(b"changed")
    with pytest.raises(ValueError, match="parent snapshot bytes"):
        plan.build_plan(*inputs)


def test_extra_parent_file_refuses_unreviewed_diff(inputs):
    write(inputs[0], "build/torch-cpu/extra.py", b"extra")
    with pytest.raises(ValueError, match="unexpected file"):
        plan.build_plan(*inputs)


def test_duplicate_parent_row_rejected(inputs):
    inputs[2]["files"].append(inputs[2]["files"][0].copy())
    with pytest.raises(ValueError, match="exact 18-file parent"):
        plan.build_plan(*inputs)


def test_missing_variant_root_metadata_rejected(inputs):
    (inputs[1] / "build/torch-universal/metadata.json").unlink()
    with pytest.raises(ValueError, match="missing expected entries"):
        plan.build_plan(*inputs)


def test_candidate_nested_metadata_rejected(inputs):
    write(inputs[1], plan.NESTED_METADATA, b"{}")
    with pytest.raises(ValueError, match="unexpected file"):
        plan.build_plan(*inputs)


def test_candidate_module_tamper_rejected(inputs):
    write(inputs[1], f"build/torch-cpu/{plan.PACKAGE}/_energy.py", b"tampered")
    with pytest.raises(ValueError, match="archived module bytes differ"):
        plan.build_plan(*inputs)


def test_candidate_root_shim_tamper_rejected(inputs):
    write(inputs[1], "build/torch-cpu/__init__.py", b"tampered")
    with pytest.raises(ValueError, match="root entry shim differs"):
        plan.build_plan(*inputs)


def test_candidate_metadata_tamper_rejected(inputs):
    path = inputs[1] / "build/torch-universal/metadata.json"
    metadata = plan.unique_json(path.read_bytes())
    metadata["version"] = 2
    path.write_bytes(plan.json_bytes(metadata))
    with pytest.raises(ValueError, match="variant root metadata differs"):
        plan.build_plan(*inputs)


def test_wrongsourced_candidate_rejected(inputs):
    inputs[3]["source_commit"] = "b" * 40
    with pytest.raises(ValueError, match="archived source identity"):
        plan.build_plan(*inputs)


def test_candidate_symlink_rejected(inputs):
    path = inputs[1] / "build/torch-cpu/__init__.py"
    path.unlink()
    path.symlink_to(inputs[0] / "README.md")
    with pytest.raises(ValueError, match="symlink forbidden"):
        plan.build_plan(*inputs)


def test_duplicate_json_keys_rejected():
    with pytest.raises(ValueError, match="duplicate JSON key"):
        plan.unique_json(b'{"repo_type":"kernel","repo_type":"model"}')
