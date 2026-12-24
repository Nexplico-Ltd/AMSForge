/* Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
 * Test-only observer included into a temporary diagnostic native source copy.
 * This file is never compiled into the production library.
 */
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "ngspice/smpdefs.h"

static unsigned char *af_saved_state;
static size_t af_saved_size;
static int af_force_retry;
static int af_retry_waiting;
static int af_consumptions;

static void
af_discontinuity_observe(CKTcircuit *ckt, const char *stage, int before)
{
    size_t state_bytes = (size_t)ckt->CKTnumStates * sizeof(double);
    size_t rhs_bytes = ((size_t)SMPmatSize(ckt->CKTmatrix) + 1) * sizeof(double);
    size_t total = sizeof(double);
    size_t offset = 0;
    int i, unchanged = 1;
    double *rhs[] = { ckt->CKTrhs, ckt->CKTrhsOld, ckt->CKTrhsSpare };
    unsigned char *data;
    for (i = 0; i <= ckt->CKTmaxOrder + 1; ++i)
        if (ckt->CKTstates[i]) total += state_bytes;
    for (i = 0; i < 3; ++i)
        if (rhs[i]) total += rhs_bytes;
    data = malloc(total);
    if (!data) abort();
    memcpy(data, &ckt->CKTtime, sizeof(double));
    offset += sizeof(double);
    for (i = 0; i <= ckt->CKTmaxOrder + 1; ++i) {
        if (ckt->CKTstates[i]) {
            memcpy(data + offset, ckt->CKTstates[i], state_bytes);
            offset += state_bytes;
        }
    }
    for (i = 0; i < 3; ++i) {
        if (rhs[i]) {
            memcpy(data + offset, rhs[i], rhs_bytes);
            offset += rhs_bytes;
        }
    }
    if (before) {
        free(af_saved_state);
        af_saved_state = data;
        af_saved_size = total;
        return;
    }
    unchanged = af_saved_size == total && !memcmp(af_saved_state, data, total);
    printf("AMSFORGE_DISCONTINUITY_OBSERVER %s unchanged=%d order=%d pending=%d bytes=%lu\n",
        stage, unchanged, ckt->CKTorder, ckt->CKTexternalPending, (unsigned long)total);
    free(data);
    free(af_saved_state);
    af_saved_state = NULL;
    af_saved_size = 0;
}
