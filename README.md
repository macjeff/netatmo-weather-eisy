# NetatmoWeather

Shows your Netatmo weather station in eisy: the main indoor unit, extra indoor modules, outdoor module, rain gauge and wind gauge, with temperature, humidity, CO2, noise, pressure, rain, wind, battery, signal and offline status.

Put your Netatmo weather station to work in your house: eisy programs can act on temperature, humidity, CO2, noise, pressure, rain and wind.

There are two editions, both in the eisy plugin store under **NetatmoWeather**: Standard, and Pro, which adds webhooks (Netatmo sends your readings to your eisy as your station uploads them). This repository holds the Standard code.

## Standard and Pro

| | Standard | Pro |
|---|---|---|
| Reads your station about every 10 minutes | Yes | Yes |
| All modules: indoor, outdoor, rain, wind | Yes | Yes |
| Webhooks: Netatmo sends readings to your eisy | No | Yes |
| Last webhook time, message count, Test Webhook button | No | Yes |

At this time there is no way to upgrade to Pro due to limitations on the UD side.

## Updating from the earlier NetatmoWeather (0.x)

- **Sign-in has changed:** the Authenticate button is gone. Follow Setup below and paste a refresh token.
- The controller's address changed from `controller` to `ctl`. Check programs that used the controller.

## Setup

1. Go to https://dev.netatmo.com/apps, sign in with your Netatmo account and create an app (or open your app).
2. In the plugin's configuration enter **clientID** and **clientSecret** from that page.
3. On the same page use **Token generator**: tick the scope **read_station**, press **Generate Token**, and paste the **Refresh Token** (not the access token) into **refresh_token**.
4. Set **TEMP_UNIT**: `F` for Fahrenheit, inches, mph and inHg, or `C` for Celsius, millimeters, km/h and millibars.
5. Save, then restart the plugin.

The plugin saves the newest token itself. Paste a new one only if the plugin says Netatmo refused the sign-in.

## Webhooks (Pro)

**What is a webhook?** Normally the plugin has to ask Netatmo for your readings (polling). With a webhook it works the other way round too: when your station uploads, Netatmo sends the new readings straight to your eisy, so you don't wait for the next time the plugin asks. In testing, messages arrived about every 10 minutes. How often they come is up to Netatmo.

Polling never stops. The plugin still reads your station about every 10 minutes, so you keep getting data even if no messages arrive. Readings from a message go to your devices at once, and a later read with older data does not replace them.

**Setting up webhooks**

1. Finish the sign-in setup above.
2. Turn on PG3 Remote Access for your eisy: log in at https://my.isy.io, then **Select Tool | PG3 | Remote connection**. It should read **Current status: Connected**. If you have to turn it on, your eisy will reboot.
3. In the plugin's configuration leave **Use webhooks** checked (it is on by default).
4. Restart the plugin. It tests the connection and registers your eisy's address with your Netatmo app.
5. On the controller, **Connection** should show **Polling + webhooks**. Press **Test Webhook** at any time; **Webhook test** should show **Success**.

**On the controller**

- **Connection**: Polling, Polling + webhooks, or Webhooks not working (polling carries on).
- **Webhook messages**: how many have arrived since the plugin started.
- **Last webhook**: when the latest one arrived.
- **Webhook test** and the **Test Webhook** button.

**Good to know**

- Messages travel through the Universal Devices portal.
- Readings are used only when the message carries Netatmo's signature for your app.
- Each message is saved in the plugin's folder on your eisy.
- Unchecking **Use webhooks** removes the address from Netatmo and leaves polling only.

## Also

- **Station on/off:** each weather station on your account gets a configuration line named **Station <name>**. `1` includes it (the default). Set it to `0` and save: its devices are removed at the next reading (or press **Force Update**). Set it back to `1` to add them again.
- **Last update** on the controller shows when your station was last read.
- The plugin restarts itself if its scheduled reads stop for an hour. To change that, add a configuration line **WATCHDOG_TIMEOUT** (seconds, `0` turns it off).
- **Force Update** (controller or any device) reads the station right away. **Restart Plugin** restarts without removing anything.
- A module's **Connected** item shows Offline when Netatmo says it is unreachable. The controller **Status** shows Not Connected when the plugin cannot reach Netatmo.
