/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>
#include <curl/curl.h>
#include <openssl/evp.h>
#include <openssl/hmac.h>
#include "clock.h"
#include "settings.h"
#include "sw_msgs.h"

#define CONTACTS "/etc/stillwatch/contacts.conf"
#define CONTACT_RECEIPT "notify.contact"
#define CONTACT_FROM "stillwatch@example.com"
#define ALNUM "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

enum { POLL_MS = 2000, CONTACT_POLL_MS = 30000, RETRY_MS = 5000 };

struct contacts {
    char relay[64], home[65], key_text[44], email[255], smtp[64];
    unsigned char key[32];
};

struct response {
    char body[2048];
    size_t size;
    long status;
    long retry_after;
};

struct incident {
    uint64_t id, relay_due, mail_due;
    uint8_t level;
    bool posted, family_absent;
};

static bool local_url(const char *url, const char *scheme)
{
    if (strncmp(url, scheme, strlen(scheme))) return false;
    const char *host = url + strlen(scheme);
    const char *port = strchr(host, ':');
    if (!port) return false;
    size_t host_size = (size_t)(port - host);
    if (!((host_size == 8 && !memcmp(host, "10.0.2.2", 8)) ||
          (host_size == 9 && !memcmp(host, "127.0.0.1", 9))))
        return false;
    ++port;
    size_t digits = strspn(port, "0123456789");
    return digits && digits <= 5 && !port[digits] && atoi(port) > 0 && atoi(port) <= 65535;
}

static bool decode_key(struct contacts *config)
{
    char padded[45];
    unsigned char decoded[33];
    if (strlen(config->key_text) != 43 ||
        strspn(config->key_text, ALNUM "_-") != 43)
        return false;
    for (size_t i = 0; i < 43; ++i) {
        char c = config->key_text[i];
        padded[i] = c == '-' ? '+' : c == '_' ? '/' : c;
    }
    padded[43] = '=';
    padded[44] = '\0';
    if (EVP_DecodeBlock(decoded, (const unsigned char *)padded, 44) != sizeof(decoded))
        return false;
    memcpy(config->key, decoded, sizeof(config->key));
    return true;
}

static bool valid_email(const char *email)
{
    const char *at = strchr(email, '@');
    return at && at != email && at[1] &&
           strspn(email, ALNUM ".!#$%&'*+-/=?^_`{|}~") == (size_t)(at - email) &&
           strspn(at + 1, ALNUM ".-") == strlen(at + 1);
}

static void saved_email(char *email, size_t capacity)
{
    char *data = sw_room_read();
    struct sw_json field = sw_json_field(sw_room_setup(data, "contacts"), "email");
    if (field.start && *field.start == '"') {
        size_t length = (size_t)(field.end - field.start) - 2;
        char candidate[255];
        if (length && length < sizeof(candidate) && length < capacity) {
            memcpy(candidate, field.start + 1, length);
            candidate[length] = '\0';
            if (valid_email(candidate))
                memcpy(email, candidate, length + 1);
        }
    }
    free(data);
}

/* A missing file selects the original T0 log by default. */
static int load_contacts(struct contacts *config)
{
    FILE *file = fopen(CONTACTS, "r");
    if (!file) return errno == ENOENT ? 0 : -1;
    struct stat info;
    bool valid = fstat(fileno(file), &info) == 0 &&
                 S_ISREG(info.st_mode) && !(info.st_mode & 0077);
    struct {
        const char *name;
        char *value;
        size_t size;
    } fields[] = {
        {"RELAY_URL", config->relay, sizeof(config->relay)},
        {"HOME_ID", config->home, sizeof(config->home)},
        {"HOME_KEY", config->key_text, sizeof(config->key_text)},
        {"CONTACT_EMAIL", config->email, sizeof(config->email)},
        {"SMTP_URL", config->smtp, sizeof(config->smtp)},
    };
    char line[512];
    while (valid && fgets(line, sizeof(line), file)) {
        size_t length = strcspn(line, "\r\n");
        if (!line[length] && !feof(file)) {
            valid = false;
            break;
        }
        line[length] = '\0';
        if (!line[0] || line[0] == '#') continue;
        char *value = strchr(line, '=');
        if (!value) {
            valid = false;
            break;
        }
        *value++ = '\0';
        valid = false;
        for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
            if (!strcmp(fields[i].name, line) && !fields[i].value[0] && *value &&
                strlen(value) < fields[i].size) {
                strcpy(fields[i].value, value);
                valid = true;
                break;
            }
        }
    }
    valid = valid && !ferror(file);
    fclose(file);
    valid = valid && local_url(config->relay, "http://") && local_url(config->smtp, "smtp://") &&
            *config->home && strspn(config->home, ALNUM "_-") == strlen(config->home) &&
            (!*config->email || valid_email(config->email)) && decode_key(config);
    return valid ? 1 : -1;
}

