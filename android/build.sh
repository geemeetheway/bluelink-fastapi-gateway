#!/usr/bin/env bash
# Fabrique build/widget-auto.apk avec les outils Android d'Ubuntu 24.04.
#   ./build.sh                  si les outils sont déjà installés
#   ./build.sh --install-tools  les installe d'abord (administrateur, ou dans Docker)
set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-}" = "--install-tools" ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq openjdk-21-jdk-headless libandroid-23-java \
    libandroid-json-org-java aapt apksigner unzip zipalign dalvik-exchange > /dev/null
fi

ANDROID_JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
JSON_JAR=/usr/share/java/json-android.jar
OUT=build
# Garder ce fichier : Android refuse de mettre à jour une application signée autrement.
KEYSTORE=$OUT/signature.keystore

mkdir -p "$OUT"
rm -rf "$OUT/work"
mkdir -p "$OUT/work/gen" "$OUT/work/classes" "$OUT/work/test"

# La logique, sans téléphone
javac -Xlint:-options -encoding UTF-8 -cp "$JSON_JAR" -d "$OUT/work/test" \
  src/com/geemeetheway/bluelinkwidget/{Apps,Reading,Server}.java \
  test/com/geemeetheway/bluelinkwidget/WidgetTest.java
java -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -cp "$OUT/work/test:$JSON_JAR" \
  com.geemeetheway.bluelinkwidget.WidgetTest

# Android 11 et plus refuse une application dont resources.arsc est compressé (-0)
aapt package -f -0 arsc -M AndroidManifest.xml -S res -I "$ANDROID_JAR" -J "$OUT/work/gen" \
  --min-sdk-version 26 --target-sdk-version 34 -F "$OUT/work/base.apk"
find src "$OUT/work/gen" -name '*.java' > "$OUT/work/sources.txt"
javac -Xlint:-options -source 8 -target 8 -encoding UTF-8 -bootclasspath "$ANDROID_JAR" \
  -d "$OUT/work/classes" @"$OUT/work/sources.txt"
dalvik-exchange --dex --min-sdk-version=26 --output="$OUT/work/classes.dex" "$OUT/work/classes"
(cd "$OUT/work" && aapt add base.apk classes.dex > /dev/null)
zipalign -f 4 "$OUT/work/base.apk" "$OUT/work/aligned.apk"

if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android \
    -alias widget -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Widget auto" 2> /dev/null
fi
apksigner sign --ks "$KEYSTORE" --ks-pass pass:android --out "$OUT/widget-auto.apk" \
  "$OUT/work/aligned.apk"
zipalign -c 4 "$OUT/widget-auto.apk"
unzip -v "$OUT/widget-auto.apk" resources.arsc | grep -q Stored
apksigner verify --min-sdk-version 26 "$OUT/widget-auto.apk"
rm -rf "$OUT/work" "$OUT/widget-auto.apk.idsig"
echo "Prêt : android/$OUT/widget-auto.apk"
