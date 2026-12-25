# Apps that go on with Android 17

| File | What it is | Whose work |
|---|---|---|
| `gtvsettings-base.apk` | Google TV's settings app, build from Google's Android 16 emulator image. Changed: one home-screen entry removed from the manifest, signed again | Google and the Android Open Source Project |
| `gtvsettings.apk` | The same app with our changes: quick settings panel, surround and resolution pages, PIN lock, search key | as above, changes by NENGTI |
| `privapp-permissions-gtv-tvsettings.xml` | Its permission list | Android Open Source Project |
| `franklin-settings-helper.bsdiff` | **Only our changes** to r20's own settings app, so it leaves the settings screens to the app above. The installer takes the app itself from the box | the app: Massacre80; changes by NENGTI |
| `button-mapper.apk` | Remote button mapper | NENGTI |

The settings app is AOSP's [TvSettings](https://android.googlesource.com/platform/packages/apps/TvSettings/) (Apache License 2.0; the text is in
[LICENSE](../LICENSE)) with open libraries: AndroidX, Material Components, SetupDesign and ZXing. **Both APKs are modified and are not
official Google builds.** Google's own typeface, Google Sans, is not open source, so it is not included; the system font is used.

The APKs are signed with the public AOSP test key, because r20 itself is. Anyone can sign with that key: install them only on r20.
