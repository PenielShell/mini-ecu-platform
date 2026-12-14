#ifndef SENSOR_SENSOR_H_
#define SENSOR_SENSOR_H_

#include <cstdint>
#include <string_view>

namespace ecu {

// Status of a single conversion, mirroring the usual ECU diagnostic states.
enum class SensorStatus {
  kOk,
  kShortToGround,  // Raw value pinned at/near the bottom of the ADC range.
  kShortToSupply,  // Raw value pinned at/near the top of the ADC range.
  kOutOfRange,     // Converted value outside the sensor's plausible range.
};

// Result of converting one raw ADC sample.
struct Reading {
  double value_celsius = 0.0;
  SensorStatus status = SensorStatus::kOk;

  bool ok() const { return status == SensorStatus::kOk; }
};

// Human-readable name for a status, for logging.
std::string_view StatusName(SensorStatus status);

// A 12-bit analog temperature sensor with a linear transfer function.
//
// The ADC reports 0..4095 counts across 0..5 V. The sensor maps that voltage
// range linearly onto [min_celsius, max_celsius]. Samples sitting in the
// bottom or top guard band are reported as wiring faults rather than values.
class TemperatureSensor {
 public:
  static constexpr std::uint16_t kAdcMax = 4095;
  static constexpr double kReferenceVolts = 5.0;
  static constexpr std::uint16_t kGuardBand = 16;

  TemperatureSensor(double min_celsius, double max_celsius);

  // Converts a raw ADC count into a temperature reading.
  Reading Convert(std::uint16_t raw) const;

  // Raw count -> volts at the ADC pin.
  static double RawToVolts(std::uint16_t raw);

  double min_celsius() const { return min_celsius_; }
  double max_celsius() const { return max_celsius_; }

 private:
  double min_celsius_;
  double max_celsius_;
};

}  // namespace ecu

#endif  // SENSOR_SENSOR_H_
