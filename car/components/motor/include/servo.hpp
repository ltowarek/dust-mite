#pragma once

#ifdef __cplusplus
extern "C" {
#endif

#include "stdint.h"
#include "freertos/FreeRTOS.h"

void servo_init();

// Pulse width for a camera angle in degrees; angles beyond ±90 are not clamped.
uint32_t servo_pulse_width_us(int8_t angle);

void move_pan(int8_t angle);
void move_tilt(int8_t angle);

#ifdef __cplusplus
}
#endif
