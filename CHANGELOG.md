# Changelog


2.1.1 - December 23, 2026
- Pro: webhooks start right after you press Authenticate.
- The sign-in message says where to use your own Netatmo app instead.

2.1.0 - December 23, 2026
- The Authenticate button is back: sign in without creating a Netatmo developer app.
- Your own app and refresh token still work.

2.0.0 - December 22, 2026
- All new code. About 6 requests an hour to Netatmo, and it keeps running through Netatmo errors.
- Switch each weather station on or off in the configuration.
- Last reading time on every device, and Last update on the controller.
- Restarts itself if its scheduled reads stop.
- New sign-in: paste a refresh token from your Netatmo app. The Authenticate button is gone.
- Controller address changed from "controller" to "ctl".
- Pro: webhooks on top of polling, Test Webhook button, last webhook time.

1.2.1 - December 20, 2026
- Restart Plugin command on the controller.
- Self-restart if the plugin stalls, limited to 3 an hour.
- Finds your stations again if the network was not ready at startup.
- Sign-in fixes; keys and tokens kept out of the log.

1.2.0 - November 6, 2026
- New device definitions, with temperatures shown in the unit you choose.
- Offline values show the right units.

1.1.1 - November 5, 2026
- Shared sign-in through PG3.
- Last update time on the controller and every module.

1.1.0 - November 5, 2026
- Moved to the latest Netatmo service.
- Fixed timestamps, wind and gust values, and online status.

0.1.2
- Maintenance and sign-in updates.

0.1.0 - February 7, 2024
- First version.
