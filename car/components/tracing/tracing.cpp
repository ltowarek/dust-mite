#include "tracing.hpp"

#include "opentelemetry/context/context.h"
#include "opentelemetry/context/runtime_context.h"
#include "opentelemetry/context/propagation/global_propagator.h"
#include "opentelemetry/context/propagation/text_map_propagator.h"
#include "opentelemetry/nostd/string_view.h"

#include <cJSON.h>
#include <map>
#include <string>

namespace {

class CJsonCarrier : public opentelemetry::context::propagation::TextMapCarrier {
 public:
  explicit CJsonCarrier(cJSON* obj) : obj_(obj) {}

  [[nodiscard]] opentelemetry::nostd::string_view Get(
      opentelemetry::nostd::string_view key) const noexcept override {
    std::string k(key.data(), key.size());
    const cJSON* item = cJSON_GetObjectItemCaseSensitive(obj_, k.c_str());
    if (item == nullptr || !cJSON_IsString(item) || item->valuestring == nullptr) {
      return {};
    }
    return {item->valuestring};
  }

  void Set(opentelemetry::nostd::string_view key,
           opentelemetry::nostd::string_view value) noexcept override {
    if (value.empty()) {
      return;
    }
    const std::string name(key.data(), key.size());
    const std::string text(value.data(), value.size());
    cJSON_DeleteItemFromObjectCaseSensitive(obj_, name.c_str());
    cJSON_AddStringToObject(obj_, name.c_str(), text.c_str());
  }

 private:
  cJSON* obj_;
};

// Only injected into, so Get finds nothing.
class HeadersCarrier : public opentelemetry::context::propagation::TextMapCarrier {
 public:
  explicit HeadersCarrier(std::map<std::string, std::string>& headers) : headers_(headers) {}

  [[nodiscard]] opentelemetry::nostd::string_view Get(
      opentelemetry::nostd::string_view /*key*/) const noexcept override {
    return {};
  }

  void Set(opentelemetry::nostd::string_view key,
           opentelemetry::nostd::string_view value) noexcept override {
    if (value.empty()) {
      return;
    }
    headers_[std::string(key.data(), key.size())].assign(value.data(), value.size());
  }

 private:
  std::map<std::string, std::string>& headers_;
};

void inject(opentelemetry::context::propagation::TextMapCarrier& carrier) {
  auto propagator =
      opentelemetry::context::propagation::GlobalTextMapPropagator::GetGlobalPropagator();
  if (!propagator) {
    return;
  }
  propagator->Inject(carrier, opentelemetry::context::RuntimeContext::GetCurrent());
}

}  // namespace

void tracing_inject(cJSON* obj) {
  CJsonCarrier carrier(obj);
  inject(carrier);
}

void tracing_inject(std::map<std::string, std::string>& headers) {
  HeadersCarrier carrier(headers);
  inject(carrier);
}

opentelemetry::context::Context tracing_extract(const cJSON* obj) {
  auto current = opentelemetry::context::RuntimeContext::GetCurrent();
  auto propagator =
      opentelemetry::context::propagation::GlobalTextMapPropagator::GetGlobalPropagator();
  if (!propagator) {
    return current;
  }
  // The carrier only reads here, but it also implements Set, so it holds a non-const pointer.
  CJsonCarrier carrier(const_cast<cJSON*>(obj));
  return propagator->Extract(carrier, current);
}
