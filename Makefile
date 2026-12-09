CC ?= cc
CFLAGS ?= -O2 -g -std=gnu11 -Wall -Wextra -Wpedantic

.PHONY: all test replay smoke audit eda
all: build/monitor build/echo_server

build:
	mkdir -p $@

build/monitor: monitor.c protocol.h | build
	$(CC) $(CPPFLAGS) $(CFLAGS) monitor.c $(LDFLAGS) -o $@

build/echo_server: echo_server.c protocol.h | build
	$(CC) $(CPPFLAGS) $(CFLAGS) echo_server.c $(LDFLAGS) -o $@

build/replay: tests/replay.c monitor.c protocol.h | build
	$(CC) $(CPPFLAGS) $(CFLAGS) tests/replay.c $(LDFLAGS) -o $@

test: all build/replay
	./build/replay > build/replay.csv

replay: test
	cat build/replay.csv

smoke: all
	python3 tests/smoke.py

audit:
	python3 analysis/audit.py

eda: | build
	mkdir -p build/eda
	for script in eda_scripts/eda_step[1-5]*.py; do python3 "$$script" || exit; done

.PHONY: demo
demo:
	python3 analysis/telemetry_demo.py
