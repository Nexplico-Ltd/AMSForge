# Patched ngspice 44.2 shared library. Hashes and flags come from
# docker/ngspice/source.json, the same lock the container build verifies.
{ lib, stdenv, fetchurl, autoconf, automake, libtool, bison, flex, pkg-config
, suitesparse, python3, lock, srcDir }:

let
  # Order matches docker/ngspice/build.sh.
  patches = [
    { file = "reset-save-none.patch"; key = "patch_sha256"; }
    { file = "external-discontinuity.patch"; key = "discontinuity_patch_sha256"; }
    { file = "crossing-refinement.patch"; key = "crossing_patch_sha256"; }
    { file = "source-cross.patch"; key = "source_cross_patch_sha256"; }
  ];
  checkPatch = p: ''
    echo "${lock.${p.key}}  ${srcDir}/${p.file}" | sha256sum -c - >/dev/null \
      || { echo "error: ngspice ${p.file} digest does not match source lock" >&2; exit 1; }
  '';
  applyPatch = p: "patch --batch --fuzz=0 -p1 -i ${srcDir}/${p.file}\n";
  prefix = "/opt/amsforge/tools/ngspice-storage";
in
stdenv.mkDerivation {
  pname = "ngspice-amsforge";
  version = "44.2-80d22fc";

  src = fetchurl {
    name = "ngspice-${lock.upstream_revision}.tar.gz";
    url = lock.source_url;
    sha256 = lock.source_archive_sha256;
  };

  nativeBuildInputs = [ autoconf automake libtool bison flex pkg-config python3 ];
  buildInputs = [ suitesparse ];

  postUnpack = lib.concatMapStrings checkPatch patches;
  # Patches are applied by hand with --fuzz=0, exactly like build.sh (the stdenv patchPhase runs these hooks).
  prePatch = lib.concatMapStrings applyPatch patches;

  preConfigure = "./autogen.sh";
  CFLAGS = lock.cflags;
  enableParallelBuilding = true;
  dontStrip = true;
  installFlags = [ "DESTDIR=$(out)" ];
  # Keep the frozen configure prefix; stage it below $out.
  configurePhase = ''
    runHook preConfigure
    ./configure --prefix=${prefix} ${lib.escapeShellArgs (lib.filter (a: !(lib.hasPrefix "--prefix=" a)) lock.configure_args)}
    runHook postConfigure
  '';

  postInstall = ''
    mkdir -p $out${prefix}/share
    cp COPYING $out${prefix}/share/ngspice-COPYING
  '';

  # Manifests record the digest of the final (post-fixup) binary.
  postFixup = ''
    python3 ${./write-manifests.py} \
      "$out${prefix}/lib/libngspice.so" ${srcDir}/source.json ${srcDir}/reset-save-none.patch
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    python3 ${srcDir}/qualify-source-cross.py \
      "$(readlink -f "$out${prefix}/lib/libngspice.so")" ${srcDir}/source.json
  '';
}
