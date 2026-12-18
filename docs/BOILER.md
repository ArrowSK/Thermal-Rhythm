# Gentle heating for modulating boilers

Use this option when one room thermostat can ask the boiler for more or less heat. Thermal Rhythm adjusts the room temperature requested from the thermostat. The thermostat and boiler still decide how much heat to produce.

## Should I turn it on?

| What you can confirm | What to choose |
| --- | --- |
| Your thermostat shows an active OpenTherm connection or your installer confirms another modulating connection. You have a separate temperature sensor in the same room. | Turn on **Use gentle heating for a modulating boiler**. |
| Your thermostat uses an on/off relay, even if the boiler itself can vary its flame. | Leave it off. |
| You only know the boiler model, see a flame icon or can change the temperature in Home Assistant. | Leave it off until you confirm the connection. |

Check the thermostat’s system information or installation record. A manual listing several supported connections cannot tell you which one was installed. If you need to ask the installer, ask “Does my room thermostat request different heat levels, or does it only switch the boiler on and off?” You do not need to open the boiler or change its wiring.

## Set it up

1. In a new zone, open **Select your equipment**. For an existing zone, open the integration settings and choose **Start here — essentials**.
2. Select **Heating only** or **Separate heating and cooling devices**. Use the boiler thermostat as the main device. Choose a separate room sensor away from radiators and direct sunlight.
3. Enable **Use gentle heating for a modulating boiler** and save. Check the zone’s control status. Saving settings can pause control. For a new installation, follow [Enable automatic control](GETTING_STARTED.md#5-enable-automatic-control-after-verification).

The option works during normal automatic control. It does not activate equipment by itself. A replacement main thermostat needs a new opt-in. To go back to standard heating, clear the same checkbox, save and check the zone’s control status. Your schedule and protection settings stay in place.

## Why might the thermostat show a different number?

Suppose your schedule calls for **22 °C**. If the room stays at **21.5 °C**, the thermostat may be asked for **22.5 °C**. Overview keeps **22 °C** as your comfort target and explains the adjustment. You do not need to change the schedule to compensate.

- The starting point is the scheduled temperature rounded for the thermostat. A rolling median of room reports over three minutes limits the influence of a single unusual reading.
- A difference greater than 0.3 °C must persist for three minutes with a confirming sensor report. Rechecking an unchanged report does not count. A slow sensor can delay adjustments.
- Corrections are limited to 0.5 °C above or below the rounded target, with at least ten minutes between ordinary correction changes. A reversal goes through zero. Device limits, supported increments and heating/cooling separation can reduce or prevent a correction.
- With separate heating and cooling devices, an active heating thermostat can keep its comfort target within 0.3 °C of the target instead of switching immediately to standby. Once the room is warmer than this band, normal standby rules apply. A configured protected minimum of 20 °C stays at 20 °C if supported by the device. A thermostat already in protected standby waits for normal demand.
- Schedule changes, manual holds, window actions, frost and pet protection, cooling, faults and backup operation use their existing rules without waiting for the correction timer. A sensor change clears the filter.

Use one primary heating thermostat. Shared room demand, on/off demand switching, native valve controls, heating-only backup configurations, external controllers, responsive offsets and calibration are incompatible with this option. Combined systems keep their existing backup and cooling safeguards.

## Check the result

Look below the zone name on **Overview**. **Modulating boiler** means the gentle heating option is selected. The adjacent text shows whether it is waiting for checks, paused, in protected standby, following the schedule or adjusting the thermostat target. Both dashboard styles show the same status. Actual burner power is unknown from this indicator.

Open **Configuration** and expand **Gentle heating**. When the thermostat reports heating activity, you can see completed heating periods and periods shorter than five minutes since setup or reload. Incomplete periods and gaps are excluded. These figures describe thermostat reports. They cannot establish burner starts, gas consumption or savings.

To assess the effect, compare room comfort and metered heating use over two similar weeks with comparable outdoor temperatures, schedules and occupancy. Account for hot water if it uses the same gas meter. There is no required comparison period.
