"""Check the ABI specification against the selected stock release's two registries."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SPEC = HERE.parent / "src/baseline_surface.spec.mkt"
MARKER = "// Generated ABI v1 declaration and metering table\n"

# Keep reviewed execution coverage separate from Rust admission. Explicit ranges ensure
# a new allocation requires classification even when it occupies a formerly empty hole.
FAMILIES = {
    "Control": "0-4",
    "Accounts and domains": "10-1a",
    "Assets": "20-2c",
    "Permissions": "30-37",
    "Lifecycle": "40-47 a3 a9-aa",
    "State": "50-52 10031-10038",
    "Values": "56 5c-5f 77 10026 10028 10050-10053",
    "JSON": "57-58 79-7d 80-83 1004e 10160-10162 10166-10167",
    "Schema": "59-5b",
    "Proofs and VRF": "60-64 66-67 7e f6",
    "Crypto": "90-9a fc",
    "Ledger access": "a0-a2 a5-a7 f9 10000-10002 10006-10008",
    "Context": "a4 a8 10020-10025 10027",
    "AXT": "b0-b3 b5",
    "Escrow": "b8-be",
    "SoraCloud": "c0-c4 c8-c9",
    "Memory and output": "e0 f0 f5 fe",
    "Private inputs and witnesses": "f1 f4 f7-f8 fa fd ff",
    "Int": "10100-1011a",
    "Decimal": "10120-10130",
    "Quantity": "10140-10150",
    "Asset controls": "10200-10202 10220-1022a",
    "Recovery": "10210-10213",
}
# Reviewed against ivm baseline_run, baseline_host and contract_run. This is deliberately
# independent of the upstream registry and must change when a handler reaches dispatch.
EXECUTED = (
    "1-2 4 13 50-52 56-58 5c-5f 77 79-7d 80-83 90 92-9a a4 a8 e0 f0 f5 f9 fc fe "
    "10020-10028 10031-10033 10037-10038 1004e 10050-10053 10100-1011a 10120-10130 10140-10150 10160-10162 10166-10167"
)


def numbers(ranges):
    for token in ranges.split():
        bounds = token.split("-")
        yield from range(int(bounds[0], 16), int(bounds[-1], 16) + 1)


def inventory(lines):
    families = {}
    for family, ranges in FAMILIES.items():
        for number in numbers(ranges):
            if number in families:
                raise ValueError(f"duplicate family for {number:#x}")
            families[number] = family
    implemented = set(numbers(EXECUTED))
    if implemented - families.keys():
        raise ValueError("execution coverage includes an unknown call")
    rows = []
    generic_count = 0
    for line in lines:
        number, name, generic, args, debit, quote, formula, params, floor = line.split("\t")
        n = int(number, 16)
        family = families.pop(n)
        if generic not in ("true", "false"):
            raise ValueError(generic)
        generic_count += int(generic == "true")
        policy = "CG" if generic == "true" else "C"
        status = "run" if n in implemented else "admit"
        args = args.replace("|", r"\|")
        rows.append(f"| {n:#x} | {name} | {family} | {policy} | {status} | `{args}` "
                    f"| {debit} / {quote} / {formula} / {params} / {floor} |")
    if families:
        raise ValueError(f"registry lacks {sorted(families)}")
    summary = []
    for family, ranges in FAMILIES.items():
        calls = set(numbers(ranges))
        summary.append(f"| {family} | {len(calls)} | {len(calls & implemented)} "
                       f"| {len(calls - implemented)} |")
    print(f"{len(rows)} contract, {generic_count} generic, {len(implemented)} executing, "
          f"{len(rows) - len(implemented)} admission only")
    body = [
        f"{len(rows)} contract numbers, {generic_count} also generic.",
        "",
        "| Family | Registered | Run | Admit only |",
        "| --- | ---: | ---: | ---: |",
        *summary,
        f"| Total | {len(rows)} | {len(implemented)} | {len(rows) - len(implemented)} |",
        "",
        "| Number | Name | Family | Policy | Makoto | Arguments | Gas |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *rows,
    ]
    return MARKER + "".join(("// " + line).rstrip() + "\n" for line in body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iroha", required=True, type=Path)
    parser.add_argument("--ivm-rlib", required=True, type=Path)
    parser.add_argument("--write", action="store_true", help="regenerate the specification table")
    args = parser.parse_args()
    dep = args.ivm_rlib.resolve(strict=True)
    env = dict(os.environ, IROHA_TREE=str(args.iroha.resolve(strict=True)))
    with tempfile.TemporaryDirectory() as work:
        binary = Path(work) / "registry"
        subprocess.run(["rustc", "--edition=2024", "-L", f"dependency={dep.parent}",
                        "--extern", f"ivm={dep}", HERE / "host_registry.rs", "-o", binary],
                       env=env, check=True)
        listing = subprocess.check_output([binary], text=True).splitlines()
    original = SPEC.read_text()
    if original.count(MARKER) != 1:
        raise ValueError("Expected exactly one generated table marker")
    prefix = original.split(MARKER)[0].rstrip()
    updated = prefix + "\n\n" + inventory(listing)
    if args.write:
        SPEC.write_text(updated)
    elif original != updated:
        raise SystemExit("ABI inventory differs from the selected registry")
    print("ABI inventory matches stock policy, declarations and metering registry")


if __name__ == "__main__":
    main()
