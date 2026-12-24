# OpenVAF 23.5.0 with the three downstream patches, mirroring
# docker/toolchain/build-openvaf.sh. Built from an older nixpkgs because LLVM 16
# is no longer in the main pin; the Rust compiler is that nixpkgs' (container: 1.75).
{ lib, rustPlatform, fetchurl, llvmPackages_16, libxml2, zlib, zstd, libedit, ncurses
, lock, patchDir }:

let
  llvm = llvmPackages_16.llvm;
  expect = hash: file: ''
    echo "${hash}  ${file}" | sha256sum -c - >/dev/null \
      || { echo "error: OpenVAF digest mismatch for ${file}" >&2; exit 1; }
  '';
  prefix = "/opt/amsforge/tools/openvaf";
  src = fetchurl {
    name = "openvaf-${lock.commit}.tar.gz";
    url = lock.source_url;
    sha256 = lock.archive_sha256;
  };
in
rustPlatform.buildRustPackage {
  pname = "openvaf";
  version = lock.version;
  inherit src;

  # Crates are vendored from a committed copy of the upstream lock; its digest must
  # equal the pin in docker/toolchain.lock.json (checked again against the source in prePatch).
  cargoLock = {
    lockFile = assert builtins.hashFile "sha256" ./openvaf-Cargo.lock == lock.cargo_lock_sha256; ./openvaf-Cargo.lock;
    outputHashes = {
      "salsa-0.17.0-pre.2" = "sha256-6GssvV76lFr5OzAUekz2h6f82Tn7usz5E8MSZ5DmgJw=";
      "salsa-macros-0.17.0-pre.2" = "sha256-6GssvV76lFr5OzAUekz2h6f82Tn7usz5E8MSZ5DmgJw=";
    };
  };

  nativeBuildInputs = [ llvmPackages_16.clang llvmPackages_16.lld llvm.dev ];
  buildInputs = [ llvm libxml2 zlib zstd libedit ncurses ];

  LLVM_CONFIG = "${llvm.dev}/bin/llvm-config";
  CC = "clang";
  CXX = "clang++";
  # The nix clang wrapper adds -fPIC and similar flags, which clang rejects for the
  # windows-msvc ucrt object that openvaf/target/build.rs compiles.
  hardeningDisable = [ "all" ];
  CARGO_PROFILE_RELEASE_DEBUG = "0";
  CARGO_PROFILE_RELEASE_INCREMENTAL = "false";

  prePatch = ''
    ${expect lock.cargo_lock_sha256 "Cargo.lock"}
    ${expect lock.patch_sha256 "${patchDir}/openvaf-clang.patch"}
    ${expect lock.gvn_patch_sha256 "${patchDir}/openvaf-gvn-call-equality.patch"}
    ${expect lock.idt_patch_sha256 "${patchDir}/openvaf-idt-initial-condition.patch"}
    patch --batch --fuzz=0 -p1 -i ${patchDir}/openvaf-clang.patch
    patch --batch --fuzz=0 -p1 -i ${patchDir}/openvaf-gvn-call-equality.patch
    patch --batch --fuzz=0 -p1 -i ${patchDir}/openvaf-idt-initial-condition.patch
  '';

  cargoBuildFlags = [ "--bin" "openvaf" ];
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    cargo test --release --offline --locked -p mir_opt call_equality 2>&1 | tee $NIX_BUILD_TOP/gvn-tests.log
    runHook postCheck
  '';

  postInstall = ''
    p=$out${prefix}
    mkdir -p $p/bin $p/share
    mv $out/bin/openvaf $p/bin/openvaf
    rmdir $out/bin
    cp LICENSE Cargo.lock $p/share/
    cp -R copyright $p/share/
    cp ${patchDir}/openvaf-clang.patch ${patchDir}/openvaf-gvn-call-equality.patch ${patchDir}/openvaf-idt-initial-condition.patch $p/share/
    cp $NIX_BUILD_TOP/gvn-tests.log $p/share/gvn-tests.log
    [ "$($p/bin/openvaf --version)" = 'openvaf ${lock.version}' ]
  '';
}
