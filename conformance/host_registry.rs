//! Read both stock ABI lists and the structured argument declarations.
use ivm::{SyscallPolicy, host::abi_v1_host_syscall_metering_registry, syscalls};
include!(concat!(
    env!("IROHA_TREE"),
    "/crates/ivm_abi/src/syscalls_doc_gen.rs"
));

fn main() {
    let calls = syscalls::abi_syscall_list();
    let registry = abi_v1_host_syscall_metering_registry();
    assert_eq!(calls.len(), registry.len());
    assert_eq!(calls.len(), DOCS.len());
    for (&number, rule) in calls.iter().zip(registry) {
        assert_eq!(number, rule.number);
        assert!(syscalls::is_syscall_allowed(SyscallPolicy::AbiV1, number));
        let generic = syscalls::is_generic_program_syscall_allowed(SyscallPolicy::AbiV1, number);
        let name = syscalls::syscall_name(number).unwrap();
        let doc = DOCS.iter().find(|doc| doc.number == number).unwrap();
        println!(
            "{number:X}\t{name}\t{generic}\t{}\t{:?}\t{:?}\t{:?}\t{:?}\t{}",
            doc.args,
            rule.metering,
            rule.quote_strategy,
            rule.formula,
            rule.parameters,
            rule.minimum_gas
        );
    }
}
