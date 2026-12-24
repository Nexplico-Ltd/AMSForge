/* Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
 * 2.0. See LICENSE and NOTICE in the project root. */
/* Independent libfst reader: emits NDJSON without reading writer commands. */
#include <fstapi.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

static int failed = 0;
static void string(const char *text) {
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)text; *p; ++p) {
        if (*p == '"' || *p == '\\') printf("\\%c", *p);
        else if (*p < 32) printf("\\u%04x", *p);
        else putchar(*p);
    }
    putchar('"');
}

static void change(void *user, uint64_t time, fstHandle handle, const unsigned char *value) {
    (void)user;
    if (!value || !value[0] || value[1] || (value[0] != '0' && value[0] != '1' && value[0] != 'x')) {
        failed = 1; return;
    }
    printf("{\"kind\":\"value\",\"time\":%" PRIu64 ",\"handle\":%u,\"value\":\"%c\"}\n", time, handle, value[0]);
}

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: amsforge-fst-read FILE\n"); return 2; }
    fstReaderContext *ctx = fstReaderOpen(argv[1]);
    if (!ctx || !fstReaderGetMaxHandle(ctx) || !fstReaderGetValueChangeSectionCount(ctx)) {
        if (ctx) fstReaderClose(ctx);
        fprintf(stderr, "FST reader rejected incomplete input\n"); return 1;
    }
    printf("{\"kind\":\"header\",\"timescale_exponent\":%d,\"variables\":%" PRIu64 ",\"aliases\":%" PRIu64 "}\n",
        (int)fstReaderGetTimescale(ctx), fstReaderGetVarCount(ctx), fstReaderGetAliasCount(ctx));
    struct fstHier *hier;
    while ((hier = fstReaderIterateHier(ctx))) {
        if (hier->htyp == FST_HT_SCOPE) {
            printf("{\"kind\":\"scope\",\"name\":"); string(hier->u.scope.name); puts("}");
        } else if (hier->htyp == FST_HT_UPSCOPE) puts("{\"kind\":\"upscope\"}");
        else if (hier->htyp == FST_HT_VAR) {
            if (hier->u.var.length != 1) { failed = 1; break; }
            printf("{\"kind\":\"var\",\"handle\":%u,\"alias\":%s,\"name\":",
                hier->u.var.handle, hier->u.var.is_alias ? "true" : "false");
            string(hier->u.var.name); puts("}");
        }
    }
    fstReaderSetFacProcessMaskAll(ctx);
    if (!failed && !fstReaderIterBlocks(ctx, change, NULL, NULL)) failed = 1;
    if (fstReaderGetFseekFailed(ctx)) failed = 1;
    fstReaderClose(ctx);
    if (fflush(stdout) || ferror(stdout)) failed = 1;
    if (failed) { fprintf(stderr, "FST reader rejected unsupported or corrupt data\n"); return 1; }
    return 0;
}
