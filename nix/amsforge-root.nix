# An /opt/amsforge-style tree built from the nix tool outputs, with the toolchain
# record produced by the unchanged docker/toolchain.py. Files are copied (not linked
# out of the root) because the record rejects symlinks that leave the root.
{ runCommand, closureInfo, python3, ngspiceAmsforge, ngspiceBaseline, libfst, openvaf
, dockerDir, fstSources }:

let
  tools = [ ngspiceAmsforge ngspiceBaseline libfst openvaf ];
  closure = closureInfo { rootPaths = tools; };
in
runCommand "amsforge-root" { nativeBuildInputs = [ python3 ]; } ''
  root=$out/opt/amsforge
  mkdir -p $root/tools $root/toolchain
  for t in ngspice-storage:${ngspiceAmsforge} ngspice-baseline:${ngspiceBaseline} fst:${libfst} openvaf:${openvaf}; do
    cp -a ${"$"}{t#*:}/opt/amsforge/tools/${"$"}{t%%:*} $root/tools/
  done
  chmod -R u+w $root
  cp ${dockerDir}/ngspice/source.json $root/toolchain/ngspice-source.json
  cp ${dockerDir}/toolchain.lock.json $root/toolchain.lock.json
  # Package inventories: the nix store closure of the installed tools replaces the apt lists.
  sed 's|^/nix/store/||' ${closure}/store-paths > $root/toolchain/build-packages.txt
  cp $root/toolchain/build-packages.txt $root/toolchain/runtime-packages.txt
  # Native build inputs digest (same function the container build uses).
  ctx=$TMPDIR/context
  mkdir -p $ctx/native
  cp -r ${dockerDir} $ctx/docker
  cp -r ${fstSources} $ctx/native/fst
  chmod -R u+w $ctx
  python3 ${dockerDir}/toolchain.py input-digest --context $ctx > $root/toolchain/input-sha256.txt
  python3 ${dockerDir}/toolchain.py record --root $root --lock $root/toolchain.lock.json \
    --record $root/toolchain-record.json
''
