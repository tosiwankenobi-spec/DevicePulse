# DevicePulse 1.0.7 (versionCode 24) — release notes

## What's new
- Battery temperature now shown to one decimal place (e.g. 25.4°C) in Insights > Battery, and on the home Battery card.
- Reading comes live from Android (`BatteryManager.EXTRA_TEMPERATURE`) via a local native module; updates as Android reports changes. No new permissions.
- Devices that don't report a temperature show "Unavailable" instead of a made-up number.

Requested by tester DPC Labs (Twelve Testers, 2026-12-23).

## Upload step (Jeff)
Play Console > DevicePulse > Closed testing – Alpha > Create new release > upload the 1.0.7 AAB > release notes: "Battery temperature to one decimal place in Insights and on the home card." > review and roll out to testers.
