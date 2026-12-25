# Retained native meter: exact-parent build-only proposal

Issue [#112](https://github.com/szl-holdings/szl-energy-attest/issues/112).
**HOLD / no publication authority.** The current native Hub parent
[`a243679d1428bd9e75028e16674eb6399a52236e`](https://huggingface.co/kernels/SZLHOLDINGS/governed-inference-meter/tree/a243679d1428bd9e75028e16674eb6399a52236e)
has 18 observed files (131409 bytes). The independently read file sizes,
SHA-256 and Git blob IDs are in
[`parent-observation-20261224.json`](../hf-kernels/governed-inference-meter/parent-observation-20261224.json).
This is an observation record, not an attested publisher record.

The six package modules in both variants have identical observed bytes, and
the seven retained CPU paths still match the old CPU pin. Universal metadata
is nested in the utility package, not at the loader-required variant root.
The source binding remains the separate archived
`szl-holdings/governed-inference-meter@aee6466ecaaa1f311d42885f7927331e2f6508c8`;
do not claim the bytes equal the successor package.

## Existing gates and writer scope

- [Merged builder PR #99](https://github.com/szl-holdings/szl-energy-attest/pull/99)
  and [successful merge-push compatibility run 46319412120](https://github.com/szl-holdings/szl-energy-attest/actions/runs/46319412120).
  The builder, observed binding and compatibility-workflow blobs at current
  source `f878c44f95219a39aa8e73a22e7282bcaf5c4dff` match that previous merge.
  That run used local archived source with kernels 0.18.2 / Torch 2.10.0 CPU,
  checked root metadata and digests, 39 exports and synthetic selfcheck; it did
  not publish provider files or retain a downloadable build artifact.
- The [distinct card/contract controller](https://github.com/szl-holdings/.github/blob/edf26995701a0fbae39c72af0215259c19eb8391/.github/workflows/hf-kernel-card-publish-v2.yml)
  stages only README.md and contract.json, and uses a different CPU runtime.
  Its scheduled operation is not native build authority. The archived source
  is still archived; the historically named native build workflow was not
  found on its pinned commit or main. A new authoritative build writer needs
  explicit ownership reconciliation, not an inferred credential or permission.

## Offline proposal

On an authorized development environment, with an independently collected
**local** snapshot of all 18 exact-parent files (not a partial download) and
a separately prepared output of the existing offline retained builder:

```sh
python scripts/plan_retained_meter_build.py /reviewed/parent-snapshot /reviewed/candidate
```

The planner itself reads files only, imports no kernel/runtime/provider
client, invokes no subprocess, and prints JSON. It has no publication mode.
It rejects stale/different observations, altered parent bytes, missing or
extra files, symlinks, source identity mismatch, altered modules, root shim,
or non-exact root metadata. The candidate must match the deterministic
archived-byte transform and its complete build-file closure.

The proposed diff covers only build files. Four non-build root files remain
byte-identical. Removing the misplaced nested metadata is explicitly a
`REVIEW_DELETE` operation, never deletion authorization. All before/after
SHA-256, lengths and Git blob IDs appear in the proposal, with inverse
rollback operations tied to the verified local parent. No actual v1 source
binding is emitted: that requires a qualified writer and separately reviewed
exact source/publication provenance. The current remote head is never asserted
fresh by an offline tool. Any provider movement requires a new observation
and reviewed plan; a later card-controller update cannot silently be used as
the old parent.

The retained card pin `6d546bfc6591b44ae5eb57d1209678454e52a3f5` remains
unchanged. A separate reviewed, authorized single-parent native commit,
publisher-emitted v1 binding, independent immutable full-tree readback and
exact revision admission must precede card or registry pin updates. No model
mirror, unrelated target, credential, visibility, spend, GPU or runtime
qualification is implied.