static bool read_alert(int fd, struct sw_alert *alert)
{
    static const uint8_t zero[7];
    ssize_t size;
    do {
        size = read(fd, alert, sizeof(*alert));
    } while (size < 0 && errno == EINTR);
    return size == sizeof(*alert) && alert->h.size == sizeof(*alert) &&
           alert->h.kind == SW_ALERT && alert->h.version == SW_VERSION &&
           alert->level <= SW_CONTACT && (alert->level == SW_NO_ALERT) == (alert->incident == 0) &&
           !memcmp(alert->reserved, zero, sizeof(zero));
}

static void reset_curl(CURL *curl, const char *url)
{
    curl_easy_reset(curl);
    curl_easy_setopt(curl, CURLOPT_URL, url);
    curl_easy_setopt(curl, CURLOPT_PROXY, "");
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 0L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 1500L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 3000L);
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
}

static size_t receive_body(char *data, size_t size, size_t count, void *context)
{
    struct response *response = context;
    size_t bytes = size * count;
    if (bytes >= sizeof(response->body) - response->size) return 0;
    memcpy(response->body + response->size, data, bytes);
    response->size += bytes;
    response->body[response->size] = '\0';
    return bytes;
}

static size_t receive_header(char *data, size_t size, size_t count, void *context)
{
    struct response *response = context;
    size_t bytes = size * count;
    const char field[] = "Retry-After:";
    if (bytes > sizeof(field) && !strncasecmp(data, field, sizeof(field) - 1)) {
        const char *value = data + sizeof(field) - 1;
        const char *end = data + bytes;
        while (value < end && (*value == ' ' || *value == '\t')) ++value;
        long seconds = 0;
        while (value < end && *value >= '0' && *value <= '9' && seconds <= 86400)
            seconds = seconds * 10 + (*value++ - '0');
        if (value < end && *value == '\r' && seconds > 0 && seconds <= 86400)
            response->retry_after = seconds;
    }
    return bytes;
}

static bool add_header(struct curl_slist **headers, const char *value)
{
    struct curl_slist *next = curl_slist_append(*headers, value);
    if (!next) return false;
    *headers = next;
    return true;
}

static struct response request(CURL *curl, const struct contacts *config, const char *path,
                               const char *body)
{
    struct response response = {0};
    time_t time_now = time(NULL);
    if (time_now < 0) return response;
    char timestamp[24], payload[224], url[128];
    snprintf(timestamp, sizeof(timestamp), "%" PRIdMAX, (intmax_t)time_now);
    int bytes = snprintf(payload, sizeof(payload), "%s\n%s\n%s\n%s\n%s",
                         body ? "POST" : "GET", path, config->home, timestamp, body ? body : "");
    unsigned char mac[EVP_MAX_MD_SIZE];
    unsigned int length;
    if (bytes < 0 || (size_t)bytes >= sizeof(payload) ||
        !HMAC(EVP_sha256(), config->key, sizeof(config->key),
              (const unsigned char *)payload, (size_t)bytes, mac, &length) || length != 32)
        return response;
    char signature[sizeof("X-Signature: ") + 64] = "X-Signature: ";
    for (unsigned int i = 0; i < length; ++i)
        snprintf(signature + sizeof("X-Signature: ") - 1 + 2 * i, 3, "%02x", (unsigned int)mac[i]);
    char home[80], seconds[40];
    snprintf(home, sizeof(home), "X-Home: %s", config->home);
    snprintf(seconds, sizeof(seconds), "X-Time: %s", timestamp);
    snprintf(url, sizeof(url), "%s%s", config->relay, path);
    struct curl_slist *headers = NULL;
    if (add_header(&headers, home) && add_header(&headers, seconds) &&
        add_header(&headers, signature) && add_header(&headers, "Content-Type: application/json")) {
        reset_curl(curl, url);
        curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
        curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, receive_body);
        curl_easy_setopt(curl, CURLOPT_WRITEDATA, &response);
        curl_easy_setopt(curl, CURLOPT_HEADERFUNCTION, receive_header);
        curl_easy_setopt(curl, CURLOPT_HEADERDATA, &response);
        if (body) curl_easy_setopt(curl, CURLOPT_POSTFIELDS, body);
        if (curl_easy_perform(curl) == CURLE_OK)
            curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &response.status);
        curl_easy_reset(curl);
    }
    curl_slist_free_all(headers);
    return response;
}

