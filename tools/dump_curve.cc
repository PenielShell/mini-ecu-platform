// Prints the coolant sensor transfer function as CSV on stdout.
//
//   bazel run //tools:dump_curve -- 64 > curve.csv
//
// The optional argument is the ADC step between rows (default 64).

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string_view>

#include "sensor/sensor.h"

int main(int argc, char** argv) {
  std::uint32_t step = 64;
  if (argc > 1) {
    const int parsed = std::atoi(argv[1]);
    if (parsed <= 0) {
      std::fprintf(stderr, "step must be a positive integer, got '%s'\n",
                   argv[1]);
      return 1;
    }
    step = static_cast<std::uint32_t>(parsed);
  }

  const ecu::TemperatureSensor coolant(-40.0, 150.0);

  std::printf("raw,volts,celsius,status\n");
  for (std::uint32_t raw = 0; raw <= ecu::TemperatureSensor::kAdcMax;
       raw += step) {
    const auto sample = static_cast<std::uint16_t>(raw);
    const ecu::Reading reading = coolant.Convert(sample);
    const std::string_view status = ecu::StatusName(reading.status);
    std::printf("%u,%.4f,%.4f,%.*s\n", raw,
                ecu::TemperatureSensor::RawToVolts(sample),
                reading.value_celsius, static_cast<int>(status.size()),
                status.data());
  }
  return 0;
}
