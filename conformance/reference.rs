//! Original Rust IVM ABI operations provide both the inputs and expected acceptance classes.
use ivm_abi::{
    IvmProfileId, VMError, VmTrap,
    metadata::ProgramMetadata,
    pointer_abi::{self, PointerType},
};
use std::io::{self, Write};
#[cfg(legacy_baseline)]
use {ivm_abi::baseline, std::num::NonZeroU64};

#[cfg(legacy_baseline)]
fn profile_id(p: IvmProfileId) -> u8 {
    assert_eq!(p, IvmProfileId::BASELINE_ABI_V1);
    0
}

#[cfg(not(legacy_baseline))]
fn profile_id(p: IvmProfileId) -> u8 {
    match p {
        IvmProfileId::C10_ABI_V1 => 1,
        IvmProfileId::C10_RUNTIME_LIFECYCLE => 2,
        IvmProfileId::C10_GENERIC_CARRIER => 3,
    }
}

fn encoded(m: &ProgramMetadata, p: IvmProfileId, _vector: u8) -> Vec<u8> {
    #[cfg(legacy_baseline)]
    return m.encode_for_profile(p, _vector);
    #[cfg(not(legacy_baseline))]
    return m.encode_for_profile(p);
}

fn meta(v: &ProgramMetadata) -> Vec<u8> {
    let mut b = vec![v.version_major, v.version_minor, v.mode, v.abi_version];
    b.extend(v.max_cycles.to_le_bytes());
    b
}
fn err(e: VMError) -> u8 {
    match e {
        VMError::Trap(VmTrap::InvalidMetadata) => 1,
        VMError::Trap(VmTrap::UnsupportedProgramVersion { .. }) => 2,
        VMError::Trap(VmTrap::UnsupportedProgramFeatureBits { .. }) => 3,
        VMError::Trap(VmTrap::UnsupportedProgramAbiVersion { .. }) => 4,
        #[cfg(legacy_baseline)]
        VMError::Trap(VmTrap::ProgramVectorLengthTooLarge { .. }) => 5,
        VMError::Trap(VmTrap::MissingMaxCycles) => 6,
        VMError::Trap(VmTrap::MaxCyclesWithoutZk { .. }) => 7,
        VMError::Trap(VmTrap::ArtifactAbiHashMismatch { .. }) => 8,
        other => panic!("unmapped actual Rust refusal: {other:?}"),
    }
}
struct Cases {
    bytes: Vec<u8>,
    count: usize,
    valid_headers: usize,
    refused_headers: usize,
}
impl Cases {
    fn start(&mut self, op: u8, profile: u8) {
        self.bytes.extend([op, profile]);
        self.count += 1;
    }
    fn len(&mut self, n: usize) {
        self.bytes.extend(u32::try_from(n).unwrap().to_le_bytes());
    }
    fn header(&mut self, id: u8, p: IvmProfileId, b: &[u8], used: usize) {
        let mut actual = b.to_vec();
        actual.resize(used, 0);
        self.start(1, id);
        self.len(used);
        let prefix = b.len().min(used);
        self.len(prefix);
        self.bytes.extend(&b[..prefix]);
        #[cfg(not(legacy_baseline))]
        self.bytes
            .push(IvmProfileId::declared(&actual).map(profile_id).unwrap_or(0));
        match ProgramMetadata::parse_header_for_profile(&actual, p) {
            Err(e) => {
                self.refused_headers += 1;
                self.bytes.push(err(e));
            }
            Ok(h) => {
                self.valid_headers += 1;
                #[cfg(legacy_baseline)]
                let vector = h.vector_length();
                #[cfg(not(legacy_baseline))]
                let vector = 0;
                let len = h.header_len();
                let m = ProgramMetadata {
                    version_major: actual[4],
                    version_minor: actual[5],
                    mode: actual[6],
                    max_cycles: u64::from_le_bytes(actual[len - 41..len - 33].try_into().unwrap()),
                    abi_version: actual[len - 33],
                };
                self.bytes.extend([
                    0,
                    len as u8,
                    vector,
                    u8::from(h.declares_contract_interface()),
                ]);
                self.bytes.extend(meta(&m));
            }
        }
    }
    fn encode(&mut self, id: u8, p: IvmProfileId, m: &ProgramMetadata, vector: u8) -> Vec<u8> {
        let b = encoded(m, p, vector);
        self.start(2, id);
        self.bytes.extend(meta(m));
        self.bytes.extend([vector, b.len() as u8]);
        self.bytes.extend(&b);
        b
    }
    fn pointer(&mut self, id: u8, p: IvmProfileId, data: &[u8]) {
        self.start(3, id);
        self.len(data.len());
        self.bytes.extend(data);
        match pointer_abi::validate_tlv_bytes(data) {
            Err(_) => self.bytes.push(0),
            Ok(t) => {
                self.bytes.extend([
                    1,
                    t.type_id_raw() as u8,
                    u8::from(pointer_abi::is_type_allowed_for_policy(
                        p.policy(),
                        t.type_id,
                    )),
                ]);
                self.len(t.payload.len());
            }
        }
    }
    #[cfg(legacy_baseline)]
    fn baseline_policy(&mut self, m: &ProgramMetadata, vector: u8) {
        self.start(4, 0);
        self.bytes.extend(meta(m));
        self.bytes.push(vector);
        let failure = baseline::validate_header_policy(m, vector)
            .err()
            .map(|e| format!("{e:?}"));
        let tag = match failure.as_deref() {
            None => 0,
            Some(s) if s.starts_with("UnsupportedVersion") => 2,
            Some(s) if s.starts_with("UnsupportedFeatureBits") => 3,
            Some(s) if s.starts_with("UnsupportedAbiVersion") => 4,
            Some(s) if s.starts_with("VectorLengthTooLarge") => 5,
            Some("MissingMaxCycles") => 6,
            other => panic!("{other:?}"),
        };
        self.bytes.push(tag);
    }
}
fn main() {
    #[cfg(legacy_baseline)]
    let profiles = [IvmProfileId::BASELINE_ABI_V1];
    #[cfg(not(legacy_baseline))]
    let profiles = IvmProfileId::IMPLEMENTED;
    let mut c = Cases {
        bytes: vec![],
        count: 0,
        valid_headers: 0,
        refused_headers: 0,
    };
    for p in profiles {
        let id = profile_id(p);
        for (major, minor, mode, cycles, abi, vector) in [
            (1, 1, 0, 0, 1, 0),
            (1, 1, 0, 1, 1, 0),
            (1, 1, 1, 0, 1, 0),
            (1, 1, 1, 55, 1, 0),
            (1, 1, 1, u64::MAX, 1, 0),
            (1, 1, 2, 0, 1, 64),
            (1, 1, 3, u64::MAX, 1, 64),
            (1, 1, 0, 0, 1, 65),
            (1, 1, 0, 0, 1, 255),
            (1, 1, 128, 100, 0, 65),
            (0, 1, 128, 100, 0, 65),
            (1, 0, 128, 100, 0, 65),
            (1, 1, 0, 100, 0, 65),
            (1, 1, 1, 0, 2, 255),
            (8, 9, 255, 0, 255, 255),
        ] {
            let m = ProgramMetadata {
                version_major: major,
                version_minor: minor,
                mode,
                max_cycles: cycles,
                abi_version: abi,
            };
            let mut raw = c.encode(id, p, &m, vector);
            c.header(id, p, &raw, raw.len());
            #[cfg(legacy_baseline)]
            c.baseline_policy(&m, vector);
            let tail = raw.len() - 1;
            raw[tail] ^= 1;
            c.header(id, p, &raw, raw.len());
        }
        let m = ProgramMetadata::default_for(1, 1, 1);
        let raw = encoded(&m, p, 0);
        #[cfg(not(legacy_baseline))]
        {
            let mut shifted = raw.clone();
            shifted.insert(7, 0);
            c.header(id, p, &shifted, shifted.len());
            // Previous C10 hashes and the legacy baseline must never select a current profile.
            for stale in [
                "bdd5188fba28f664a4c672746934450ef1aa4a2e53fe3f3a5433ea0ff73dd849",
                "76f057f25a3ba9a1525dc9b066de73c982f49c2ffd8180e65ddaeeb64d3515af",
                "38889ce907d4b14738330e40bbe7d4e9d3ddce95b7869ca0bb5b65da410e4023",
                "7531b45dd9d79aabc3a0f64ab30a053af847dfe248078cff839ab2e14e3261a7",
            ] {
                let mut header = raw.clone();
                for (i, b) in header[16..48].iter_mut().enumerate() {
                    *b = u8::from_str_radix(&stale[2 * i..2 * i + 2], 16).unwrap();
                }
                c.header(id, p, &header, 48);
                c.header(id, p, &header, 48 + 1048577);
            }
        }
        for end in 0..raw.len() {
            c.header(id, p, &raw, end);
        }
        for other in profiles {
            let bytes = encoded(&m, other, 0);
            c.header(id, p, &bytes, bytes.len());
        }
        for marker in [
            b"CNTR".as_slice(),
            b"CNT",
            b" cntr",
            b"LTLB",
            b"DBG1",
            b"CNTR\0\xff",
        ] {
            let mut bytes = raw.clone();
            bytes.extend(marker);
            c.header(id, p, &bytes, bytes.len());
        }
        for n in [1048575, 1048576, 1048577] {
            c.header(id, p, &raw, raw.len() + n);
        }
        for index in 0..raw.len() {
            let mut wrong = raw.clone();
            wrong[index] ^= 0x80;
            c.header(id, p, &wrong, wrong.len());
        }
        for &kind in PointerType::all() {
            let payload = vec![kind as u8; (kind as usize * 67) % 521];
            let wire = pointer_abi::encode_tlv(kind, &payload).unwrap();
            c.pointer(id, p, &wire);
        }
        for n in [0, 1, 127, 128, 129, 511, 1024, 4096] {
            let original = pointer_abi::encode_tlv(PointerType::NoritoBytes, &vec![42; n]).unwrap();
            c.pointer(id, p, &original);
            for i in [0, 2, 3, 6, 7, original.len() - 1] {
                let mut w = original.clone();
                w[i] ^= 0x80;
                c.pointer(id, p, &w);
            }
            for invalid in [0u16, 12, 20, 0x0ffe, 0xffff] {
                let mut w = original.clone();
                w[..2].copy_from_slice(&invalid.to_be_bytes());
                c.pointer(id, p, &w);
            }
            let mut w = original.clone();
            w.push(0);
            c.pointer(id, p, &w);
            c.pointer(id, p, &original[..original.len() - 1]);
        }
    }
    for used in [0, u16::MAX as usize] {
        let data = [0; 39];
        let id = profile_id(profiles[0]);
        c.pointer(id, profiles[0], &data[..used.min(data.len())]);
    }
    #[cfg(legacy_baseline)]
    for (cycles, fuel, ceiling) in [
        (0, 1, 1),
        (1, 1, 1),
        (2, 1, 1),
        (3, 4, 2),
        (u64::MAX, u64::MAX, u64::MAX),
    ] {
        let m = ProgramMetadata {
            max_cycles: cycles,
            ..ProgramMetadata::default_for(1, 1, 1)
        };
        let result = baseline::validate_cycle_limits(
            &m,
            NonZeroU64::new(ceiling).unwrap(),
            NonZeroU64::new(fuel).unwrap(),
        );
        let tag = match result {
            Ok(_) => 0,
            Err(e) => {
                let text = format!("{e:?}");
                if text.starts_with("MissingMaxCycles") {
                    2
                } else if text.starts_with("MaxCyclesExceedsFuel") {
                    3
                } else if text.starts_with("MaxCyclesExceedsUpperBound") {
                    4
                } else {
                    panic!("{e:?}")
                }
            }
        };
        c.start(5, 0);
        for n in [cycles, fuel, ceiling] {
            c.bytes.extend(n.to_le_bytes());
        }
        c.bytes.push(tag);
    }
    // Exercise every assigned and unassigned number through the upper boundary.
    let end = ivm_abi::syscalls::abi_syscall_list()
        .last()
        .copied()
        .unwrap()
        + 2;
    for p in profiles {
        let id = profile_id(p);
        c.start(6, id);
        c.len(end as usize);
        for number in (0..end).chain([u32::MAX]) {
            let contract = ivm_abi::syscalls::is_syscall_allowed(p.policy(), number);
            let generic = ivm_abi::syscalls::is_generic_program_syscall_allowed(p.policy(), number);
            c.bytes.push(u8::from(contract) | (u8::from(generic) << 1));
        }
    }
    eprintln!(
        "{end} syscall numbers plus u32::MAX in contract and generic mode on {} profiles",
        profiles.len()
    );
    eprintln!(
        "{} original Rust ABI cases including {} accepted and {} refused headers",
        c.count, c.valid_headers, c.refused_headers
    );
    io::stdout().lock().write_all(&c.bytes).unwrap();
}