static const char *skip_space(const char *text)
{
    return text + strspn(text, " \r\n\t");
}

static const char *string_end(const char *text)
{
    for (++text; *text && *text != '"'; ++text) {
        if (*text == '\\' && !*++text) return NULL;
        if ((unsigned char)*text < 32) return NULL;
    }
    return *text ? text + 1 : NULL;
}

static bool json_string_equals(const char *start, const char *end, const char *wanted)
{
    return end - start >= 2 && *start == '"' &&
           (size_t)(end - start - 2) == strlen(wanted) &&
           !memcmp(start + 1, wanted, strlen(wanted));
}

static bool answered(const char *json, const char *id)
{
    const char *cursor = skip_space(json);
    if (*cursor++ != '{') return false;
    bool same_id = false, has_name = false, has_time = false;
    for (;;) {
        const char *key = skip_space(cursor);
        if (*key != '"') return false;
        const char *key_end = string_end(key);
        if (!key_end) return false;
        const char *colon = skip_space(key_end);
        if (*colon != ':') return false;
        const char *value = skip_space(colon + 1);
        const char *end = NULL;
        if (*value == '"') end = string_end(value);
        else if (!strncmp(value, "null", 4)) end = value + 4;
        else if (*value >= '0' && *value <= '9') end = value + strspn(value, "0123456789");
        if (!end) return false;
        if (json_string_equals(key, key_end, "id")) same_id = json_string_equals(value, end, id);
        if (json_string_equals(key, key_end, "answeredBy")) has_name = *value == '"' && end - value > 2;
        if (json_string_equals(key, key_end, "answeredAt")) has_time = *value >= '1' && *value <= '9';
        cursor = skip_space(end);
        if (*cursor == '}') return !*skip_space(cursor + 1) && same_id && has_name && has_time;
        if (*cursor++ != ',') return false;
    }
}

static void send_ack(int fd, uint64_t incident, uint32_t *seq)
{
    struct sw_answer ack = {
        .h = {sizeof(ack), SW_ANSWER, SW_VERSION, ++*seq, sw_now_ms()},
        .incident = incident,
        .reply = SW_ACK,
    };
    ssize_t size;
    do {
        size = write(fd, &ack, sizeof(ack));
    } while (size < 0 && errno == EINTR);
    if (size != sizeof(ack)) fputs("could not send the alert reply to the guard\n", stderr);
}

struct mail {
    const char *data;
    size_t size, sent;
};

static size_t upload_mail(char *buffer, size_t size, size_t count, void *context)
{
    struct mail *mail = context;
    size_t available = mail->size - mail->sent;
    size_t bytes = size * count < available ? size * count : available;
    memcpy(buffer, mail->data + mail->sent, bytes);
    mail->sent += bytes;
    return bytes;
}

