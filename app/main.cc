// Prints a coolant-sensor conversion table.
//
//   bazel run //app:main                 # built-in demo samples
//   bazel run //app:main -- samples.txt  # raw ADC counts from a file
//
// The input file holds one raw ADC count per line. Blank lines are ignored,
// and a '#' starts a comment that runs to the end of the line.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>

#include "sensor/sensor.h"

namespace {

constexpr int kExitUsage = 2;

// Reads raw ADC counts from `path`. Returns false and reports to stderr if the
// file cannot be opened or holds a line that is not a valid count.
bool ReadSamples(const std::string& path, std::vector<std::uint16_t>* out) {
  std::ifstream in(path);
  if (!in) {
    std::fprintf(stderr, "cannot open input file '%s'\n", path.c_str());
    return false;
  }

  std::string line;
  for (int line_number = 1; std::getline(in, line); ++line_number) {
    // Strip any trailing comment, then the surrounding whitespace.
    const std::string_view body =
        std::string_view(line).substr(0, line.find('#'));
    const std::size_t start = body.find_first_not_of(" \t\r\n");
    if (start == std::string::npos) {
      continue;  // Blank line or comment-only line.
    }
    const std::size_t end = body.find_last_not_of(" \t\r\n");
    const std::string token(body.substr(start, end - start + 1));

    std::size_t consumed = 0;
    unsigned long parsed = 0;
    try {
      parsed = std::stoul(token, &consumed);
    } catch (const std::exception&) {
      std::fprintf(stderr, "%s:%d: not a number: '%s'\n", path.c_str(),
                   line_number, token.c_str());
      return false;
    }
    if (consumed != token.size()) {
      std::fprintf(stderr, "%s:%d: trailing characters: '%s'\n", path.c_str(),
                   line_number, token.c_str());
      return false;
    }
    if (parsed > ecu::TemperatureSensor::kAdcMax) {
      std::fprintf(stderr, "%s:%d: raw count %lu exceeds ADC max %u\n",
                   path.c_str(), line_number, parsed,
                   ecu::TemperatureSensor::kAdcMax);
      return false;
    }
    out->push_back(static_cast<std::uint16_t>(parsed));
  }
  return true;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc > 2) {
    std::fprintf(stderr, "usage: %s [samples-file]\n", argv[0]);
    return kExitUsage;
  }

  // Coolant temperature sensor: -40 C .. 150 C across the 0..5 V ADC span.
  const ecu::TemperatureSensor coolant(-40.0, 150.0);

  std::vector<std::uint16_t> samples;
  if (argc == 2) {
    if (!ReadSamples(argv[1], &samples)) {
      return kExitUsage;
    }
  } else {
    samples = {0, 17, 512, 1024, 2048, 3072, 4095};
  }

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
