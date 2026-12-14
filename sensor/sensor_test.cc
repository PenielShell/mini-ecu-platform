#include "sensor/sensor.h"

#include <gtest/gtest.h>

namespace ecu {
namespace {

constexpr double kEps = 1e-6;

TemperatureSensor MakeCoolantSensor() {
  // Typical coolant sensor span.
  return TemperatureSensor(-40.0, 150.0);
}

TEST(TemperatureSensorTest, RawToVoltsSpansReference) {
  EXPECT_NEAR(TemperatureSensor::RawToVolts(0), 0.0, kEps);
  EXPECT_NEAR(TemperatureSensor::RawToVolts(TemperatureSensor::kAdcMax), 5.0,
              kEps);
  EXPECT_NEAR(TemperatureSensor::RawToVolts(2048), 2.5006105, 1e-6);
}

TEST(TemperatureSensorTest, RawToVoltsClampsAboveAdcMax) {
  EXPECT_NEAR(TemperatureSensor::RawToVolts(60000), 5.0, kEps);
}

TEST(TemperatureSensorTest, MidScaleIsMidSpan) {
  const auto sensor = MakeCoolantSensor();
  const Reading reading = sensor.Convert(2048);
  ASSERT_TRUE(reading.ok());
  EXPECT_NEAR(reading.value_celsius, 55.0232, 1e-3);
}

TEST(TemperatureSensorTest, ReportsShortToGround) {
  const auto sensor = MakeCoolantSensor();
  for (std::uint16_t raw : {0, 1, 16}) {
    const Reading reading = sensor.Convert(raw);
    EXPECT_EQ(reading.status, SensorStatus::kShortToGround) << "raw=" << raw;
    EXPECT_FALSE(reading.ok());
  }
}

TEST(TemperatureSensorTest, ReportsShortToSupply) {
  const auto sensor = MakeCoolantSensor();
  for (std::uint16_t raw : {4095, 4094, 4079}) {
    const Reading reading = sensor.Convert(raw);
    EXPECT_EQ(reading.status, SensorStatus::kShortToSupply) << "raw=" << raw;
  }
}

TEST(TemperatureSensorTest, JustInsideGuardBandIsOk) {
  const auto sensor = MakeCoolantSensor();
  EXPECT_TRUE(sensor.Convert(17).ok());
  EXPECT_TRUE(sensor.Convert(4078).ok());
}

TEST(TemperatureSensorTest, SwappedBoundsAreNormalized) {
  const TemperatureSensor sensor(150.0, -40.0);
  EXPECT_NEAR(sensor.min_celsius(), -40.0, kEps);
  EXPECT_NEAR(sensor.max_celsius(), 150.0, kEps);
}

TEST(TemperatureSensorTest, ConversionIsMonotonic) {
  const auto sensor = MakeCoolantSensor();
  double previous = sensor.Convert(17).value_celsius;
  for (std::uint16_t raw = 18; raw < 4079; raw += 37) {
    const Reading reading = sensor.Convert(raw);
    ASSERT_TRUE(reading.ok()) << "raw=" << raw;
    EXPECT_GT(reading.value_celsius, previous) << "raw=" << raw;
    previous = reading.value_celsius;
  }
}

TEST(SensorStatusTest, StatusNamesAreStable) {
  EXPECT_EQ(StatusName(SensorStatus::kOk), "OK");
  EXPECT_EQ(StatusName(SensorStatus::kShortToGround), "SHORT_TO_GROUND");
  EXPECT_EQ(StatusName(SensorStatus::kShortToSupply), "SHORT_TO_SUPPLY");
  EXPECT_EQ(StatusName(SensorStatus::kOutOfRange), "OUT_OF_RANGE");
}

}  // namespace
}  // namespace ecu
