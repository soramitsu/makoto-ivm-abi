"""Replay the pinned C10 corpus or regenerate it with the upstream Rust ivm_abi."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REFERENCE = "a1fce15b3107a013076970f0cba0b91b6e4fe681"
FIXTURE = HERE / f"abi-{REFERENCE[:10]}.bin.gz"
HOSTS = HERE / f"profiles-{REFERENCE[:10]}.bin"
HOSTS_SHA256 = "888094e38a2e07a56f4691e677cc12d7a04f4ae23a1f0b370047240196d829f2"
# Commit the digest over the uncompressed stream. gzip implementations can differ.
SHA256 = "e5c3b34ef36129aab1c778c638309c307daccef1b195df062cf1bdad9905f98f"


def generate(source, legacy=False, **libraries):
    flags = ["--cfg", "legacy_baseline"] if legacy else []
    for name, library in libraries.items():
        dep = library.resolve(strict=True)
        flags += ["-L", f"dependency={dep.parent}", "--extern", f"{name}={dep}"]
    with tempfile.TemporaryDirectory() as work:
        oracle = Path(work) / "ivm-abi-reference"
        subprocess.run(["rustc", "--edition=2024", *flags, HERE / source, "-o", oracle],
                       check=True)
        return subprocess.check_output([oracle])


def baseline_case(root):
    frozen = json.loads((root / "frozen_values.json").read_bytes())
    abi = (root / "abi_v1.descriptor.bin").read_bytes()
    gas = (root / "gas_schedule_v1.descriptor.bin").read_bytes()
    host = (root / "host_profile_abi_v1.descriptor.bin").read_bytes()
    identity = bytes.fromhex(frozen["host_profile_abi_v1"]["definition_id"])
    if (len(abi), len(gas), len(host), len(identity)) != (131466, 9255, 114, 32):
        raise ValueError("wrong baseline descriptor lengths")
    return bytes([7, 0]) + abi + gas + host + identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kamotsu", required=True, type=Path)
    parser.add_argument("--ivm-abi-rlib", type=Path,
                        help="regenerate and compare the Rust vectors with the pinned corpus")
    parser.add_argument("--ivm-rlib", type=Path, help="Rust metering schedule provider")
    parser.add_argument("--rust-model-lib", type=Path, help="Rust runtime descriptor provider")
    parser.add_argument("--write-fixture", action="store_true",
                        help="write the current pinned vectors after the native comparison")
    parser.add_argument("--legacy-baseline", action="store_true",
                        help="use an archived Rust rlib for a separate 49-byte baseline comparison")
    parser.add_argument("--baseline-descriptors", type=Path,
                        help="archived crates/ivm/tests/fixtures/baseline_v1/descriptors directory")
    args = parser.parse_args()
    if bool(args.ivm_rlib) != bool(args.rust_model_lib):
        parser.error("--ivm-rlib and --rust-model-lib are required together")
    if args.legacy_baseline and args.ivm_rlib:
        parser.error("current host definitions require current profiles")
    if args.legacy_baseline and not args.ivm_abi_rlib:
        parser.error("--legacy-baseline requires an archived --ivm-abi-rlib")
    if args.write_fixture and (args.legacy_baseline or not args.ivm_abi_rlib):
        parser.error("--write-fixture requires a current --ivm-abi-rlib")

    hosts = b""
    if args.ivm_abi_rlib:
        vectors = generate("reference.rs", args.legacy_baseline, ivm_abi=args.ivm_abi_rlib)
    else:
        vectors = gzip.decompress(FIXTURE.read_bytes())
    if not args.legacy_baseline:
        if args.ivm_rlib:
            hosts = generate("host_profiles.rs", ivm=args.ivm_rlib,
                             iroha_data_model=args.rust_model_lib)
            if not args.write_fixture and hosts != HOSTS.read_bytes():
                raise ValueError("Rust host definitions changed")
        else:
            hosts = HOSTS.read_bytes()
        if hashlib.sha256(hosts).hexdigest() != HOSTS_SHA256:
            raise ValueError("host descriptor fixture differs from its pin")
        digest = hashlib.sha256(vectors).hexdigest()
        if digest != SHA256:
            raise ValueError(f"vector digest {digest} differs from the {REFERENCE} pin")
        if args.ivm_abi_rlib and not args.write_fixture:
            if vectors != gzip.decompress(FIXTURE.read_bytes()):
                raise ValueError("stored fixture differs from the regenerated Rust stream")

    subprocess.run([args.kamotsu.resolve(), "--package", HERE, "build"], check=True)
    extra = baseline_case(args.baseline_descriptors) if args.baseline_descriptors else b""
    peer = subprocess.run([HERE / "target/debug/abi_vectors"], input=vectors + hosts + extra,
                          env={**os.environ, "PATH": ""}, stdout=subprocess.PIPE)
    if peer.returncode:
        raise RuntimeError(f"native mismatch at case {peer.stdout.decode().strip()}")
    if args.write_fixture:
        FIXTURE.write_bytes(gzip.compress(vectors, mtime=0))
        if args.ivm_rlib:
            HOSTS.write_bytes(hosts)
    label = "legacy baseline" if args.legacy_baseline else f"C10 {REFERENCE[:10]}"
    print(f"Rust {label} vectors matched the checked native library.")


if __name__ == "__main__":
    main()
