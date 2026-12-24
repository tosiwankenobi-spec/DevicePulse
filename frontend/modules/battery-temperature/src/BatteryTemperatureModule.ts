import { NativeModule, requireOptionalNativeModule } from 'expo-modules-core';
import { BatteryTemperatureModuleEvents } from './BatteryTemperature.types';
declare class BatteryTemperatureNativeModule extends NativeModule<BatteryTemperatureModuleEvents> {
  getTemperatureTenthsC(): number | null;
}
export default requireOptionalNativeModule<BatteryTemperatureNativeModule>('BatteryTemperature');
