#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
cd "$(dirname "$0")/.." || exit 1
source scripts/lib/gate-lib.sh
gate_begin "Stillwatch 0.1"
gate_case T0 "Scripted fall reaches notify" bash tests/target/t0-skeleton.sh
gate_todo T1 "Guard transitions and deadline edges"
gate_todo T2 "Guest guard timers and journal"
gate_todo T3 "Pose and fall labels"
gate_todo T4 "Voice answers and silence"
gate_todo T5 "Family page alert and relay cap"
gate_todo T6 "Process recovery and privacy"
gate_todo T7 "Phone layout and setup"
gate_todo T8 "Guard countdown under load"
gate_end
