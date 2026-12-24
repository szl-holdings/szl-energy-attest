#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Describe a retained-meter build replacement. Never contact or mutate the Hub."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "hf-kernels" / "governed-inference-meter"
OBSERVATION = CARD / "parent-observation-20261224.json"
BINDING = CARD / "source-binding.observed.json"
REPO = "SZLHOLDINGS/governed-inference-meter"
PARENT = "a243679d1428bd9e75028e16674eb6399a52236e"
RETAINED_CPU = "6d546bfc6591b44ae5eb57d1209678454e52a3f5"
ARCHIVE = "szl-holdings/governed-inference-meter"
ARCHIVE_SHA = "aee6466ecaaa1f311d42885f7927331e2f6508c8"
SUCCESSOR = "szl-holdings/szl-energy-attest"
PACKAGE = "governed_inference_meter"
VARIANTS = ("torch-cpu", "torch-universal")
MODULES = ("__init__.py", "_attest.py", "_energy.py", "_policy.py", "_receipt.py", "_spine.py")
ROOT_ENTRY = (
    b"from .governed_inference_meter import *\n"
    b"from .governed_inference_meter import __all__ as __all__\n"
)
NESTED_METADATA = f"build/torch-universal/{PACKAGE}/metadata.json"
PRESERVED = frozenset({".gitattributes", "LICENSE", "README.md", "contract.json"})
PARENT_PATHS = PRESERVED | {
    f"build/{variant}/{PACKAGE}/{name}" for variant in VARIANTS for name in MODULES
} | {"build/torch-cpu/metadata.json", NESTED_METADATA}
CANDIDATE_PATHS = {
    f"build/{variant}/{PACKAGE}/{name}" for variant in VARIANTS for name in MODULES
} | {f"build/{variant}/{name}" for variant in VARIANTS for name in ("__init__.py", "metadata.json")}
MAX_FILE_BYTES = 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def record(raw: bytes) -> dict:
    return {
        "size": len(raw),
        "sha256": sha256(raw),
        "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest(),
    }


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def unique_json(raw: bytes):
    def reject_duplicates(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate JSON key: {key}")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=reject_duplicates)


def read_exact_tree(root: Path, expected: set) -> dict[str, bytes]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("tree root must be a real directory")
    actual = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f"symlink forbidden: {relative}")
        if path.is_dir():
            continue
        if not path.is_file() or relative not in expected:
            raise ValueError(f"unexpected file or special entry: {relative}")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"oversized entry: {relative}")
        raw = path.read_bytes()
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError(f"oversized entry: {relative}")
        actual[relative] = raw
    if set(actual) != set(expected):
        raise ValueError(f"missing expected entries: {sorted(set(expected) - actual.keys())}")
    return actual


def verify_parent(root: Path, observed: dict) -> dict:
    if (observed.get("schema") != "szl.retained-meter-parent-observation/v1"
            or observed.get("repo_id") != REPO or observed.get("repo_type") != "kernel"
            or observed.get("revision") != PARENT):
        raise ValueError("observation must be exact retained-meter kernel parent")
    rows = observed["files"]
    expected = {item["path"]: {k: item[k] for k in ("size", "sha256", "git_blob")} for item in rows}
    if len(rows) != len(expected) or set(expected) != PARENT_PATHS:
        raise ValueError("observation does not cover the exact 18-file parent")
    raw = read_exact_tree(root, PARENT_PATHS)
    actual = {path: record(data) for path, data in raw.items()}
    if actual != expected:
        raise ValueError("parent snapshot bytes, length, or Git blob differ from observation")
    return actual


def module_digests(binding: dict) -> dict[str, str]:
    if (binding.get("schema") != "szl.kernel-source-binding.observed/v0"
            or binding.get("label") != "OBSERVED"
            or binding.get("repo_id") != REPO or binding.get("repo_type") != "kernel"
            or binding.get("hub_revision") != RETAINED_CPU
            or binding.get("source_repository") != ARCHIVE
            or binding.get("source_repository_archived") is not True
            or binding.get("source_commit") != ARCHIVE_SHA
            or binding.get("canonical_successor") != SUCCESSOR
            or binding.get("published_bytes_match_canonical_successor") is not False):
        raise ValueError("archived source identity or retained pin mismatch")
    result = {}
    for item in binding["files"]:
        source = item["source_path"]
        if source is None and item["hub_path"] == "build/torch-cpu/metadata.json":
            continue
        if not isinstance(source, str):
            raise ValueError("unexpected missing archived source")
        name = source.rsplit("/", 1)[-1]
        digest = item.get("source_sha256")
        if (name not in MODULES or name in result or not isinstance(digest, str)
                or not SHA256.fullmatch(digest)
                or item["hub_path"] != f"build/torch-cpu/{PACKAGE}/{name}"
                or source != f"build/torch-universal/{PACKAGE}/{name}"):
            raise ValueError("invalid archived module binding")
        result[name] = digest
    if set(result) != set(MODULES):
        raise ValueError("incomplete archived module binding")
    return result


