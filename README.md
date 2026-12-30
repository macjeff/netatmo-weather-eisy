# NetatmoWeather

**NEW:** Now supports UD Mobile and Alexa direct alerts (requires the [Alexa Devices plugin](https://github.com/macjeff/alexa-devices-eisy)).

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

- **Sign-in has changed:** sign in again, either way under Signing in.
- The controller's address changed from `controller` to `ctl`. Check programs that used the controller.

## Signing in: which way should I use?

**Press Authenticate.** It is the best choice for almost everyone, with nothing to set up:

1. Leave **clientID**, **clientSecret** and **refresh_token** empty.
2. Press **Authenticate** on the plugin's page.
3. Sign in to Netatmo and press **Accept**. Done.

The plugin never sees your Netatmo password and only asks to read your weather station.

**Already signed in with your own app and it works?** Change nothing.

### Your own Netatmo app (only if you need it)

Use this if the button does not work for you, or you want your own request limit.

1. Go to https://dev.netatmo.com/apps, sign in with your Netatmo account and create an app.
2. In the plugin's configuration enter **clientID** and **clientSecret** from that page.
3. On the same page use **Token generator**: tick **read_station**, press **Generate Token**, and paste the **Refresh Token** (not the access token) into **refresh_token**.
4. Save, then restart the plugin.

### If it does not work

- **No Authenticate button, or an error after pressing it:** use your own app, above.
- **"Sign-in was refused":** sign in again the way you did before.
- **"Could not read the station":** usually Netatmo is busy. The plugin tries again by itself.
- Whichever way you signed in last is the one used.

## Units

Set **TEMP_UNIT**: `F` for Fahrenheit, inches, mph and inHg, or `C` for Celsius, millimeters, km/h and millibars.

## Webhooks (Pro)

**What is a webhook?** Normally the plugin has to ask Netatmo for your readings (polling). With a webhook it works the other way round too: when your station uploads, Netatmo sends the new readings straight to your eisy, so you don't wait for the next time the plugin asks. In testing, messages arrived about every 10 minutes. How often they come is up to Netatmo.

Polling never stops. The plugin still reads your station about every 10 minutes, so you keep getting data even if no messages arrive. Readings from a message go to your devices at once, and a later read with older data does not replace them.

**Setting up webhooks**

1. Sign in (see Signing in above).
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

## Phone alerts (UD Mobile)

Supports direct UD Mobile alerts, with no program to write: a station or module going offline and a low module battery. Off until you turn them on.

1. On your phone, install the UD Mobile app, sign in to this eisy and allow notifications.
2. In this plugin's Configuration, add a custom parameter named `phone_alerts` with the value `yes`, and Save.
3. Optional: to alert one UD Mobile group only, add `alert_group` with the group's name exactly as UD Mobile shows it.
4. Optional: add `alert_skip` with the alerts you do not want, separated by commas: station, battery.
5. Reload the eisy page, open the Netatmo Controller node and press **Send Test Alert**.

## Alexa alerts

Supports Alexa alerts (requires the Alexa Devices plugin): your Echo or speaker group says the same alerts. Off until you turn them on.

1. Install **Alexa Devices**, version 2.2 or newer (2.1 works with Echo numbers only), from the eisy plugin store, and sign it in to Amazon. Page: https://github.com/macjeff/alexa-devices-eisy Forum: https://forum.universal-devices.com/topic/47873-alexa-devices-21-speaks-for-other-plugins/
2. In this plugin's Configuration, add `alexa_alerts` with the value `yes`, and Save.
3. Choose the Echo (optional): see **Pick which Echo speaks** below. Leave `alexa_device` empty and every Echo speaks.
4. Optional: `alexa_message` for your own wording, with {what} where the alert goes. Start it with `[announce]` for a chime.
5. Press **Send Test Alert**. The Echo says it within a few seconds.

- **alexa_device**: which Echo or speaker group speaks. Leave it empty and every Echo speaks. To use one, type its **name** (for example `Kitchen`) or its **number** (for example `5`). Capitals, spaces and apostrophes do not matter: `Jeffs office` finds Jeff's office. Names need Alexa Devices 2.2 or newer. See "Pick which Echo speaks" below for how to find the name and the number.

### Pick which Echo speaks

By default every Echo speaks. To use just one:

1. In eisy-ui, open the **Alexa Devices** plugin and click its **Announcements** node.
2. Press **Set Target**. The list shows every Echo and speaker group with its number, like **Kitchen (5)** or **Jeffs office (11)**. Do not choose one; just read it and close the list.
3. Open this plugin's **Configuration** page, add the setting **alexa_device**, and type the name (`Kitchen`) or the number (`5`). Press **Save**.
4. Press **Send Test Alert** on this plugin's controller node and listen. The Echo you picked should speak.

Good to know:
- A name or a number both work. Names are easier to read; numbers are shorter.
- If two Echos have similar names, type the whole name. A name that fits two Echos is refused, and the log says so.
- If the name matches no Echo, nothing is spoken and the log says "no Echo called ...". Check the spelling against the Set Target list.
- Speaker groups work too, so one group can reach many Echos.
- If you ever delete and reinstall Alexa Devices, names keep working, but numbers might change. Check the Set Target list again.
- To pick the Echo for one message only, start `alexa_message` with `[device Kitchen]` or `[device 5]`. Start it with `[announce]` for the announcement chime. You can use both: `[device Kitchen] [announce] Heads up. {what}`.

`alert_skip` applies to both. Alerts are checked once a minute, starting a few minutes after the plugin starts. They are extra notice only.

## Plugin notices

The messages this plugin shows on its own page about a problem (a failed sign-in, a lost connection and the like) can also alert you. Each is a separate setting, off until you add it: add a custom parameter named `Alert on plugin problem to UD Mobile` with the value `yes`, and/or one named `Alert on plugin problem to Alexa` with the value `yes`, then Save. Optional: `notice_group` sends the UD Mobile ones to another group than `alert_group`. Each problem is sent once, when it first appears. Alexa speaks on the Echo or speaker group set in `alexa_device` (empty or 0 is All Devices) and needs the Alexa Devices plugin.
