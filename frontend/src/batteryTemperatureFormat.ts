/** Android reports battery temperature in tenths of a degree Celsius. */
export function tenthsToCelsius(tenths: number | null | undefined): number | null {
  if (tenths == null || !Number.isFinite(tenths) || tenths === 0) return null;
  return tenths / 10;
}

export function celsiusToFahrenheit(celsius: number): number {
  return (celsius * 9) / 5 + 32;
}

/** One decimal, e.g. 254 -> "25.4°C" (or "77.7°F"). Null when unavailable. */
export function formatBatteryTemperature(
  tenths: number | null | undefined,
  unit: 'C' | 'F' = 'C',
): string | null {
  const celsius = tenthsToCelsius(tenths);
  if (celsius == null) return null;
  const value = unit === 'F' ? celsiusToFahrenheit(celsius) : celsius;
  return `${value.toFixed(1)}°${unit}`;
}
