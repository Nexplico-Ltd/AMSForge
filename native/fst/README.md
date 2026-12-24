# Headless FST adapters

The writer calls pinned libfst directly. It consumes a bounded internal tab-field
protocol, with UTF-8 hierarchy names encoded as lowercase hexadecimal bytes:

```text
header<TAB>timescale_exponent<TAB>unique_signal_count
scope<TAB>hex_name
var<TAB>logical_handle<TAB>hex_name<TAB>alias_handle_or_zero
upscope
time<TAB>unsigned_64_bit_timestamp
value<TAB>logical_handle<TAB>0_or_1_or_x
close
```

An alias uses its existing logical handle in both handle fields. Declare all
signals and close all scopes before timestamps. Times strictly increase; values
at each time are already projected to the final committed value by the exporter.
The helper permits at most one million handles, 128 scope levels, and 1 MiB per
command. It refuses existing outputs. Failed invocations remove their own output.

The reader independently uses libfst hierarchy and value callbacks to emit
NDJSON. It accepts the scalar binary/unknown encoding used here. No intermediate
VCD, GUI, new parser dependency, or parallel writer is involved. Headers use a
fixed date/version, compression is LZ4, and the writer requests a context flush
every 4096 values without changing time. Gzip authoritative records are separate.

Build with `sh docker/toolchain/build-libfst.sh`. The default prefix is
`/opt/amsforge/tools/fst`; `AMSFORGE_FST_PREFIX` supports an isolated test prefix.
`AMSFORGE_FST_SOURCE_ARCHIVE` may supply a local archive, still checked against
the lock. Installed component identity hashes both helpers, library, notices,
and helper sources. Upstream MIT and bundled compression notices are retained
in `share/LICENSE`.