static bool send_mail(CURL *curl, const struct contacts *config, uint64_t id)
{
    char email[sizeof(config->email)];
    strcpy(email, config->email);
    saved_email(email, sizeof(email));
    if (!*email) return false;

    char content[768];
    int size = snprintf(content, sizeof(content),
        "From: " CONTACT_FROM "\r\nTo: %s\r\nSubject: Stillwatch alert\r\n"
        "Message-ID: <sw-%" PRIu64 "-%d.%s@example.com>\r\n\r\n"
        "The family did not answer a Stillwatch alert. Please check on the person.\r\n",
        email, id, SW_CONTACT, config->home);
    if (size <= 0 || (size_t)size >= sizeof(content)) return false;
    struct mail mail = {content, (size_t)size, 0};
    struct curl_slist *recipients = curl_slist_append(NULL, email);
    if (!recipients) return false;
    reset_curl(curl, config->smtp);
    curl_easy_setopt(curl, CURLOPT_MAIL_FROM, CONTACT_FROM);
    curl_easy_setopt(curl, CURLOPT_MAIL_RCPT, recipients);
    curl_easy_setopt(curl, CURLOPT_UPLOAD, 1L);
    curl_easy_setopt(curl, CURLOPT_READFUNCTION, upload_mail);
    curl_easy_setopt(curl, CURLOPT_READDATA, &mail);
    curl_easy_setopt(curl, CURLOPT_INFILESIZE_LARGE, (curl_off_t)mail.size);
    CURLcode result = curl_easy_perform(curl);
    long status = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status);
    curl_easy_reset(curl);
    curl_slist_free_all(recipients);
    if (result == CURLE_OK) return true;
    if (mail.sent == mail.size && status < 400) {
        fputs("contact mail acceptance unknown after upload\n", stderr);
        return true;
    }
    fprintf(stderr, "contact mail deferred (%s, reply %ld)\n", curl_easy_strerror(result), status);
    return false;
}

static uint64_t last_contact(void)
{
    uint64_t incident = 0;
    FILE *file = fopen(CONTACT_RECEIPT, "r");
    if (file) {
        if (fscanf(file, "%" SCNu64, &incident) != 1) incident = 0;
        fclose(file);
    }
    return incident;
}

static bool save_contact(uint64_t incident)
{
    char temp[] = CONTACT_RECEIPT ".XXXXXX";
    int fd = mkstemp(temp);
    if (fd < 0) return false;
    char line[24];
    int bytes = snprintf(line, sizeof(line), "%" PRIu64 "\n", incident);
    bool saved = write(fd, line, (size_t)bytes) == bytes && fsync(fd) == 0;
    if (close(fd) < 0) saved = false;
    if (saved && rename(temp, CONTACT_RECEIPT) == 0) return true;
    unlink(temp);
    return false;
}

static void relay_update(CURL *curl, const struct contacts *config, const struct sw_alert *alert,
                         struct incident *active, uint64_t *blocked_until, int control, uint32_t *seq)
{
    const uint64_t now = sw_now_ms();
    if (now < active->relay_due || now < *blocked_until || active->family_absent) return;
    char id[32];
    snprintf(id, sizeof(id), "sw-%" PRIu64 "-%d", active->id, SW_FAMILY);
    if (alert->level == SW_FAMILY && !active->posted) {
        char body[48];
        snprintf(body, sizeof(body), "{\"id\":\"%s\"}", id);
        struct response response = request(curl, config, "/v1/alert", body);
        active->posted = response.status == 201 || response.status == 200;
        active->relay_due = sw_now_ms() + (active->posted ? 0 : RETRY_MS);
        if (response.status == 429)
            *blocked_until = sw_now_ms() + 1000 * (response.retry_after ? response.retry_after : 60);
        return;
    }

    char path[64];
    snprintf(path, sizeof(path), "/v1/status/%s", id);
    struct response response = request(curl, config, path, NULL);
    active->relay_due = sw_now_ms() + (alert->level == SW_FAMILY ? POLL_MS : CONTACT_POLL_MS);
    if (response.status == 429)
        *blocked_until = sw_now_ms() + 1000 * (response.retry_after ? response.retry_after : 60);
    if (response.status == 404) {
        active->posted = false;
        active->family_absent = alert->level == SW_CONTACT;
    }
    if (response.status == 200 && answered(response.body, id)) {
        send_ack(control, active->id, seq);
        active->relay_due = sw_now_ms() + POLL_MS;
    }
}

