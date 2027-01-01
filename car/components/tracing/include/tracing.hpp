#pragma once

#include "opentelemetry/context/context.h"
#include <cJSON.h>
#include <map>
#include <string>

// Each tracing_inject sets the current context's W3C Trace Context fields, traceparent and
// tracestate, on an outgoing message, replacing any it already holds and leaving out any the
// context does not set.

// cJSON is taken by pointer, not by reference: ESP-IDF's malloc aligns cJSON nodes to only 4 bytes
// (https://github.com/espressif/esp-idf/issues/18685), while cJSON holds a double and needs 8, and
// binding a reference to such a node is undefined behaviour that UBSan reports.
void tracing_inject(cJSON* obj);
// For a message with headers, such as a Camera stream part, keyed by header name.
void tracing_inject(std::map<std::string, std::string>& headers);
opentelemetry::context::Context tracing_extract(const cJSON* obj);
