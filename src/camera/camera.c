/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <poll.h>
#include <semaphore.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#include "clock.h"
#include "sw_msgs.h"

#define SLOT_SIZE (sizeof(struct sw_frame) + SW_FRAME_CAPACITY)
#define CAMERA_TIMEOUT_MS 3000
#define MAX_HEADERS 64
#define MAX_BOUNDARY 70

_Static_assert(sizeof(struct sw_frame) <= _POSIX_PIPE_BUF, "whole pipe note");

struct camera_url {
    char host[256];
    char authority[264];
    char port[6];
    const char *path;
};

struct stream {
    int fd;
    unsigned char buffer[16384];
    size_t offset;
    size_t end;
};

struct publisher {
    struct sw_frame *slot;
    sem_t *lock;
    uint32_t seq;
    int notes;
};

static void make_pipe(const char *name)
{
    if (mkfifo(name, 0600) < 0 && errno != EEXIST) {
        perror(name);
        exit(1);
    }
}

static int scripted_camera(void)
{
    make_pipe(SW_FRAME_FIFO);
    make_pipe("trigger");
    int frames = open(SW_FRAME_FIFO, O_WRONLY);
    if (frames < 0) { perror(SW_FRAME_FIFO); return 1; }
    uint32_t seq = 0;
    for (;;) {
        FILE *trigger = fopen("trigger", "r");
        if (!trigger) { perror("trigger"); return 1; }
        char line[32];
        while (fgets(line, sizeof(line), trigger)) {
            struct sw_frame note = {
                .h = {sizeof(note), SW_FRAME, SW_VERSION, ++seq, sw_now_ms()}
            };
            if (write(frames, &note, sizeof(note)) != sizeof(note)) {
                perror("frame note"); return 1;
            }
        }
        if (ferror(trigger)) { perror("trigger read"); return 1; }
        fclose(trigger);
    }
}

static int decimal(const char *text, unsigned limit, unsigned *value)
{
    unsigned number = 0;
    if (!*text)
        return 0;
    for (; *text; ++text) {
        if (*text < '0' || *text > '9')
            return 0;
        unsigned digit = (unsigned)(*text - '0');
        if (number > limit / 10 || (number == limit / 10 && digit > limit % 10))
            return 0;
        number = number * 10 + digit;
    }
    *value = number;
    return 1;
}

static int parse_url(const char *text, struct camera_url *url)
{
    if (strncmp(text, "http://", 7))
        return 0;
    const char *authority = text + 7;
    for (const unsigned char *p = (const unsigned char *)authority; *p; ++p) {
        if (*p <= ' ' || *p >= 127 || *p == '#' || *p == '\\')
            return 0;
    }
    const char *path = strchr(authority, '/');
    const char *end = path ? path : authority + strlen(authority);
    size_t length = (size_t)(end - authority);
    if (!length || length >= sizeof(url->authority) ||
        memchr(authority, '@', length) || memchr(authority, '?', length))
        return 0;
    memcpy(url->authority, authority, length);
    url->authority[length] = '\0';

    const char *host = authority;
    const char *host_end;
    const char *port;
    if (*host == '[') {
        ++host;
        host_end = memchr(host, ']', (size_t)(end - host));
        if (!host_end)
            return 0;
        port = host_end + 1;
    } else {
        host_end = memchr(host, ':', length);
        if (!host_end)
            host_end = end;
        port = host_end;
    }
    length = (size_t)(host_end - host);
    if (!length || length >= sizeof(url->host))
        return 0;
    memcpy(url->host, host, length);
    url->host[length] = '\0';
    strcpy(url->port, "80");
    if (port != end) {
        length = (size_t)(end - port - 1);
        if (*port != ':' || length >= sizeof(url->port))
            return 0;
        memcpy(url->port, port + 1, length);
        url->port[length] = '\0';
        unsigned number;
        if (!decimal(url->port, 65535, &number) || !number)
            return 0;
    }
    url->path = path ? path : "/";
    return 1;
}

