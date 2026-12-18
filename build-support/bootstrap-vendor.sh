#!/usr/bin/env bash
# Run from the repository root, using the same local repository as the build.
set -euo pipefail
: "${FREECOL_M2:?Set FREECOL_M2 to an absolute local Maven repository}"
[[ "$FREECOL_M2" = /* ]] || { echo "FREECOL_M2 must be absolute" >&2; exit 1; }
mkdir -p "$FREECOL_M2"
(
  set -euo pipefail
  install_vendor() {
    local file=$1 artifact=$2 version=$3 digest=$4
    printf '%s  %s\n' "$digest" "jars/$file" | sha256sum -c -
    ./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" \
      org.apache.maven.plugins:maven-install-plugin:3.1.4:install-file \
      -Dfile="jars/$file" -DgroupId=org.freecol.vendor -DartifactId="$artifact" \
      -Dversion="$version" -Dpackaging=jar -DgeneratePom=true
  }
  install_vendor cortado-0.6.0.jar cortado 0.6.0 4780899041a3561d267b4f58f63084a5e11b52f909164fcdc34bc908b81111cb
  install_vendor findbugs-annotations.jar findbugs-annotations 3.0.1 c9e8c2ad6bdc08f822ba326e94efa4db4224a1cfab8736d461b762f13ca14730
  install_vendor jogg-0.0.17.jar jogg 0.0.17 16c25655d898985471536f0592c494c86162671cc76a0491b689922e762b9cb0
  install_vendor jorbis-0.0.17.jar jorbis 0.0.17 3e6233177542120d5be0c91e9a8d36964ef76a4db9cae4f30f6780dbf09e26ef
)
