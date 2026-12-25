#!/bin/bash
# Builds ../../bin/hdfixes.apk (debug-signed). Run from Git Bash in this folder.
set -e
SDK=${ANDROID_HOME:?set ANDROID_HOME to the Android SDK}; BT=$SDK/build-tools/35.0.0; AJ=$SDK/platforms/android-35/android.jar
rm -rf out && mkdir -p out/classes out/dex
javac -source 11 -target 11 -nowarn -cp "$AJ" -d out/classes src/com/jhsc200/bootfix/*.java 2>&1 | grep -v "^warning\|^Note" || true
"$BT/d8.bat" --min-api 30 --output out/dex $(find out/classes -name "*.class")
"$BT/aapt2.exe" link -o out/unsigned.apk -I "$AJ" --manifest AndroidManifest.xml
(cd out/dex && jar uf ../unsigned.apk classes.dex)
"$BT/zipalign.exe" -f 4 out/unsigned.apk out/aligned.apk
"$BT/apksigner.bat" sign --ks ~/.android/debug.keystore --ks-pass pass:android --v4-signing-enabled false --out ../../bin/hdfixes.apk out/aligned.apk
rm -rf out; echo built hdfixes.apk
