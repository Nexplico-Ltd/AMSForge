# Unpatched ngspice at the pinned upstream commit: executable and shared library,
# mirroring docker/toolchain/build-ngspice-baseline.sh.
{ lib, stdenv, fetchurl, autoconf, automake, libtool, bison, flex, pkg-config, suitesparse
, lock }:

let
  prefix = "/opt/amsforge/tools/ngspice-baseline";
  flags = "--without-x --with-readline=no --enable-xspice --enable-osdi --enable-klu";
in
stdenv.mkDerivation {
  pname = "ngspice-baseline";
  version = "44.2-${builtins.substring 0 7 lock.commit}";
  src = fetchurl {
    name = "ngspice-${lock.commit}.tar.gz";
    url = lock.source_url;
    sha256 = lock.archive_sha256;
  };
  nativeBuildInputs = [ autoconf automake libtool bison flex pkg-config ];
  buildInputs = [ suitesparse ];
  CFLAGS = "-O2 -g0";
  enableParallelBuilding = true;
  dontStrip = true;
  preConfigure = "./autogen.sh";
  configurePhase = ''
    runHook preConfigure
    srcdir=$PWD
    for mode in executable shared; do
      mkdir "../build-$mode"
      ( cd "../build-$mode"
        extra=; [ "$mode" = shared ] && extra=--with-ngshared
        "$srcdir/configure" --prefix=${prefix} ${flags} $extra )
    done
    runHook postConfigure
  '';
  buildPhase = ''
    for mode in executable shared; do make -C "../build-$mode" -j$NIX_BUILD_CORES; done
  '';
  installPhase = ''
    for mode in executable shared; do make -C "../build-$mode" install DESTDIR=$out; done
    mkdir -p $out${prefix}/share
    cp COPYING $out${prefix}/share/COPYING
  '';
}
