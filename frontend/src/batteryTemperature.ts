import { useEffect, useState } from 'react';

import BatteryTemperature from '../modules/battery-temperature';
import { formatBatteryTemperature } from './batteryTemperatureFormat';

export { formatBatteryTemperature };

/** Live battery temperature in tenths of °C; null when unavailable (non-Android, Expo Go). */
export function useBatteryTemperatureTenths(): number | null {
  const [tenths, setTenths] = useState<number | null>(() => {
    try {
      return BatteryTemperature?.getTemperatureTenthsC() ?? null;
    } catch {
      return null;
    }
  });

  useEffect(() => {
    if (!BatteryTemperature) return;
    try {
      setTenths(BatteryTemperature.getTemperatureTenthsC());
    } catch {
      setTenths(null);
    }
    const subscription = BatteryTemperature.addListener('onTemperatureChange', (event) => {
      setTenths(event.temperatureTenthsC);
    });
    return () => subscription.remove();
  }, []);

  return tenths;
}
