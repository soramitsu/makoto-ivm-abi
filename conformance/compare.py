"""Compare the checked native ABI surface with the original Rust crate selected by the caller."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kamotsu", required=True, type=Path)
    parser.add_argument("--ivm-abi-rlib", required=True, type=Path,
                        help="libivm_abi from the Iroha revision being qualified")
    args = parser.parse_args()
    dep = args.ivm_abi_rlib.resolve(strict=True)
    subprocess.run([args.kamotsu.resolve(), "--package", HERE, "build"], check=True)
    with tempfile.TemporaryDirectory() as work:
        oracle = Path(work) / "ivm-abi-reference"
        subprocess.run(["rustc", "--edition=2024", "-L", f"dependency={dep.parent}", "--extern",
                        f"ivm_abi={dep}", HERE / "reference.rs", "-o", oracle], check=True)
        originals = subprocess.run([oracle], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        peer = subprocess.run([HERE / "target/debug/abi_vectors"], input=originals.stdout,
                              env={**os.environ, "PATH": ""}, stdout=subprocess.PIPE)
        if peer.returncode:
            raise RuntimeError(f"native mismatch at case {peer.stdout.decode().strip()}")
        print(f"{originals.stderr.decode().strip()} matched the checked native library.")


if __name__ == "__main__":
    main()
