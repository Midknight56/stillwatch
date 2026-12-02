/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Stock guest launch path for parts that have no network role.
 */
#include <stdio.h>
#include <string.h>
#include <sys/procmgr.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc < 2 || argv[1][0] != '/') return 2;
    int id = procmgr_ability_lookup("network/jailroot");
    if (id < 0 || ((unsigned)id & PROCMGR_AID_UNCREATED)) {
        fputs("network ability unavailable\n", stderr);
        return 1;
    }
    unsigned flags = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY |
                     PROCMGR_AOP_LOCK | PROCMGR_AOP_INHERIT_YES;
    int err = procmgr_ability(0, flags | (unsigned)id, PROCMGR_AID_EOL);
    if (err) { fprintf(stderr, "network restriction: %s\n", strerror(err)); return 1; }
    execv(argv[1], argv + 1);
    perror("start local part");
    return 1;
}
