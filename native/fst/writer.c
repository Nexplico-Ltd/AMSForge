/* Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
 * 2.0. See LICENSE and NOTICE in the project root. */
/* Bounded private protocol: tab fields, UTF-8 names encoded as hexadecimal. */
#include <fstapi.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define LINE_LIMIT (1024 * 1024)
#define HANDLE_LIMIT 1000000
static char line[LINE_LIMIT + 2];

static int number(const char *text, uint64_t *value) {
    if (!text || !*text) return 0;
    for (const char *p = text; *p; ++p) if (*p < '0' || *p > '9') return 0;
    errno = 0;
    char *end;
    *value = strtoull(text, &end, 10);
    return errno == 0 && *end == 0;
}

static int digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

static char *name(const char *hex) {
    size_t size = strlen(hex);
    if (!size || size % 2) return NULL;
    char *result = malloc(size / 2 + 1);
    if (!result) return NULL;
    for (size_t i = 0; i < size; i += 2) {
        int a = digit(hex[i]), b = digit(hex[i + 1]);
        if (a < 0 || b < 0 || (a == 0 && b < 2)) { free(result); return NULL; }
        result[i / 2] = (char)((a << 4) | b);
    }
    result[size / 2] = 0;
    return result;
}

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: amsforge-fst-writer OUTPUT\n"); return 2; }
    struct stat existing;
    if (!lstat(argv[1], &existing) || errno != ENOENT) {
        fprintf(stderr, "FST output must be new\n"); return 1;
    }
    fstWriterContext *ctx = NULL;
    fstHandle *handles = NULL;
    uint64_t count = 0, declared = 0, previous = 0, values = 0;
    unsigned depth = 0;
    int timed = 0, closed = 0, failed = 0;
    while (fgets(line, sizeof(line), stdin)) {
        size_t length = strlen(line);
        if (!length || length > LINE_LIMIT || line[length - 1] != '\n' || closed) { failed = 1; break; }
        line[--length] = 0;
        char *parts[6];
        size_t fields = 0;
        char *cursor = line;
        do {
            if (fields == 6) { failed = 1; break; }
            parts[fields++] = cursor;
            char *tab = strchr(cursor, '\t');
            if (!tab) break;
            *tab = 0;
            cursor = tab + 1;
        } while (1);
        if (failed) break;
        if (!strcmp(parts[0], "header")) {
            if (ctx || fields != 3 || !number(parts[2], &count) || count < 1 || count > HANDLE_LIMIT) { failed = 1; break; }
            errno = 0;
            char *end;
            long exponent = strtol(parts[1], &end, 10);
            if (errno || !*parts[1] || *end || exponent < -128 || exponent > 127) { failed = 1; break; }
            handles = calloc((size_t)count + 1, sizeof(*handles));
            if (!handles) { failed = 1; break; }
            ctx = fstWriterCreate(argv[1], 1);
            if (!ctx) { failed = 1; break; }
            fstWriterSetDate(ctx, "1970-01-01T00:00:00Z");
            fstWriterSetVersion(ctx, "AMSForge FST 1.0");
            fstWriterSetTimescale(ctx, (int)exponent);
            fstWriterSetPackType(ctx, FST_WR_PT_LZ4);
            fstWriterSetParallelMode(ctx, 0);
            fstWriterSetRepackOnClose(ctx, 0);
        } else if (!ctx) { failed = 1; break; }
        else if (!strcmp(parts[0], "scope")) {
            if (timed || fields != 2 || depth >= 128) { failed = 1; break; }
            char *decoded = name(parts[1]);
            if (!decoded) { failed = 1; break; }
            fstWriterSetScope(ctx, FST_ST_VCD_MODULE, decoded, NULL);
            free(decoded); ++depth;
        } else if (!strcmp(parts[0], "upscope")) {
            if (timed || fields != 1 || !depth) { failed = 1; break; }
            fstWriterSetUpscope(ctx); --depth;
        } else if (!strcmp(parts[0], "var")) {
            uint64_t id, alias;
            if (timed || fields != 4 || !number(parts[1], &id) || !number(parts[3], &alias)
                || id < 1 || id > count || alias > count || (alias && (alias != id || !handles[alias]))
                || (!alias && handles[id])) { failed = 1; break; }
            char *decoded = name(parts[2]);
            if (!decoded) { failed = 1; break; }
            fstHandle handle = fstWriterCreateVar(ctx, FST_VT_VCD_REG, FST_VD_IMPLICIT, 1, decoded,
                                                  alias ? handles[alias] : 0);
            free(decoded);
            if (!handle) { failed = 1; break; }
            if (!alias) { handles[id] = handle; ++declared; }
        } else if (!strcmp(parts[0], "time")) {
            uint64_t time;
            if (fields != 2 || depth || declared != count || !number(parts[1], &time)
                || (timed && time <= previous)) { failed = 1; break; }
            fstWriterEmitTimeChange(ctx, time); previous = time; timed = 1;
        } else if (!strcmp(parts[0], "value")) {
            uint64_t id;
            if (!timed || fields != 3 || !number(parts[1], &id) || id < 1 || id > count || !handles[id]
                || strlen(parts[2]) != 1 || !strchr("01x", parts[2][0])) { failed = 1; break; }
            fstWriterEmitValueChange(ctx, handles[id], parts[2]);
            if (++values % 4096 == 0) fstWriterFlushContext(ctx);
        } else if (!strcmp(parts[0], "close")) {
            if (fields != 1 || depth || !timed || declared != count) { failed = 1; break; }
            closed = 1;
        } else { failed = 1; break; }
        if (fstWriterGetFseekFailed(ctx) || fstWriterGetDumpSizeLimitReached(ctx)) { failed = 1; break; }
    }
    if (ferror(stdin) || !closed) failed = 1;
    if (ctx) {
        fstWriterFlushContext(ctx);
        if (fstWriterGetFseekFailed(ctx)) failed = 1;
        fstWriterClose(ctx);
    }
    free(handles);
    if (!failed) {
        int descriptor = open(argv[1], O_RDONLY | O_NOFOLLOW);
        if (descriptor < 0) failed = 1;
        else { if (fsync(descriptor)) failed = 1; close(descriptor); }
    }
    if (failed) {
        if (ctx) unlink(argv[1]);
        fprintf(stderr, "FST writer rejected input or could not finish output\n");
        return 1;
    }
    return 0;
}
