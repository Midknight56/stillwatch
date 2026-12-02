#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

int main(void)
{
    printf("probe: pid=%ld euid=%ld\n", (long)getpid(), (long)geteuid());
    const struct sockaddr_in address = {
        .sin_len = sizeof(address),
        .sin_family = AF_INET,
        .sin_port = htons(22),
        .sin_addr = { .s_addr = htonl(INADDR_LOOPBACK) }
    };
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd == -1) {
        int error = errno;
        printf("socket: errno=%d (%s)\n", error, strerror(error));
        puts("connect: skipped because socket returned no descriptor");
        return error == EACCES || error == EPERM ? 10 : 11;
    }

    puts("socket: open");
    if (connect(fd, (const struct sockaddr *)&address, sizeof(address)) == -1) {
        int error = errno;
        printf("connect: errno=%d (%s)\n", error, strerror(error));
        close(fd);
        return error == EACCES || error == EPERM ? 10 : 12;
    }
    puts("connect: reached 127.0.0.1:22");
    close(fd);
    return 0;
}
