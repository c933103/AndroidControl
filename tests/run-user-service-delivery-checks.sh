#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
source_file=${PROVIDER_SOURCE:-manager/src/main/java/org/androidcontrol/app/ShizukuManagerProvider.kt}
"${KOTLINC:-kotlinc}" "$source_file" tests/user-service-delivery-fixture/*.kt -d "$out/classes"
for test in timeout success async-success failed-attach interrupted missing-data; do
    "${KOTLIN:-kotlin}" -classpath "$out/classes" org.androidcontrol.app.ProviderTestKt "$test"
done
