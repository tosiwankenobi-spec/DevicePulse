package ca.verolane.devicepulse.batterytemperature

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class BatteryTemperatureModule : Module() {
  private var receiver: BroadcastReceiver? = null

  private fun temperatureTenthsC(intent: Intent?): Int? {
    if (intent == null || !intent.hasExtra(BatteryManager.EXTRA_TEMPERATURE)) return null
    val tenths = intent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE)
    return if (tenths == Int.MIN_VALUE || tenths == 0) null else tenths
  }

  private fun currentTemperatureTenthsC(): Int? {
    val context = appContext.reactContext ?: return null
    val sticky = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    return temperatureTenthsC(sticky)
  }

  override fun definition() = ModuleDefinition {
    Name("BatteryTemperature")
    Events("onTemperatureChange")

    // Tenths of a degree Celsius (254 = 25.4 C), null when unavailable.
    // Reading battery status needs no Android permission.
    Function("getTemperatureTenthsC") {
      currentTemperatureTenthsC()
    }

    OnStartObserving {
      val context = appContext.reactContext ?: return@OnStartObserving
      if (receiver != null) return@OnStartObserving
      val created = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
          sendEvent("onTemperatureChange", mapOf("temperatureTenthsC" to temperatureTenthsC(intent)))
        }
      }
      receiver = created
      context.registerReceiver(created, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    }

    OnStopObserving {
      val context = appContext.reactContext
      val registered = receiver
      receiver = null
      if (context != null && registered != null) {
        try { context.unregisterReceiver(registered) } catch (_: IllegalArgumentException) {}
      }
    }
  }
}
