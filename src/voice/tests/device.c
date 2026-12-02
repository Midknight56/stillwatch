/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <unistd.h>
#include "sw_msgs.h"

static int speech;
static int receipt_due;
static char receipt[] = "4073\n";
static struct sw_state snapshot;

static int read_record(resmgr_context_t *ctp, io_read_t *msg, void *handle)
{
    int status = iofunc_read_verify(ctp, msg, handle, NULL);
    if (status != EOK) return status;
    if (speech) {
        if (!receipt_due) return EAGAIN;
        if (msg->i.nbytes < sizeof(receipt) - 1) return EMSGSIZE;
        receipt_due = 0;
        _IO_SET_READ_NBYTES(ctp, sizeof(receipt) - 1);
        return _RESMGR_PTR(ctp, receipt, sizeof(receipt) - 1);
    }
    if (msg->i.nbytes < sizeof(snapshot)) return EMSGSIZE;
    int fd = open("snapshot", O_RDONLY);
    if (fd < 0) return errno;
    ssize_t bytes = read(fd, &snapshot, sizeof(snapshot));
    close(fd);
    if (bytes != sizeof(snapshot)) return EIO;
    _IO_SET_READ_NBYTES(ctp, sizeof(snapshot));
    return _RESMGR_PTR(ctp, &snapshot, sizeof(snapshot));
}

static int save_record(resmgr_context_t *ctp, io_write_t *msg, void *handle)
{
    int status = iofunc_write_verify(ctp, msg, handle, NULL);
    if (status != EOK) return status;
    char data[513];
    size_t bytes = msg->i.nbytes;
    if (!bytes || bytes >= sizeof(data)) return EMSGSIZE;
    if (resmgr_msgread(ctp, data, bytes, sizeof(msg->i)) != (ssize_t)bytes) return EBADMSG;

    if (speech) {
        iofunc_ocb_t *ocb = handle;
        if (!(ocb->ioflag & _IO_FLAG_RD)) return EBADF;
        if (memchr(data, '\0', bytes) || memchr(data, '\r', bytes) || memchr(data, '\n', bytes))
            return EINVAL;
        data[bytes++] = '\n';
    } else if (bytes != sizeof(struct sw_answer)) {
        return EMSGSIZE;
    }
    int fd = open(speech ? "sentences" : "answers", O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd < 0) return errno;
    ssize_t saved = write(fd, data, bytes);
    close(fd);
    if (saved != (ssize_t)bytes) return EIO;
    if (speech) receipt_due = 1;
    _IO_SET_WRITE_NBYTES(ctp, msg->i.nbytes);
    return EOK;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    speech = strcmp(argv[1], SW_DEVICE) != 0;
    dispatch_t *dispatch = dispatch_create();
    if (!dispatch) return 1;
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = read_record;
    io.write = save_record;
    iofunc_attr_init(&attr, S_IFCHR | 0600, NULL, NULL);
    if (resmgr_attach(dispatch, NULL, argv[1], _FTYPE_ANY, 0, &connect, &io, &attr) < 0) {
        perror(argv[1]);
        return 1;
    }
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx) return 1;
    while ((ctx = dispatch_block(ctx))) dispatch_handler(ctx);
    return 1;
}
