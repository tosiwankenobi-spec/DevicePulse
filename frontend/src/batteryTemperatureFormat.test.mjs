import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  celsiusToFahrenheit,
  formatBatteryTemperature,
  tenthsToCelsius,
} from './batteryTemperatureFormat.ts';

test('tenths to celsius', () => {
  assert.equal(tenthsToCelsius(254), 25.4);
  assert.equal(tenthsToCelsius(-50), -5);
  assert.equal(tenthsToCelsius(0), null);
  assert.equal(tenthsToCelsius(null), null);
  assert.equal(tenthsToCelsius(undefined), null);
});

test('format one decimal', () => {
  assert.equal(formatBatteryTemperature(254), '25.4°C');
  assert.equal(formatBatteryTemperature(250), '25.0°C');
  assert.equal(formatBatteryTemperature(254, 'F'), '77.7°F');
  assert.equal(formatBatteryTemperature(null), null);
});

test('fahrenheit conversion', () => {
  assert.equal(celsiusToFahrenheit(0), 32);
  assert.equal(celsiusToFahrenheit(100), 212);
});
