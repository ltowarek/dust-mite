#include <string>
#include "telemetry_types.hpp"
#include "unity.h"

TEST_CASE("telemetry_reading_converts_to_json", "[telemetry_json]") {
  telemetry_reading_t reading = {
      "2024-01-15T10:30:00Z",  -65, 2.5f, {0.25f, 0.5f, 0.75f}, {1.25f, 1.5f, 1.75f},
      {-0.25f, -0.5f, -0.75f}, 100};
  cJSON* expected = cJSON_Parse(R"({
    "timestamp": "2024-01-15T10:30:00Z",
    "rssi": -65,
    "speed": 2.5,
    "accelerometer": {"x": 0.25, "y": 0.5, "z": 0.75},
    "magnetometer": {"x": 1.25, "y": 1.5, "z": 1.75},
    "gyroscope": {"x": -0.25, "y": -0.5, "z": -0.75},
    "distance_ahead": 100
  })");

  cJSON* actual = convert_telemetry_reading_to_json(reading);
  TEST_ASSERT_NOT_NULL(actual);
  char* printed = cJSON_PrintUnformatted(actual);
  std::string actual_json = printed;
  cJSON_free(printed);
  bool equal = cJSON_Compare(actual, expected, true);
  cJSON_Delete(actual);
  cJSON_Delete(expected);

  TEST_ASSERT_TRUE_MESSAGE(equal, actual_json.c_str());
}