static int wait_for_io(int fd, short event)
{
    struct pollfd poll_fd = {.fd = fd, .events = event};
    int result;
    do {
        result = poll(&poll_fd, 1, CAMERA_TIMEOUT_MS);
    } while (result < 0 && errno == EINTR);
    return result > 0 && (poll_fd.revents & event);
}

static int connect_camera(const struct camera_url *url)
{
    struct addrinfo hints = {
        .ai_family = AF_UNSPEC, .ai_socktype = SOCK_STREAM, .ai_flags = AI_NUMERICSERV
    };
    struct addrinfo *addresses;
    if (getaddrinfo(url->host, url->port, &hints, &addresses))
        return -1;
    int fd = -1;
    for (struct addrinfo *a = addresses; a; a = a->ai_next) {
        fd = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (fd < 0)
            continue;
        if (fcntl(fd, F_SETFL, O_NONBLOCK) == 0) {
            if (connect(fd, a->ai_addr, a->ai_addrlen) == 0)
                break;
            if (errno == EINPROGRESS && wait_for_io(fd, POLLOUT)) {
                int error;
                socklen_t length = sizeof(error);
                if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &length) == 0 && !error)
                    break;
            }
        }
        close(fd);
        fd = -1;
    }
    freeaddrinfo(addresses);
    return fd;
}

static int send_request(int fd, const struct camera_url *url)
{
    char request[1024];
    int size = snprintf(request, sizeof(request),
                        "GET %s HTTP/1.0\r\nHost: %s\r\n"
                        "Accept: multipart/x-mixed-replace\r\nConnection: close\r\n\r\n",
                        url->path, url->authority);
    if (size < 0 || (size_t)size >= sizeof(request))
        return 0;
    for (int sent = 0; sent < size;) {
        ssize_t count = send(fd, request + sent, (size_t)(size - sent), 0);
        if (count > 0)
            sent += (int)count;
        else if (count < 0 && errno == EINTR)
            continue;
        else if (count >= 0 || (errno != EAGAIN && errno != EWOULDBLOCK) ||
                 !wait_for_io(fd, POLLOUT))
            return 0;
    }
    return 1;
}

static int fill(struct stream *stream)
{
    if (stream->offset < stream->end)
        return 1;
    for (;;) {
        ssize_t count = recv(stream->fd, stream->buffer, sizeof(stream->buffer), 0);
        if (count > 0) {
            stream->offset = 0;
            stream->end = (size_t)count;
            return 1;
        }
        if (count < 0 && errno == EINTR)
            continue;
        if (count >= 0 || (errno != EAGAIN && errno != EWOULDBLOCK) ||
            !wait_for_io(stream->fd, POLLIN))
            return 0;
    }
}

static int read_line(struct stream *stream, char *line, size_t capacity)
{
    size_t size = 0;
    while (fill(stream)) {
        unsigned char byte = stream->buffer[stream->offset++];
        if (byte == '\n') {
            if (size && line[size - 1] == '\r')
                --size;
            line[size] = '\0';
            return 1;
        }
        if (byte == 0 || size == capacity - 1)
            break;
        line[size++] = (char)byte;
    }
    return 0;
}

static int read_payload(struct stream *stream, unsigned char *jpeg, size_t length)
{
    while (length) {
        if (!fill(stream))
            return 0;
        size_t count = stream->end - stream->offset;
        if (count > length)
            count = length;
        memcpy(jpeg, stream->buffer + stream->offset, count);
        stream->offset += count;
        jpeg += count;
        length -= count;
    }
    return 1;
}

static char *header(char *line, const char *name)
{
    size_t length = strlen(name);
    if (strncasecmp(line, name, length) || line[length] != ':')
        return NULL;
    char *value = line + length + 1;
    value += strspn(value, " \t");
    char *end = value + strlen(value);
    while (end > value && (end[-1] == ' ' || end[-1] == '\t'))
        --end;
    *end = '\0';
    return value;
}

