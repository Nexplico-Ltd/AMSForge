# libfst plus the AMSForge FST helpers, mirroring docker/toolchain/build-libfst.sh.
{ stdenv, fetchurl, zlib, python3, lock, helpers }:

let
  prefix = "/opt/amsforge/tools/fst";
in
stdenv.mkDerivation {
  pname = "amsforge-libfst";
  version = builtins.substring 0 7 lock.commit;
  src = fetchurl {
    name = "libfst-${lock.commit}.tar.gz";
    url = lock.source_url;
    sha256 = lock.archive_sha256;
  };
  nativeBuildInputs = [ python3 ];
  buildInputs = [ zlib ];
  dontConfigure = true;
  dontStrip = true;
  buildPhase = ''
    cd src
    $CC -O2 -g0 -D_GNU_SOURCE -DHAVE_FSEEKO -DHAVE_REALPATH -fPIC -shared \
      fstapi.c fastlz.c lz4.c -lz -Wl,-soname,libfst.so.1 -o libfst.so.1
    cd ..
  '';
  installPhase = ''
    p=$out${prefix}
    mkdir -p $p/lib $p/bin $p/share
    install -m755 src/libfst.so.1 $p/lib/libfst.so.1
    ln -sfn libfst.so.1 $p/lib/libfst.so
    $CC -O2 -g0 -D_GNU_SOURCE -I src ${helpers}/writer.c -L $p/lib '-Wl,-rpath,$ORIGIN/../lib' -lfst -o $p/bin/amsforge-fst-writer
    $CC -O2 -g0 -D_GNU_SOURCE -I src ${helpers}/reader.c -L $p/lib '-Wl,-rpath,$ORIGIN/../lib' -lfst -o $p/bin/amsforge-fst-read
    cp LICENSE $p/share/LICENSE
  '';
  # Identity records digests of the final binaries, so write it after fixup.
  postFixup = ''
    python3 ${./write-fst-identity.py} $out${prefix} ${builtins.toFile "libfst-lock.json" (builtins.toJSON lock)} ${helpers}
  '';
}
