/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <stdio.h>
#include "sw_msgs.h"

int main(void)
{
    struct sw_report report = {
        .h = {sizeof(report), SW_REPORT, SW_VERSION, 42, 9876543210ULL},
        .posture = SW_LYING, .fall = 1, .object = SW_CUP, .confidence = 85,
        .points = {[0] = {1, 1000}, [32] = {999, 2}}
    };
    struct sw_frame frame = {{sizeof(frame), SW_FRAME, SW_VERSION, 42, 101}, 12345, 640, 480};
    struct sw_state state = {
        .h = {sizeof(state), SW_STATE, SW_VERSION, 7, 102}, .incident = 8,
        .deadline_ms = 120, .state = SW_CHECKING, .report = report
    };
    struct sw_alert alert = {{sizeof(alert), SW_ALERT, SW_VERSION, 9, 103}, 8, SW_FAMILY, {0}};
    struct sw_answer answer = {{sizeof(answer), SW_ANSWER, SW_VERSION, 10, 104}, 8, SW_HELP, {0}};
    unsigned char codes[] = {
        SW_STANDING, SW_SITTING, SW_LYING, SW_UNKNOWN, SW_NO_OBJECT, SW_CUP, SW_PHONE, SW_BOOK,
        SW_NORMAL, SW_UNCERTAIN, SW_CHECKING, SW_ALERT_FAMILY, SW_ALERT_CONTACT,
        SW_NO_ALERT, SW_FAMILY, SW_CONTACT, SW_NONE, SW_FINE, SW_HELP, SW_ACK,
        SW_FRAME, SW_REPORT, SW_STATE, SW_ALERT, SW_ANSWER, SW_VERSION
    };
    return !(fwrite(codes, sizeof(codes), 1, stdout) && fwrite(&frame, sizeof(frame), 1, stdout) &&
             fwrite(&report, sizeof(report), 1, stdout) && fwrite(&state, sizeof(state), 1, stdout) &&
             fwrite(&alert, sizeof(alert), 1, stdout) && fwrite(&answer, sizeof(answer), 1, stdout));
}
