# Atlas Android preview

The debug app uses Kotlin, Compose, Glance, Room and WorkManager. It supports
Android 9 or later. It ships without credentials, routine definitions or sample
transactions. Use test data until verified on a physical device.

## Build

Use JDK 17 and Android SDK platform 35, build tools 35.0.0 and platform tools.
Set ANDROID_HOME to the SDK directory and JAVA_HOME to the JDK directory.
Run in the android directory.

```sh
./gradlew :app:assembleDebug :app:testDebugUnitTest
```

The APK is at `app/build/outputs/apk/debug/app-debug.apk`. It is signed with a
development key and uses the application ID `org.atlas.capture.debug`. Keep
that key for local upgrades. The build on this workstation uses the ignored
project-local SDK and JDK. Run `source .tools/env` from android to use them.

## Try the local preview on Samsung One UI

1. Keep the laptop's API running on port 8097. Confirm that the web preview
   has at least one payment account and one routine for today.
2. On the Galaxy A25, enable developer options by tapping Build number seven
   times under Settings → About phone → Software information. Enable USB
   debugging in Developer options. Connect by a USB data cable, unlock the
   phone and approve this laptop's debugging prompt.
3. From android, run `bash test-phone.sh`. It installs the debug build,
   forwards the phone's loopback port 8097 to the laptop, and opens Atlas.
   With several Android devices connected, set ANDROID_SERIAL first.
4. Leave the debug API address at `http://127.0.0.1:8097` and use the existing
   web preview login. Debug builds can sync through the USB tunnel even when Android
   has no validated network. Release builds require a network connection.
5. Once Today has synced, long-press a blank home-screen area, choose Widgets,
   find Atlas, then add **Atlas routines** and **Atlas spending**. Resize the
   routine widget and tap its title to open Today. Tap **+** on spending to log
   an expense. Use the web app for schedule changes, account setup and reports.

After reconnecting USB, run `adb reverse tcp:8097 tcp:8097` again and select
**Sync now** in Today to retry immediately. A pending routine is saved on the
phone until the API acknowledges it. The spending widget counts only pending
purchases. Resize it to one row for compact entry where supported. A remote API
requires HTTPS. Cleartext is allowed on 127.0.0.1 only in debug builds.
Do not use a production password in the preview. An old preview database
may be unavailable if the laptop's temporary preview is stopped or removed.

## Trial checklist

- Mark one routine from the widget. Undo it. Check the intended date and the
  independent morning and evening occurrences in the browser.
- Save a ₦1,500.05 purchase. Check for one entry of 150005 kobo on the server.
- Disconnect USB, make two changes and save a purchase. Reopen the app.
  Confirm pending data survives. Reconnect, forward the port, select Sync now
  and check that each action was recorded once.
- While disconnected change the same item on both devices. Reconnect and
  explicitly choose the server or device state on Today.
- Try compact and expanded widget sizes, privacy mode, dark mode and a date
  change. Background sync timing depends on Android and One UI power settings.

Session tokens use Android Keystore. Cached records and the outbox live in
app-private Room storage. No passwords are persisted. The cache is bound to
one API and owner. Signing out requires an empty queue and keeps local history.
Do not clear app data or uninstall before pending changes reach the server.
Remove debugging access after testing with `adb reverse --remove tcp:8097`
and disable USB debugging on the phone.

## API integration test

Activate the backend Python environment, then run `bash test-api.sh` from
android. This test uses a disposable database, a temporary API on port 8027
and the Android client's HTTP and reconciliation code on the JVM. It simulates
a lost server response and a competing client edit. Room and Keystore are
substituted with in-memory test implementations. No connected device is used.

## Personal release

The release app uses org.atlas.capture and defaults to the hosted Atlas API.
Its storage and login are separate from the USB preview. From android on the
configured workstation, run the following commands.

```sh
source .tools/env
gradle :app:assembleRelease
bash sign-release.sh
```

Transfer only app/build/outputs/apk/release/atlas.apk to the phone.
Open the installed app, confirm the HTTPS address, sign in, and add the
release widgets from the launcher. Check any pending preview edits before
removing the debug app.

The first signing run creates a private key and password in
~/.local/share/atlas-android-signing. Keep an encrypted backup of this
directory outside the repository. Reuse it and increase versionCode for
updates. If the directory is missing on a new machine, restore it before
signing an update.

While an Atlas activity is open it requests a refresh every minute. Background reconciliation is scheduled every 15 minutes and can be delayed by Android. Local changes request an upload immediately.
