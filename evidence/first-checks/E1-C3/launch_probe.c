#include <errno.h>
#include <secpol/secpol.h>
#include <stdio.h>
#include <string.h>
#include <sys/procmgr.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "transition") == 0) {
        if (secpol_transition_type(NULL, "vision", SECPOL_TYPE_NAME) == 0) {
            puts("transition: vision");
            return 0;
        }
        int error = errno;
        printf("transition: errno=%d (%s)\n", error, strerror(error));
        return 1;
    }
    if (argc != 3) {
        return 2;
    }

    const char *abilities[] = {
        "network/privport", "network/rawsocket", "network/reuseport",
        "network/ipsec", "network/admin", "network/jailroot"
    };
    int jailroot_only = strcmp(argv[1], "jailroot") == 0;
    if (!jailroot_only && strcmp(argv[1], "all") != 0) {
        return 2;
    }
    const size_t count = sizeof(abilities) / sizeof(abilities[0]);
    const unsigned flags = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT |
        PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK | PROCMGR_AOP_INHERIT_YES;
    for (size_t i = jailroot_only ? count - 1 : 0; i < count; i++) {
        int id = procmgr_ability_lookup(abilities[i]);
        if (id < 0 || ((unsigned)id & PROCMGR_AID_UNCREATED) != 0) {
            fprintf(stderr, "lookup %s: id=%d\n", abilities[i], id);
            return 2;
        }
        int error = procmgr_ability(0, flags | (unsigned)id, PROCMGR_AID_EOL);
        if (error != 0) {
            fprintf(stderr, "deny %s: %s\n", abilities[i], strerror(error));
            return 2;
        }
        printf("denied and locked: %s\n", abilities[i]);
    }
    if (!jailroot_only) {
        int error = procmgr_ability(0, flags | PROCMGR_AID_CHANNEL_CONNECT,
                                   PROCMGR_AID_EOL);
        if (error != 0) {
            fprintf(stderr, "deny channel_connect: %s\n", strerror(error));
            return 2;
        }
        puts("denied and locked: channel_connect");
    }
    fflush(stdout);
    execl(argv[2], argv[2], (char *)NULL);
    perror("execl");
    return 2;
}
