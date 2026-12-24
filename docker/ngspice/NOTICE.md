# ngspice Patch Attribution and License Notices

AMSForge's original contributions in `reset-save-none.patch`,
`external-discontinuity.patch`, and `crossing-refinement.patch` are covered by
the project's [Apache-2.0 license](../../LICENSE) and [notice](../../NOTICE).
On 2026-10-10, the repository owner confirmed that these patches were
authored for AMSForge.

The patches modify upstream ngspice code and contain upstream context.
Retain the following upstream notices with the patch files. The AMSForge
license does not replace the terms applying to upstream material.

## Pinned upstream license

Source: ngspice team's [COPYING](https://github.com/imr/ngspice/blob/80d22fc802557f8068d83637be905e1536e1c2a4/COPYING).
Its SHA-256 is `df9e98a686fad462feeff23d780d733bce3d615e351938ac86ef8119d707da20`.
The following Modified BSD section is reproduced unchanged. The source
licensing document identifies itself as [CC-BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); this reproduced
excerpt retains that attribution and document license.

```text
Copyright 1985 - 2018, Regents of the University of California and others

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
this list of conditions and the following disclaimer in the documentation
and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
contributors may be used to endorse or promote products derived from this
software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```

## Touched-file notices

The following leading comments are reproduced unchanged from source revision
`80d22fc802557f8068d83637be905e1536e1c2a4`. All eight file hashes were
checked against the [third-party inventory](../../docs/release/third-party-inventory.md).
None of these paths is a license exception listed by the pinned `COPYING`.

### `src/frontend/misccoms.c`

```c
/**********
Copyright 1990 Regents of the University of California.  All rights reserved.
Author: 1985 Wayne A. Christopher, U. C. Berkeley CAD Group
**********/
```

### `src/frontend/outitf.c`

```c
/**********
Copyright 1990 Regents of the University of California.  All rights reserved.
Author: 1988 Wayne A. Christopher, U. C. Berkeley CAD Group
Modified: 2000 AlansFixes, 2013/2015 patch by Krzysztof Blaszkowski
**********/
```

### `src/frontend/outitf.h`

```c
/*************
 * Header file for outitf.c
 * 1999 E. Rouat
 ************/
```

### `src/include/ngspice/cktdefs.h`

```c
/*
 * Copyright (c) 1985 Thomas L. Quarles
 * Modified 1999 Paolo Nenzi - Removed non STDC definitions
 * Modified 2000 AlansFixes
 */
```

### `src/include/ngspice/sharedspice.h`

```c
/* header file for shared ngspice */
/* Copyright 2021-2024 Holger Vogt */
/* Modified BSD license */
```

### `src/sharedspice.c`

```c
/* Copyright 2013 - 2019 Holger Vogt
 *
 * Modified BSD license
 */
```

### `src/spicelib/analysis/dctran.c`

```c
/**********
Copyright 1990 Regents of the University of California.  All rights reserved.
Author: 1985 Thomas L. Quarles
Modified: 2000  AlansFixes
Modified: 2023 XSPICE breakpoint fix for shared ngspice by Vyacheslav Shevchuk
**********/
```

### `src/spicelib/devices/cktinit.c`

```c
/**********
Copyright 1990 Regents of the University of California.  All rights reserved.
Author: 1985 Thomas L. Quarles
Modifed: 2000 AlansFixes
**********/
```

## Source cross extension

The original AMSForge additions in `source-cross.patch` were created on
2026-10-13 under the project Apache-2.0 license. This patch modifies the same
upstream `cktdefs.h`, `sharedspice.h`, `sharedspice.c`, and `dctran.c` files whose
notices are retained above. Their upstream licensing terms continue to apply.
