# Android widget

Shows the battery level, range, doors and time of the last reading on the home screen. A tap opens the page; the arrow asks the server again. It never wakes the car, and never contacts Hyundai: it only reads the last status stored by the gateway.

## Set up

1. Set `READ_API_KEY` in `.env`, different from the other keys, then run `docker compose up -d --force-recreate api`. This key reads the widget data and nothing else.
2. Copy `widget-auto.apk` to the phone and open it. Android asks for permission to install an app from this source.
3. Open **Widget auto**, enter the `https` address of the page and the key.
4. Long-press the home screen, then **Widgets**, then **Widget auto**.

Tailscale must be on. When the server cannot be reached, the widget says so and keeps the last known values with their time.

## Build it

With Docker, from the root of the project:

```bash
docker run --rm -v "${PWD}:/src" ubuntu:24.04 /src/android/build.sh --install-tools
```

The file appears in `android/build/`. Keep `android/build/signature.keystore`: Android only updates an app signed with the same key. To replace a widget signed elsewhere, uninstall it first.

The build uses the Android tools packaged by Ubuntu, without Gradle or any library. It requires Android 8 or later on the phone.
