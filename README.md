# IVM ABI for Makoto

This Kamotsu package implements fixed program headers, pointer envelopes and syscall number policies for Iroha. The reference for the current vectors is Rust `a1fce15b3107a013076970f0cba0b91b6e4fe681`. See [the header specification](https://github.com/hyperledger-iroha/iroha/blob/a1fce15b3107a013076970f0cba0b91b6e4fe681/specs/ivm_header.md) and [host selection](https://github.com/hyperledger-iroha/iroha/blob/a1fce15b3107a013076970f0cba0b91b6e4fe681/specs/runtime/ivm_host_profiles.md).

## Program headers

Callers select a profile from authenticated execution context. All three current profiles have a 48-byte ABI V1 header, version 1.1. The only mode bit is ZK, and the trace bound is nonzero exactly when that bit is set. The caller supplies gas. The image following the header is limited to 1 MiB.

| Profile | Additional rules |
| --- | --- |
| `C10AbiV1` | The ordinary program and contract profile. |
| `C10RuntimeLifecycle` | The lifecycle profile requires a selected contract with a `CNTR` section. |
| `C10GenericCarrier` | The carrier host requires a selected raw program without `CNTR` or `DBG1`. |

`program_header::inspect` validates a fixed header under the selected profile and returns the first Rust refusal class. On success it reports the metadata, length and presence of an immediate `CNTR` marker. Section, literal, opcode and execution checks belong to their respective admission and execution paths. `encode` emits the exact fixed header. It ignores the legacy vector-length argument for C10.

`program_header::of_abi_hash` recognizes only the three current hashes. `program_header::declared` provides the same lookup for bytes 16 through 47 of an artifact. This offline hint can succeed even if the magic is wrong. Never use it to choose an execution profile or retry a refusal under another profile.

`ivm_host_profile::compile` produces the selected 114-byte canonical host descriptor and its runtime DefinitionId. The descriptor pairs the ABI hash with the independently pinned gas schedule hash. The ordinary C10 host has ID `760210315e58ed221f03d578b1dd3bc932eceedba6fd330f59989d6400fb3643`. Compiling this identity confers no permission to advertise the host.

## Pointer envelopes and syscall policy

`pointer_abi::open` authenticates a canonical V1 pointer envelope and returns the kind and payload range. `open_range` takes an envelope within a larger immutable image and returns an absolute range. `encode` writes the big-endian type ID, version, big-endian payload length, original payload and marked Iroha digest. `allowed` accepts only `NoritoBytes` in the generic carrier and all 18 production types in the other profiles. Pointee decoding and VM memory checks belong to the consuming host.

`baseline_surface::allows_for_profile` applies the selected syscall number policy. Ordinary and lifecycle programs share the 243 registered numbers and the 31 contract-only restrictions. The generic carrier admits only `STATE_GET`, `STATE_SET`, `STATE_DEL`, `INPUT_PUBLISH_TLV` and `ALLOC`. Artifact shape, invocation capabilities, metering and execution are separate checks.

The [host inventory](src/baseline_surface.spec.mkt) compares Rust's ordinary C10 declarations and metering selectors. Its execution column describes the earlier Makoto baseline engine. C10 execution and validator admission require their own comparisons.

## Verification

The [pinned fixture](conformance/abi-a1fce15b31.bin.gz) contains the exact byte stream from [the Rust oracle](conformance/reference.rs). Replay it using the checked native library.

```sh
"$KAMOTSU" --package . test --native
python3 conformance/compare.py --kamotsu "$KAMOTSU"
```

To compare freshly generated vectors, use the toolchain that built both Rust libraries. The checker compares the decompressed streams byte for byte and checks the recorded SHA-256. Pass `--write-fixture` to regenerate the compressed file after the native comparison. A new reference requires reviewing the ABI hashes, revision and stream digest in the same change.

```sh
python3 conformance/compare.py --kamotsu "$KAMOTSU" --ivm-abi-rlib "$IVM_ABI_RLIB" \
    --ivm-rlib "$IVM_RLIB" --rust-model-lib "$RUST_MODEL_RLIB"
python3 conformance/compare_host_registry.py --iroha "$IROHA_TREE" --ivm-rlib "$IVM_RLIB"
```

The [Rust host comparison](conformance/host_profiles.rs) uses `libivm` and `libiroha_data_model` to regenerate [12 host vectors](conformance/profiles-a1fce15b31.bin). Each profile has one exact descriptor and three re-encoded variants with a changed version, ABI hash or gas schedule. Omitting both libraries replays these vectors offline.

The ABI fixture covers 881 Rust cases, including 42 accepted and 399 refused headers. It checks profile discovery, stale and cross-profile hashes, shifted fields, failure precedence, truncation, image and trace bounds, pointer kinds, policy and malformed envelopes. Each profile also checks both contract and generic policies for every number from zero through the first gap after the final assigned number, plus `u32::MAX`. To refresh the declaration table use `--write` on the registry checker. Review handler coverage and the documented bounds separately.

## Archived baseline

The earlier 49-byte `BaselineAbiV1` profile remains available by explicit selection for historical inputs. It encodes a vector length of 0 through 64 and recognizes ZK and VECTOR bits. The header parser accepts the encoded cycle count. The separate `baseline_header_policy` requires a positive budget. `baseline_cycle_limits` takes cycles, the node ceiling and fuel in Rust argument order.

Use `--legacy-baseline` with a compatible archived Rust rlib for the older header and cycle policy. The optional `--baseline-descriptors` argument accepts the archived `crates/ivm/tests/fixtures/baseline_v1/descriptors` directory. It checks the three originals and a one-byte alteration of each through `baseline_surface::authenticate`.

## License

Apache License 2.0.
