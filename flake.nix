{
  description = "AMSForge pinned toolchain (ADR-037)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6";
  # LLVM 16 (required by OpenVAF 23.5.0) was removed from the main pin.
  inputs.nixpkgs-llvm16.url = "github:NixOS/nixpkgs/b134951a4c9f3c995fd7be05f3243f8ecd65d798";

  outputs = { self, nixpkgs, nixpkgs-llvm16 }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      ngspiceDir = ./docker/ngspice;
      # One interpreter for the shell and for the toolchain record, so the recorded
      # python_binary matches what `toolchain.py verify-record` sees in the shell.
      pythonEnv = pkgs.python312.withPackages (ps: [ ps.lark ps.pyyaml ps.pytest ps.setuptools ps.pip ps.wheel ]);
      toolchainLock = builtins.fromJSON (builtins.readFile ./docker/toolchain.lock.json);
      ngspiceLock = builtins.fromJSON (builtins.readFile ./docker/ngspice/source.json);
    in {
      packages.${system} = {
        ngspice-amsforge = pkgs.callPackage ./nix/ngspice-amsforge.nix {
          lock = ngspiceLock;
          srcDir = ngspiceDir;
        };
        ngspice-baseline = pkgs.callPackage ./nix/ngspice-baseline.nix {
          lock = toolchainLock.ngspice;
        };
        libfst = pkgs.callPackage ./nix/libfst.nix {
          lock = toolchainLock.libfst;
          helpers = ./native/fst;
        };
        openvaf = nixpkgs-llvm16.legacyPackages.${system}.callPackage ./nix/openvaf.nix {
          lock = toolchainLock.openvaf;
          patchDir = ./docker/toolchain;
        };
        amsforge-root = pkgs.callPackage ./nix/amsforge-root.nix {
          ngspiceAmsforge = self.packages.${system}.ngspice-amsforge;
          ngspiceBaseline = self.packages.${system}.ngspice-baseline;
          libfst = self.packages.${system}.libfst;
          openvaf = self.packages.${system}.openvaf;
          python3 = pythonEnv;
          dockerDir = ./docker;
          fstSources = ./native/fst;
        };
        # Tool root laid out like /opt/amsforge/tools (see AMSFORGE_TOOLS).
        amsforge-tools = pkgs.runCommand "amsforge-tools" { } ''
          mkdir -p $out
          ln -s ${self.packages.${system}.ngspice-amsforge}/opt/amsforge/tools/ngspice-storage $out/ngspice-storage
          ln -s ${self.packages.${system}.ngspice-baseline}/opt/amsforge/tools/ngspice-baseline $out/ngspice-baseline
          ln -s ${self.packages.${system}.libfst}/opt/amsforge/tools/fst $out/fst
          ln -s ${self.packages.${system}.openvaf}/opt/amsforge/tools/openvaf $out/openvaf
        '';
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          pythonEnv
          pkgs.gcc
          pkgs.git
        ];
        shellHook = ''
          export AMSFORGE_TOOLS=${self.packages.${system}.amsforge-tools}
          export PATH="$AMSFORGE_TOOLS/openvaf/bin:$AMSFORGE_TOOLS/fst/bin:$AMSFORGE_TOOLS/ngspice-baseline/bin:$PATH"
          export AMSFORGE_NGSPICE_SHARED_LIBRARY="$AMSFORGE_TOOLS/ngspice-storage/lib/libngspice.so"
          export AMSFORGE_NGSPICE_BASELINE_LIBRARY="$AMSFORGE_TOOLS/ngspice-baseline/lib/libngspice.so"
          export OMP_NUM_THREADS=1
          # Runtime provenance in the container's field formats (ADR-037): the nix root
          # stands in for the image, and its toolchain record (which binds every tool
          # file checksum) provides the digest.
          export AMSFORGE_ROOT=${self.packages.${system}.amsforge-root}/opt/amsforge
          export AMSFORGE_RUNTIME_PROFILE=amsforge-nix
          export AMSFORGE_BASE_IMAGE="nix:nixpkgs-${nixpkgs.rev or "unlocked"}+llvm16-${nixpkgs-llvm16.rev or "unlocked"}"
          export AMSFORGE_BASE_IMAGE_DIGEST="sha256:$(sha256sum "$AMSFORGE_ROOT/toolchain-record.json" | cut -d' ' -f1)"
          export AMSFORGE_REVISION="$(git rev-parse HEAD 2>/dev/null || echo 'unresolved: no git revision')"
          if [ -z "$(git status --porcelain 2>/dev/null)" ]; then
            export AMSFORGE_SOURCE_DIRTY_STATE=clean
          else
            export AMSFORGE_SOURCE_DIRTY_STATE=dirty
          fi
          export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
        '';
      };
    };
}