static int boundary_from_type(const char *value, char *boundary)
{
    static const char mime[] = "multipart/x-mixed-replace";
    size_t length = sizeof(mime) - 1;
    if (strncasecmp(value, mime, length))
        return 0;
    const char *param = value + length;
    param += strspn(param, " \t");
    while (*param == ';') {
        ++param;
        param += strspn(param, " \t");
        if (!strncasecmp(param, "boundary", 8)) {
            param += 8;
            param += strspn(param, " \t");
            if (*param != '=')
                return 0;
            ++param;
            param += strspn(param, " \t");
            if (*param == '"') {
                ++param;
                const char *end = strchr(param, '"');
                if (!end)
                    return 0;
                length = (size_t)(end - param);
            } else {
                length = strcspn(param, " \t;");
            }
            if (!length || length > MAX_BOUNDARY)
                return 0;
            boundary[0] = '-';
            boundary[1] = '-';
            memcpy(boundary + 2, param, length);
            boundary[length + 2] = '\0';
            return 1;
        }
        param += strcspn(param, ";");
    }
    return 0;
}

static int read_response(struct stream *stream, char *boundary)
{
    char line[1024];
    if (!read_line(stream, line, sizeof(line)) || strlen(line) < 12 ||
        strncmp(line, "HTTP/1.", 7) || strncmp(line + 8, " 200", 4) ||
        (line[12] && line[12] != ' '))
        return 0;
    for (int i = 0; i < MAX_HEADERS && read_line(stream, line, sizeof(line)); ++i) {
        if (!*line)
            return *boundary != '\0';
        char *type = header(line, "Content-Type");
        if (type && (*boundary || !boundary_from_type(type, boundary)))
            return 0;
        if (header(line, "Transfer-Encoding"))
            return 0;
    }
    return 0;
}

static int read_part(struct stream *stream, unsigned char *jpeg, unsigned *length)
{
    char line[1024];
    int have_length = 0;
    int have_type = 0;
    int is_jpeg = 0;
    for (int i = 0; i < MAX_HEADERS && read_line(stream, line, sizeof(line)); ++i) {
        if (!*line) {
            if (!have_length || !read_payload(stream, jpeg, *length) ||
                !read_line(stream, line, sizeof(line)) || *line)
                return -1;
            return is_jpeg;
        }
        char *value = header(line, "Content-Length");
        if (value) {
            if (have_length || !decimal(value, SW_FRAME_CAPACITY, length))
                return -1;
            have_length = 1;
        }
        value = header(line, "Content-Type");
        if (value) {
            if (have_type)
                return -1;
            have_type = 1;
            is_jpeg = !strcasecmp(value, "image/jpeg");
        }
    }
    return -1;
}

static unsigned jpeg_word(const unsigned char *bytes)
{
    return (unsigned)bytes[0] << 8 | bytes[1];
}

static int jpeg_dimensions(const unsigned char *jpeg, size_t size, struct sw_frame *note)
{
    if (size < 4 || jpeg_word(jpeg) != 0xffd8 || jpeg_word(jpeg + size - 2) != 0xffd9)
        return 0;
    size_t end = size - 2;
    for (size_t i = 2; i < end;) {
        if (jpeg[i++] != 0xff)
            return 0;
        while (i < end && jpeg[i] == 0xff)
            ++i;
        if (end - i < 3)
            return 0;
        unsigned marker = jpeg[i++];
        unsigned length = jpeg_word(jpeg + i);
        if (!marker || marker == 0x01 || (marker >= 0xd0 && marker <= 0xd9) ||
            length < 2 || length > end - i)
            return 0;
        if (marker == 0xda)
            return note->width && note->height && length >= 8 &&
                   length == 6u + 2u * jpeg[i + 2] && length < end - i;
        if (marker >= 0xc0 && marker <= 0xcf &&
            marker != 0xc4 && marker != 0xc8 && marker != 0xcc) {
            if (note->width || length < 11 || length != 8u + 3u * jpeg[i + 7])
                return 0;
            note->height = jpeg_word(jpeg + i + 3);
            note->width = jpeg_word(jpeg + i + 5);
            if (!note->width || !note->height)
                return 0;
        }
        i += length;
    }
    return 0;
}

