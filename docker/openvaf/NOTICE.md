# OpenVAF Patch Attribution and License Notices

The OpenVAF patches in `docker/toolchain/` modify source code licensed under the GNU General Public
License, version 3 (GPL-3.0), and contain upstream lines. **These three patches are distributed under
GPL-3.0, not under the project's Apache-2.0 license.** The upstream license text is reproduced
unchanged in [COPYING](COPYING).

Upstream source: `dwarning/OpenVAF`, version 23.5.0, revision
`2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f`. The archive and patch SHA-256 values are in
[`toolchain.lock.json`](../toolchain.lock.json).

| Patch | Modified upstream file | Origin | Added |
| --- | --- | --- | --- |
| `openvaf-clang.patch` | `openvaf/target/build.rs` | Reproduces the build change of the [IIC-OSIC-TOOLS build script](https://github.com/iic-jku/IIC-OSIC-TOOLS/blob/2025.01/_build/images/openvaf/scripts/install.sh) | 2026-10-04 |
| `openvaf-gvn-call-equality.patch` | `openvaf/mir_opt/src/global_value_numbering.rs`; adds `call_equality_tests.rs` | Written for AMSForge | 2026-10-23 |
| `openvaf-idt-initial-condition.patch` | `openvaf/hir_lower/src/expr.rs` | Written for AMSForge | 2026-12-19 |

On 2026-12-24 the repository owner confirmed that the two patches marked "Written for AMSForge" were
written for this project, and approved GPL-3.0 for all three patches.

AMSForge runs the resulting compiler as a separate program. The wheel and sdist contain neither
OpenVAF nor these patches, and no container image is published. Anyone who redistributes an
image built from these files must meet the GPL-3.0 source requirements for OpenVAF.