def verify_candidate(root: Path, binding: dict) -> dict:
    expected = module_digests(binding)
    raw = read_exact_tree(root, CANDIDATE_PATHS)
    for variant in VARIANTS:
        prefix = f"build/{variant}/"
        payload = {}
        for name in MODULES:
            relative = f"{PACKAGE}/{name}"
            data = raw[prefix + relative]
            if sha256(data) != expected[name]:
                raise ValueError(f"archived module bytes differ: {variant}/{relative}")
            payload[relative] = data
        if raw[prefix + "__init__.py"] != ROOT_ENTRY:
            raise ValueError(f"root entry shim differs: {variant}")
        payload["__init__.py"] = ROOT_ENTRY
        digests = {key: base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
                   for key, data in payload.items()}
        metadata = {
            "name": "governed-inference-meter",
            "id": f"_{PACKAGE}_{variant.split('-')[1]}_{ARCHIVE_SHA[:12]}",
            "version": 1, "license": "Apache-2.0",
            "source": f"https://github.com/{ARCHIVE}/tree/{ARCHIVE_SHA}",
            "backend": {"type": "cpu"}, "python-depends": [], "kernel-depends": [],
            "digest": {"algorithm": "sha256", "files": digests},
        }
        if raw[prefix + "metadata.json"] != json_bytes(metadata):
            raise ValueError(f"variant root metadata differs from deterministic contract: {variant}")
    return {path: record(data) for path, data in raw.items()}


def build_plan(parent_root: Path, candidate_root: Path, observed: dict, binding: dict) -> dict:
    parent = verify_parent(parent_root, observed)
    candidate = verify_candidate(candidate_root, binding)
    old_build = set(parent) - PRESERVED
    missing = old_build - candidate.keys()
    if missing != {NESTED_METADATA}:
        raise ValueError("unreviewed build removal")
    changes = []
    for path in sorted(old_build | candidate.keys()):
        before, after = parent.get(path), candidate.get(path)
        if before == after:
            continue
        action = "REVIEW_DELETE" if after is None else "REVIEW_ADD" if before is None else "REVIEW_REPLACE"
        changes.append({"path": path, "action": action, "before": before, "after": after})
    build_manifest = [{"path": path, **candidate[path]} for path in sorted(candidate)]
    proposed = {**{path: parent[path] for path in PRESERVED}, **candidate}
    return {
        "schema": "szl.retained-meter-build-plan/v1",
        "state": "HOLD_PLAN_ONLY", "publication_authorized": False,
        "publication_ready": False, "provider_mutated": False,
        "repo_id": REPO, "repo_type": "kernel",
        "expected_parent": PARENT, "retained_cpu_pin": RETAINED_CPU,
        "source_repository": ARCHIVE, "source_commit": ARCHIVE_SHA,
        "canonical_successor": SUCCESSOR, "candidate_matches_successor": False,
        "source_binding": "NOT_EMITTED; authorized native writer and publisher v1 still required",
        "parent_observation_verified_against_local_snapshot": True,
        "current_remote_head_verified": False,
        "runtime_qualification": "NOT_PERFORMED_BY_THIS_PLAN",
        "candidate_build_manifest": build_manifest,
        "candidate_build_manifest_sha256": sha256(json_bytes({"files": build_manifest})),
        "proposed_build_tree_with_unchanged_root_files": [
            {"path": path, **proposed[path]} for path in sorted(proposed)
        ],
        "retained_root_files": [{"path": path, **parent[path]} for path in sorted(PRESERVED)],
        "proposed_changes": changes,
        "rollback": {
            "source_revision": PARENT,
            "restore_snapshot_verified_locally": True,
            "operations": [
                {"path": item["path"], "before": item["after"], "after": item["before"]}
                for item in changes
            ],
            "requires_review_and_exact_post_publication_parent": True,
        },
        "pending_gates": [
            "resolve distinct native build writer; no credential or publication authority inferred",
            "re-read current HF parent and every pinned file independently; stale parent blocks",
            "confirm reviewed exact archived build from immutable source and pinned CPU qualification",
            "review the complete diff, explicit nested metadata removal and rollback",
            "generate publisher-emitted source binding v1 with deterministic transform provenance",
            "bind reviewed build plus source record to a single conditional native commit",
            "independent immutable full-file readback; do not change other repo identities",
            "separately admit exact-revision CPU and optional Blackwell canary; keep old card pin until proven",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_snapshot", type=Path, help="independently read exact parent files")
    parser.add_argument("candidate", type=Path, help="offline builder output; not a deployed artifact")
    args = parser.parse_args()
    try:
        plan = build_plan(args.parent_snapshot, args.candidate,
                          unique_json(OBSERVATION.read_bytes()), unique_json(BINDING.read_bytes()))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json_bytes(plan).decode("utf-8"), end="")


if __name__ == "__main__":
    main()
