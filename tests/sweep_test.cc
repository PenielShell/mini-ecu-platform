#include <cstdint>

#include <gtest/gtest.h>

#include "sensor/sensor.h"

namespace ecu {
namespace {

// Sweeps the whole ADC range and asserts the sensor never produces a value
// outside its declared span, and never an unexpected status.
TEST(SweepTest, FullAdcSweepStaysWithinSpan) {
  const TemperatureSensor coolant(-40.0, 150.0);

  for (std::uint32_t raw = 0; raw <= TemperatureSensor::kAdcMax; ++raw) {
    const Reading reading = coolant.Convert(static_cast<std::uint16_t>(raw));

    EXPECT_GE(reading.value_celsius, coolant.min_celsius()) << "raw=" << raw;
    EXPECT_LE(reading.value_celsius, coolant.max_celsius()) << "raw=" << raw;
    EXPECT_NE(reading.status, SensorStatus::kOutOfRange) << "raw=" << raw;
  }
}

TEST(SweepTest, GuardBandsBookendTheSweep) {
  const TemperatureSensor coolant(-40.0, 150.0);

  int ground_faults = 0;
  int supply_faults = 0;
  int ok_readings = 0;
  for (std::uint32_t raw = 0; raw <= TemperatureSensor::kAdcMax; ++raw) {
    switch (coolant.Convert(static_cast<std::uint16_t>(raw)).status) {
      case SensorStatus::kShortToGround:
        ++ground_faults;
        break;
      case SensorStatus::kShortToSupply:
        ++supply_faults;
        break;
      case SensorStatus::kOk:
        ++ok_readings;
        break;
      case SensorStatus::kOutOfRange:
        FAIL() << "unexpected out-of-range at raw=" << raw;
    }
  }

  EXPECT_EQ(ground_faults, TemperatureSensor::kGuardBand + 1);
  EXPECT_EQ(supply_faults, TemperatureSensor::kGuardBand + 1);
  EXPECT_EQ(ok_readings,
            TemperatureSensor::kAdcMax + 1 - ground_faults - supply_faults);
}

}  // namespace
}  // namespace ecu
