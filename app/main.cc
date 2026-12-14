#include <cstdint>
#include <cstdio>
#include <vector>

#include "sensor/sensor.h"

int main() {
  // Coolant temperature sensor: -40 C .. 150 C across the 0..5 V ADC span.
  const ecu::TemperatureSensor coolant(-40.0, 150.0);

  const std::vector<std::uint16_t> samples = {0, 17, 512, 1024, 2048, 3072, 4095};

  std::printf("%6s %8s %10s %-18s\n", "raw", "volts", "celsius", "status");
  for (const std::uint16_t raw : samples) {
    const ecu::Reading reading = coolant.Convert(raw);
    const std::string_view status = ecu::StatusName(reading.status);
    std::printf("%6u %8.3f %10.2f %-18.*s\n", raw,
                ecu::TemperatureSensor::RawToVolts(raw), reading.value_celsius,
                static_cast<int>(status.size()), status.data());
  }
  return 0;
}
