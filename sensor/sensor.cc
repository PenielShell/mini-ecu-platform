#include "sensor/sensor.h"

#include <algorithm>
#include <cstdint>
#include <string_view>

namespace ecu {

std::string_view StatusName(SensorStatus status) {
  switch (status) {
    case SensorStatus::kOk:
      return "OK";
    case SensorStatus::kShortToGround:
      return "SHORT_TO_GROUND";
    case SensorStatus::kShortToSupply:
      return "SHORT_TO_SUPPLY";
    case SensorStatus::kOutOfRange:
      return "OUT_OF_RANGE";
  }
  return "UNKNOWN";
}

TemperatureSensor::TemperatureSensor(double min_celsius, double max_celsius)
    : min_celsius_(std::min(min_celsius, max_celsius)),
      max_celsius_(std::max(min_celsius, max_celsius)) {}

double TemperatureSensor::RawToVolts(std::uint16_t raw) {
  const std::uint16_t clamped = std::min(raw, kAdcMax);
  return (static_cast<double>(clamped) / static_cast<double>(kAdcMax)) *
         kReferenceVolts;
}

Reading TemperatureSensor::Convert(std::uint16_t raw) const {
  if (raw <= kGuardBand) {
    return Reading{min_celsius_, SensorStatus::kShortToGround};
  }
  if (raw >= kAdcMax - kGuardBand) {
    return Reading{max_celsius_, SensorStatus::kShortToSupply};
  }

  const double fraction =
      static_cast<double>(raw) / static_cast<double>(kAdcMax);
  const double celsius =
      min_celsius_ + fraction * (max_celsius_ - min_celsius_);

  if (celsius < min_celsius_ || celsius > max_celsius_) {
    return Reading{celsius, SensorStatus::kOutOfRange};
  }
  return Reading{celsius, SensorStatus::kOk};
}

}  // namespace ecu
