#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build an offline candidate for the retained, archived meter implementation."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

BINDING = (Path(__file__).resolve().parents[1] / "hf-kernels" /
           "governed-inference-meter" / "source-binding.observed.json")
PACKAGE = "governed_inference_meter"
NAMES = {"__init__.py", "_attest.py", "_energy.py", "_policy.py", "_receipt.py", "_spine.py"}
ROOT_ENTRY = (b"from .governed_inference_meter import *\n"
              b"from .governed_inference_meter import __all__ as __all__\n")


def read_modules(repository: Path, binding: dict) -> tuple[str, dict[str, bytes]]:
    commit = binding["source_commit"]
    if (binding.get("schema") != "szl.kernel-source-binding.observed/v0"
            or binding.get("repo_id") != "SZLHOLDINGS/governed-inference-meter"
            or binding.get("source_repository") != "szl-holdings/governed-inference-meter"
            or binding.get("source_repository_archived") is not True
            or not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit)):
        raise ValueError("the binding must identify the immutable archived meter source")
    modules = {}
    for item in binding["files"]:
        path = item["source_path"]
        if path is None and item.get("hub_path") == "build/torch-cpu/metadata.json":
            # The observed binding records the original Hub-generated manifest separately.
            continue
        if not isinstance(path, str):
            raise ValueError(f"missing archived source path: {item.get('hub_path')}")
        name = path.rsplit("/", 1)[-1]
        if (name not in NAMES or name in modules
                or path != f"build/torch-universal/{PACKAGE}/{name}"):
            raise ValueError(f"unexpected or repeated source module: {path}")
        data = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(repository), "cat-file", "blob", f"{commit}:{path}"]
        )
        if hashlib.sha256(data).hexdigest() != item["source_sha256"]:
            raise ValueError(f"archived bytes differ from the observed binding: {path}")
        modules[name] = data
    if set(modules) != NAMES:
        raise ValueError(f"incomplete archived module set: {sorted(NAMES - modules.keys())}")
    return commit, modules


def build(repository: Path, destination: Path) -> None:
    commit, modules = read_modules(repository, json.loads(BINDING.read_bytes()))
    destination = Path(os.path.abspath(destination))
    if destination.is_symlink() or destination.exists():
        raise ValueError(f"output must be a new directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {f"{PACKAGE}/{name}": data for name, data in modules.items()}
    payload["__init__.py"] = ROOT_ENTRY
    digests = {key: base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
               for key, data in payload.items()}
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "candidate"
        for variant in ("torch-cpu", "torch-universal"):
            variant_root = stage / "build" / variant
            for relative, data in payload.items():
                target = variant_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            metadata = {
                "name": "governed-inference-meter",
                "id": f"_{PACKAGE}_{variant.split('-')[1]}_{commit[:12]}",
                "version": 1,
                "license": "Apache-2.0",
                "source": f"https://github.com/szl-holdings/governed-inference-meter/tree/{commit}",
                "backend": {"type": "cpu"},
                "python-depends": [],
                "kernel-depends": [],
                "digest": {"algorithm": "sha256", "files": digests},
            }
            data = (json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode("utf-8")
            (variant_root / "metadata.json").write_bytes(data)
        stage.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path, help="Git checkout containing the bound archived revision")
    parser.add_argument("destination", type=Path, help="new output directory")
    args = parser.parse_args()
    try:
        build(args.repository, args.destination)
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
