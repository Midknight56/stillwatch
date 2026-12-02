/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Read fields from the private room file without changing it.
 */
#ifndef SW_SETTINGS_H
#define SW_SETTINGS_H

#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

struct sw_json {
    const char *start, *end;
};

static inline const char *sw_json_space(const char *p)
{
    return p + strspn(p, " \t\r\n");
}

static inline const char *sw_json_string(const char *p)
{
    for (++p; *p; ++p) {
        if (*p == '"')
            return p + 1;
        if ((unsigned char)*p < 32)
            return NULL;
        if (*p == '\\') {
            ++p;
            if (!*p || !strchr("\"\\/bfnrtu", *p))
                return NULL;
            if (*p == 'u') {
                if (strspn(p + 1, "0123456789abcdefABCDEF") < 4)
                    return NULL;
                p += 4;
            }
        }
    }
    return NULL;
}

static inline const char *sw_json_number(const char *p)
{
    const char *digits = "0123456789";
    if (*p == '-') ++p;
    if (*p == '0') {
        ++p;
    } else {
        size_t length = strspn(p, digits);
        if (!length) return NULL;
        p += length;
    }
    if (*p == '.') {
        size_t length = strspn(++p, digits);
        if (!length) return NULL;
        p += length;
    }
    if (*p == 'e' || *p == 'E') {
        ++p;
        if (*p == '+' || *p == '-') ++p;
        size_t length = strspn(p, digits);
        if (!length) return NULL;
        p += length;
    }
    return p;
}

static inline const char *sw_json_value(const char *p, unsigned depth)
{
    if (depth > 32) return NULL;
    if (*p == '"') return sw_json_string(p);
    if (!strncmp(p, "true", 4) || !strncmp(p, "null", 4)) return p + 4;
    if (!strncmp(p, "false", 5)) return p + 5;
    if (*p != '{' && *p != '[') return sw_json_number(p);

    bool object = *p == '{';
    char close = object ? '}' : ']';
    p = sw_json_space(p + 1);
    if (*p == close) return p + 1;
    for (;;) {
        if (object) {
            if (*p != '"' || !(p = sw_json_string(p))) return NULL;
            p = sw_json_space(p);
            if (*p != ':') return NULL;
            p = sw_json_space(p + 1);
        }
        p = sw_json_value(p, depth + 1);
        if (!p) return NULL;
        p = sw_json_space(p);
        if (*p == close) return p + 1;
        if (*p != ',') return NULL;
        p = sw_json_space(p + 1);
    }
}

/* The setup writer uses literal ASCII field names. Only look at direct children. */
static inline struct sw_json sw_json_field(struct sw_json object, const char *name)
{
    struct sw_json result = {0};
    if (!object.start || *object.start != '{') return result;
    const size_t length = strlen(name);
    const char *p = sw_json_space(object.start + 1);
    while (*p != '}') {
        const char *key = p + 1;
        const char *quote = sw_json_string(p) - 1;
        p = sw_json_space(sw_json_space(quote + 1) + 1);
        const char *end = sw_json_value(p, 0);
        if ((size_t)(quote - key) == length && !memcmp(key, name, length))
            result = (struct sw_json){p, end};
        p = sw_json_space(end);
        if (*p == ',') p = sw_json_space(p + 1);
    }
    return result;
}

/* The launcher runs the C programs in the web data directory. */
static inline char *sw_room_read(void)
{
    enum { ROOM_LIMIT = 128 * 1024 };
    int fd = open("room.json", O_RDONLY | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0) return NULL;
    struct stat info;
    if (fstat(fd, &info) || !S_ISREG(info.st_mode) || info.st_size > ROOM_LIMIT) {
        close(fd);
        return NULL;
    }
    FILE *file = fdopen(fd, "r");
    if (!file) {
        close(fd);
        return NULL;
    }
    char *data = malloc(ROOM_LIMIT + 1);
    if (data) {
        size_t count = fread(data, 1, ROOM_LIMIT + 1, file);
        if (count > ROOM_LIMIT || ferror(file) || memchr(data, '\0', count)) {
            free(data);
            data = NULL;
        } else {
            data[count] = '\0';
        }
    }
    fclose(file);
    return data;
}

static inline struct sw_json sw_room_setup(const char *data, const char *section)
{
    if (!data) return (struct sw_json){0};
    const char *start = sw_json_space(data);
    const char *end = sw_json_value(start, 0);
    if (!end || *sw_json_space(end)) return (struct sw_json){0};
    struct sw_json setup = sw_json_field((struct sw_json){start, end}, "stillwatch_web");
    return sw_json_field(setup, section);
}

#endif
