//! Emit the release's C10 descriptors and distinct but well-formed alternatives.
use iroha_data_model::runtime::definition::{DefinitionDescriptorV1, HostProfileDescriptorV1};
use ivm::IvmProfileId;
use std::io::{self, Write};

fn main() {
    let mut out = io::stdout().lock();
    for profile in IvmProfileId::IMPLEMENTED {
        let id = match profile {
            IvmProfileId::C10_ABI_V1 => 1,
            IvmProfileId::C10_RUNTIME_LIFECYCLE => 2,
            IvmProfileId::C10_GENERIC_CARRIER => 3,
        };
        let current = HostProfileDescriptorV1 {
            abi_version: 1,
            abi_hash: profile.abi_hash(),
            metering: ivm::gas::schedule_hash().into(),
        };
        let selected = DefinitionDescriptorV1::HostProfile(current).id().unwrap();
        for mutation in 0..4 {
            let mut candidate = current;
            match mutation {
                0 => (),
                1 => candidate.abi_version += 1,
                2 => candidate.abi_hash[0] ^= 1,
                _ => candidate.metering[0] ^= 1,
            }
            let descriptor = DefinitionDescriptorV1::HostProfile(candidate);
            let frame = descriptor.canonical_bytes().unwrap();
            assert_eq!(frame.len(), 114);
            let identity = descriptor.id().unwrap();
            out.write_all(&[8, id, u8::from(identity == selected)])
                .unwrap();
            out.write_all(&frame).unwrap();
            out.write_all(&identity.0).unwrap();
        }
    }
}