static int open_slot(struct publisher *publisher)
{
    int fd = shm_open(SW_FRAME_SHM, O_RDWR | O_CREAT, 0600);
    if (fd < 0)
        return 0;
    struct stat info;
    if (fstat(fd, &info) == 0 && (info.st_mode & 0777) == 0600 &&
        (info.st_size == SLOT_SIZE || (info.st_size == 0 && ftruncate(fd, SLOT_SIZE) == 0)))
        publisher->slot = mmap(NULL, SLOT_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (!publisher->slot || publisher->slot == MAP_FAILED)
        return 0;
    publisher->lock = sem_open(SW_FRAME_LOCK, O_CREAT, 0600, 1);
    if (publisher->lock == SEM_FAILED)
        return 0;
    if (sem_trywait(publisher->lock) < 0)
        return 0;
    publisher->seq = publisher->slot->h.seq;
    return sem_post(publisher->lock) == 0;
}

static void publish(struct publisher *publisher, struct sw_frame *note,
                    const unsigned char *jpeg)
{
    note->h.seq = ++publisher->seq;
    note->h.time_ms = sw_now_ms();
    if (sem_trywait(publisher->lock) < 0)
        return;
    unsigned previous = publisher->slot->jpeg_bytes;
    unsigned char *payload = (unsigned char *)(publisher->slot + 1);
    memcpy(payload, jpeg, note->jpeg_bytes);
    if (previous <= SW_FRAME_CAPACITY && previous > note->jpeg_bytes)
        memset(payload + note->jpeg_bytes, 0, previous - note->jpeg_bytes);
    *publisher->slot = *note;
    sem_post(publisher->lock);

    if (publisher->notes < 0)
        publisher->notes = open(SW_FRAME_FIFO, O_WRONLY | O_NONBLOCK);
    if (publisher->notes < 0)
        return;
    if (write(publisher->notes, note, sizeof(*note)) < 0 &&
        errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
        close(publisher->notes);
        publisher->notes = -1;
    }
}

static void receive_frames(int fd, struct publisher *publisher, unsigned char *jpeg)
{
    struct stream stream = {.fd = fd};
    char boundary[MAX_BOUNDARY + 3] = {0};
    if (!read_response(&stream, boundary))
        return;

    char line[1024];
    while (read_line(&stream, line, sizeof(line)) && !strcmp(line, boundary)) {
        unsigned length = 0;
        int is_jpeg = read_part(&stream, jpeg, &length);
        if (is_jpeg < 0)
            return;
        struct sw_frame note = {
            .h = {sizeof(note), SW_FRAME, SW_VERSION}, .jpeg_bytes = length
        };
        if (is_jpeg && jpeg_dimensions(jpeg, length, &note))
            publish(publisher, &note, jpeg);
    }
}

static int stream_camera(const struct camera_url *url)
{
    umask(077);
    struct publisher publisher = {.notes = -1};
    if (!open_slot(&publisher)) {
        fprintf(stderr, "could not open private frame slot\n");
        return 1;
    }
    make_pipe(SW_FRAME_FIFO);
    struct stat info;
    if (lstat(SW_FRAME_FIFO, &info) < 0 || !S_ISFIFO(info.st_mode) ||
        (info.st_mode & 0777) != 0600) {
        fprintf(stderr, "could not open private frame pipe\n");
        return 1;
    }
    if (signal(SIGPIPE, SIG_IGN) == SIG_ERR)
        return 1;
    unsigned char *jpeg = malloc(SW_FRAME_CAPACITY);
    if (!jpeg)
        return 1;

    for (;;) {
        int fd = connect_camera(url);
        if (fd >= 0) {
            if (send_request(fd, url))
                receive_frames(fd, &publisher, jpeg);
            close(fd);
        }
        struct timespec retry = {0, 250000000};
        while (nanosleep(&retry, &retry) < 0 && errno == EINTR) {}
    }
}

int main(int argc, char **argv)
{
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--scripted")))
        return scripted_camera();
    struct camera_url url;
    if (argc == 2 && parse_url(argv[1], &url))
        return stream_camera(&url);
    fprintf(stderr, "usage: sw-camera [--scripted | http://host[:port]/path]\n");
    return 2;
}
