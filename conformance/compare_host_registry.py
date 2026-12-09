"""Check the ABI specification against the selected stock release's two registries."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SPEC = HERE.parent / "src/baseline_surface.spec.mkt"
MARKER = "// ABI v1 host inventory\n"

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
    "1-2 13 50-52 56-58 5c-5f 77 79-7d 80-83 90 92-9a a4 a8 e0 f0 f5 f9 fc fe "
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
        "The ABI number policy permits C (contract) and, where marked G, generic programs.",
        "Each invocation still needs a valid artifact, access classification, context and funding.",
        "Arguments follow the stock syscall declarations. & denotes a pointer, ? an optional",
        "operand and - an empty argument list. The gas column gives the exact registry selectors",
        "for debit lifecycle, quote strategy, preparation formula, schedule parameter family and",
        "minimum reserve. Resolve them against the authenticated gas schedule and actual operands.",
        "The minimum alone cannot price a call. Reserved debits the quote before execution and",
        "refunds unused gas on success. ReserveAvailable takes the remaining balance subject to",
        "the call minimum. Staged numeric calls debit validation, arithmetic and publication as",
        "they proceed. AllocationExtent rounds to ABI words. GrowHeapPages charges per page.",
        "ByteLinear uses the call-specific operand and output extents. ConservativeEnvelope",
        "uses the configured input and output multipliers. LedgerQueryV1 prices query work",
        "and emitted results. StateCount charges 16 plus the prefix frame and one plus physical",
        "UTF-8 bytes per examined position. StateScan also charges schema, namespace, cursor",
        "and output frame bytes. The framed gas descriptor fixes the rates and hard bounds.",
        "",
        "Makoto run means a handler is reachable in ivm baseline_run within its documented bounds.",
        "admit means number admission only. The status is a reviewed dispatch inventory, independent",
        "of the stock comparison. It covers VM handlers, not peer admission or a validator capability.",
        "In particular COMMIT_OUTPUT is generic here, authority uses a bound Ed25519 key, deployed",
        "identity requires its context, and scalar GET/SET/DEL require a bound nominal record",
        "(Int, Decimal, Quantity, Bool, String, bytes, Name or Unit, at most 1,024 bytes).",
        "HAS/LEN use a selected scalar original. COUNT needs the complete visible text prefix.",
        "SCAN supports read-only Boolean-key maps with scalar values and both merged positions.",
        "BUILD_PATH_KEY_NORITO authenticates Boolean keys. REGISTER_ACCOUNT requires explicit",
        "owner support and a signed wildcard write. It queues up to 32 Single Ed25519 registrations.",
        "GET_ACCOUNT_BALANCE uses one authenticated global holding and a bound query decision.",
        "JSON_GET_NFT_ID defers punycode labels for full IDNA validation.",
        "JSON account calls need the bound I105 network and a Single Ed25519 controller.",
        "JSON_BUILD supports nested containers with Bool, Int, Decimal, Quantity, String and Name",
        "leaves. VALUE_ENCODE and VALUE_TO_STRING use those scalar kinds. DECODE_ARGUMENT_RECORD",
        "opens one to sixteen Boolean fields. All have finite workspace and defer wider schemas.",
        "See ivm contract_run and baseline_host for additional bounds.",
        "",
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
    prefix = original.split(MARKER)[0].rstrip()
    updated = prefix + "\n\n" + inventory(listing)
    if args.write:
        SPEC.write_text(updated)
    elif original != updated:
        raise SystemExit("ABI inventory differs from the selected registry")
    print("ABI inventory matches stock policy, declarations and metering registry")


if __name__ == "__main__":
    main()
