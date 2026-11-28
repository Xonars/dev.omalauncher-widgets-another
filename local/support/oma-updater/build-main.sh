#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk
export ANDROID_HOME=/root/android-sdk
if [ "$#" -eq 0 ]; then set -- :app:assembleDebug; fi
exec /root/build-downloads/gradle-9.8.0/bin/gradle --no-daemon --max-workers=1 -Dorg.gradle.jvmargs="-Xmx1024m -Dfile.encoding=UTF-8" -Pandroid.aapt2FromMavenOverride=/root/android-sdk/build-tools/37.0.0/aapt2 -Pkotlin.compiler.execution.strategy=in-process "$@"
