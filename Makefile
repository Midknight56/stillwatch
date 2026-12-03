# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
HOSTCC ?= cc
QCC ?= qcc
INCLUDES = -Iinclude -Isrc/common -Isrc/guard/core
WARN = -std=c11 -Wall -Wextra -Werror
HOST = build/host
TARGET = build/qnx-x86_64
HEADERS = include/sw_msgs.h src/common/clock.h src/common/settings.h src/guard/core/states.h

.PHONY: all host qnx release test demo
all: host release
host: $(HOST)/test_foundation $(HOST)/wire_sample
qnx: $(TARGET)/sw-camera $(TARGET)/sw-guard $(TARGET)/sw-notify $(TARGET)/sw-local
release: qnx $(TARGET)/sw-web
test: host
	$(HOST)/test_foundation
	cd tests/host/py && python3 -B -m unittest
	bash tests/host/test-timing-lock.sh

demo: $(HOST)/demo-guard.so
	@python3 -B scripts/demo.py $(HOST)/demo-guard.so

$(HOST)/demo-guard.so: scripts/demo-guard.c src/guard/core/states.c $(HEADERS) | $(HOST)
	$(HOSTCC) $(CPPFLAGS) $(CFLAGS) $(INCLUDES) $(WARN) -fPIC -shared $(filter %.c,$^) -o $@

$(HOST) $(TARGET):
	mkdir -p $@

$(HOST)/states.o: src/guard/core/states.c $(HEADERS) | $(HOST)
	$(HOSTCC) $(CPPFLAGS) $(CFLAGS) $(INCLUDES) $(WARN) -c $< -o $@

$(HOST)/test_foundation: $(HOST)/states.o
$(HOST)/%: tests/host/%.c $(HEADERS) | $(HOST)
	$(HOSTCC) $(CPPFLAGS) $(CFLAGS) $(INCLUDES) $(WARN) $(filter %.c %.o,$^) -o $@

$(TARGET)/sw-camera: src/camera/camera.c
$(TARGET)/sw-camera: LDLIBS = -lsocket
$(TARGET)/sw-guard: src/guard/qnx/guard.c src/guard/core/states.c
$(TARGET)/sw-local: launcher/local.c
$(TARGET)/sw-notify: src/notify/notify.c
$(TARGET)/sw-notify: LDLIBS = -lcurl -lcrypto
$(TARGET)/sw-web: src/web/sw-web.py | $(TARGET)
	install -m 755 $< $@
$(TARGET)/sw-%: $(HEADERS) | $(TARGET)
	$(QCC) -Vgcc_ntox86_64 $(INCLUDES) $(WARN) -D_QNX_SOURCE $(filter %.c,$^) $(LDLIBS) -o $@
