# IVM ABI for Makoto

This Kamotsu package implements the fixed program-header and pointer-envelope boundaries from Hyperledger Iroha's `ivm_abi` crate. Callers select an Iroha Virtual Machine profile from authenticated execution context before inspecting any program bytes. The ABI version is 1 for all four profiles.

## Program headers

`program_header::inspect` checks the original artifact prefix in the selected profile, returning the first Rust header failure class. On success it reports the metadata, fixed header length, logical vector length and presence of the immediate `CNTR` marker. Contract-section decoding, literal and opcode checks, manifest binding, limits on execution and running instructions have their own admission paths. `encode` emits the selected engine's exact header bytes from metadata.

| Profile | Header | Mode and cycle rules |
| --- | --- | --- |
| Baseline ABI V1 | 49 bytes, including a vector length of 0–64 | ZK and VECTOR bits are recognized. The header parser accepts the encoded cycle count. The separate baseline Core policy requires a positive count. |
| C10 ABI V1 | 48 bytes | The ZK bit requires a nonzero trace bound. A program without ZK has a zero bound. |
| C10 runtime lifecycle | 48 bytes | The C10 header selects the runtime lifecycle ABI hash. |
| C10 generic carrier | 48 bytes | The C10 header selects the restricted carrier ABI hash. |

Each profile checks its own 32-byte ABI descriptor hash. Both layouts cap bytes after the fixed header at 1 MiB. `baseline_header_policy` and `baseline_cycle_limits` expose the separate baseline Core checks. The latter takes cycles, the node ceiling, and fuel, in Rust argument order.

## Pointer envelopes

`pointer_abi::open` authenticates a canonical V1 pointer envelope and returns the kind and payload range. `open_range` checks an exact nested envelope and returns its absolute payload offset in the original image. `encode` writes the big-endian type ID, version, big-endian payload length, exact bytes and marked Iroha digest. The package recognizes all 18 production pointer types. `allowed` applies the independently selected host profile. The generic carrier admits only `NoritoBytes`. The other named profiles allow the complete production pointer table. Pointee-specific decoding and VM memory access belong to the consuming host.

`read_header` reads the seven-byte V1 header inside a caller-specified range. It returns the raw type ID and declared payload length for gas quotation. The VM checks the pointer's ownership, the type required by the call and the declared extent. It then reserves gas and authenticates the complete envelope. A valid header can precede a malformed or truncated payload.

## Verification

The package depends on Makoto's `byteorder` and `iroha_crypto` packages. Supply a compiled `ivm_abi` rlib from the Iroha source revision to run the Rust differential.

```sh
kamotsu test --native
python3 conformance/compare.py --kamotsu "$(command -v kamotsu)" --ivm-abi-rlib "$IVM_ABI_RLIB"
```

The reference program invokes the stock encoders, profile-selected header parser, separate baseline admission routines, pointer codec and policy check. The corpus covers unknown and wrong-profile hashes, refusal order, truncated and oversized artifacts, vector and cycle boundaries, every pointer kind, digest mutation, reserved IDs, inconsistent lengths and trailing data.

For baseline pointers, the comparison checks lookup and policy for all 65,536 wire IDs and tests each assigned kind with a valid envelope, a changed payload and a wrong version. The IVM package's host differential exercises the separately metered guest memory boundary.

## License

Apache License 2.0.


## Baseline syscall admission

`baseline_surface::allows(number, contract)` selects from the 243 registered ABI v1 syscall numbers and applies the additional contract-less program restrictions. `baseline_surface::authenticate(abi, gas, host)` checks the original baseline ABI, gas schedule and framed host descriptor. It returns the host definition ID bound by the runtime selection. Host execution, permissions and metering still require their respective handlers.

The Rust comparison exercises all 66,092 syscall numbers through the last assigned number and its first gap for both program types. Pass `--baseline-descriptors <iroha>/crates/ivm/tests/fixtures/baseline_v1/descriptors` to `conformance/compare.py` to check the three original descriptors and a one-byte change to each.
