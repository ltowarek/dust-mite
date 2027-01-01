#include "servo.hpp"
#include "unity.h"

TEST_CASE("servo_pulse_width_at_minus_90_degrees", "[servo]") {
  TEST_ASSERT_EQUAL_UINT32(2400, servo_pulse_width_us(-90));
}

TEST_CASE("servo_pulse_width_at_0_degrees", "[servo]") {
  TEST_ASSERT_EQUAL_UINT32(1450, servo_pulse_width_us(0));
}

TEST_CASE("servo_pulse_width_at_90_degrees", "[servo]") {
  TEST_ASSERT_EQUAL_UINT32(500, servo_pulse_width_us(90));
}
