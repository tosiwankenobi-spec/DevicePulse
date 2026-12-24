export type BatteryTemperatureChangeEvent = {
  temperatureTenthsC: number | null;
};
export type BatteryTemperatureModuleEvents = {
  onTemperatureChange: (event: BatteryTemperatureChangeEvent) => void;
};