static int open_device(const char *path, int flags)
{
    const uint64_t end = sw_now_ms() + 2000;
    const struct timespec delay = {.tv_nsec = 50000000};
    for (;;) {
        int fd = open(path, flags);
        if (fd >= 0 || (errno != ENOENT && errno != ENODEV && errno != ENXIO) || sw_now_ms() >= end)
            return fd;
        nanosleep(&delay, NULL);
    }
}

static int run_relay(int fd, const struct contacts *config)
{
    int control = open_device(SW_DEVICE, O_WRONLY);
    CURL *curl = curl_easy_init();
    if (control < 0 || !curl) {
        fputs("could not start relay delivery\n", stderr);
        if (control >= 0) close(control);
        curl_easy_cleanup(curl);
        return 1;
    }
    struct incident active = {0};
    uint32_t seq = 0;
    uint64_t blocked_until = 0, contact_sent = last_contact();
    const struct timespec pause = {.tv_nsec = 100000000};
    struct sw_alert alert;
    while (read_alert(fd, &alert)) {
        if (alert.incident != active.id) active = (struct incident){.id = alert.incident};
        if (active.id) {
            if (active.level != alert.level) {
                active.level = alert.level;
                active.relay_due = 0;
            }
            relay_update(curl, config, &alert, &active, &blocked_until, control, &seq);
            const uint64_t now = sw_now_ms();
            if (alert.level == SW_CONTACT && active.id != contact_sent && now >= active.mail_due) {
                struct sw_alert current;
                if (!read_alert(fd, &current)) break;
                if (current.incident == active.id && current.level == SW_CONTACT) {
                    if (send_mail(curl, config, active.id)) {
                        contact_sent = active.id;
                        if (!save_contact(contact_sent)) fputs("could not save contact receipt\n", stderr);
                    }
                    active.mail_due = sw_now_ms() + RETRY_MS;
                }
            }
        }
        nanosleep(&pause, NULL);
    }
    fputs("invalid alert read\n", stderr);
    curl_easy_cleanup(curl);
    close(control);
    return 1;
}

static int run_log(int fd)
{
    FILE *log = fopen("notify.log", "a");
    if (!log) { perror("open notify log"); return 1; }
    uint64_t incident = 0;
    uint8_t level = SW_NO_ALERT;
    const struct timespec pause = {.tv_nsec = 100000000};
    struct sw_alert alert;
    while (read_alert(fd, &alert)) {
        if (alert.level && (alert.incident != incident || alert.level != level)) {
            fprintf(log, "alert %" PRIu64 " %s\n", alert.incident,
                    alert.level == SW_FAMILY ? "FAMILY" : "CONTACT");
            if (fflush(log)) { perror("alert log"); fclose(log); return 1; }
        }
        incident = alert.incident;
        level = alert.level;
        nanosleep(&pause, NULL);
    }
    fputs("invalid alert read\n", stderr);
    fclose(log);
    return 1;
}

int main(int argc, char **argv)
{
    const bool log = argc == 2 && !strcmp(argv[1], "--log");
    const bool relay = argc == 2 && !strcmp(argv[1], "--relay");
    if (argc != 1 && !log && !relay) {
        fputs("usage: sw-notify [--log | --relay]\n", stderr);
        return 2;
    }
    umask(0077);
    struct contacts config = {0};
    int loaded = log ? 0 : load_contacts(&config);
    if (loaded < 0 || (relay && !loaded)) {
        fputs("invalid or missing contacts file\n", stderr);
        return 1;
    }
    int fd = open_device(SW_ALERT_DEVICE, O_RDONLY);
    if (fd < 0) { perror("open alert device"); return 1; }
    int result = 1;
    if (!loaded) {
        result = run_log(fd);
    } else if (curl_global_init(CURL_GLOBAL_DEFAULT) == CURLE_OK) {
        result = run_relay(fd, &config);
        curl_global_cleanup();
    } else {
        fputs("could not initialize local delivery\n", stderr);
    }
    close(fd);
    return result;
}
