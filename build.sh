#!/usr/bin/env bash
#
# Сборка мобильного мода Яндекс Музыки (Android).
# Пайплайн: (распаковка .apks/.xapk/.apkm + APKEditor merge) -> apktool decode
#           -> scripts/prepare-apk.py (патчи + очистка сплитов + minSdk)
#           -> apktool build -> zipalign (16KB/4KB) + подпись -> проверка APK.
#
# Использование:
#   KEYSTORE=path/to/keystore.jks ./build.sh <base.apk|app.apks|app.xapk|split_dir> [output.apk]

set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage: ./build.sh <input.apk|input.apks|input.xapk|input.apkm|split_dir> [output.apk]

Environment variables:
  APKEDITOR_JAR        Path to APKEditor jar (default: tools/APKEditor-1.4.9.jar)
  APKTOOL_JAR          Path to apktool jar   (default: tools/apktool_3.0.3.jar)
  SIGNER_JAR           Path to uber-apk-signer jar (default: tools/uber-apk-signer-1.3.0.jar)
  KEYSTORE             Path to signing keystore (.jks/.keystore/.p12) [required]
  KS_ALIAS             Key alias (default: ymmod)
  KS_PASS              Keystore password (prompted interactively if unset)
  KS_KEY_PASS          Private key password (default: value of KS_PASS)
  MIN_SDK              Target minSdkVersion in apktool.yml (default: 26; set empty to keep original)
  SKIP_QUALITY_PATCHES Set to 1 to skip forced LOSSLESS quality mapper patches
  STRICT_TARGETS       Set to 1 to fail if a patch target is missing in decoded APK
  JAVA_HEAP            JVM max heap size (default: 4g)
  JAVA_OPTS            Extra JVM options
  USE_APKSIGNER        auto|always|never (default: auto; prefers Android SDK zipalign + apksigner)
  KEEP_WORK            Set to 1 to preserve temp work directory for debugging
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] || [ -z "${1:-}" ]; then
  usage
  exit "$([ -n "${1:-}" ] && echo 0 || echo 1)"
fi

INPUT="$1"
OUTPUT="${2:-YandexMusic-mod.apk}"

APKEDITOR_JAR="${APKEDITOR_JAR:-$REPO_ROOT/tools/APKEditor-1.4.9.jar}"
APKTOOL_JAR="${APKTOOL_JAR:-$REPO_ROOT/tools/apktool_3.0.3.jar}"
SIGNER_JAR="${SIGNER_JAR:-$REPO_ROOT/tools/uber-apk-signer-1.3.0.jar}"
KEYSTORE="${KEYSTORE:-}"
KS_ALIAS="${KS_ALIAS:-ymmod}"
MIN_SDK="${MIN_SDK-26}"
SKIP_QUALITY_PATCHES="${SKIP_QUALITY_PATCHES:-0}"
STRICT_TARGETS="${STRICT_TARGETS:-0}"
JAVA_HEAP="${JAVA_HEAP:-4g}"
USE_APKSIGNER="${USE_APKSIGNER:-auto}"
KEEP_WORK="${KEEP_WORK:-0}"

# 1. Dependency checks
command -v java >/dev/null 2>&1 || { echo "ERROR: java not found in PATH" >&2; exit 1; }
JAVA_VER_STR="$(java -version 2>&1 | head -n 1)"
JAVA_MAJOR="$(printf '%s\n' "$JAVA_VER_STR" | sed -E 's/.*version "([0-9]+)(\.[0-9]+)?.*/\1/')"
if ! [[ "$JAVA_MAJOR" =~ ^[0-9]+$ ]] || [ "$JAVA_MAJOR" -lt 17 ]; then
  echo "ERROR: Java 17+ is required (detected: $JAVA_VER_STR)" >&2
  exit 1
fi

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi
[ -n "$PYTHON_BIN" ] || { echo "ERROR: python3 is required" >&2; exit 1; }

[ -e "$INPUT" ] || { echo "ERROR: input does not exist: $INPUT" >&2; exit 1; }
[ -f "$APKTOOL_JAR" ] || { echo "ERROR: missing $APKTOOL_JAR (run scripts/download-tools.sh)" >&2; exit 1; }
[ -n "$KEYSTORE" ] && [ -f "$KEYSTORE" ] || { echo "ERROR: KEYSTORE is not set or file not found: $KEYSTORE" >&2; exit 1; }

if [ -z "${KS_PASS+x}" ]; then
  read -rsp "Keystore password for $KEYSTORE: " KS_PASS
  echo >&2
fi
KS_KEY_PASS="${KS_KEY_PASS-$KS_PASS}"

JAVA_ARGS=("-Xmx${JAVA_HEAP}")
if [ -n "${JAVA_OPTS:-}" ]; then
  # shellcheck disable=SC2206
  EXTRA_OPTS=($JAVA_OPTS)
  JAVA_ARGS+=("${EXTRA_OPTS[@]}")
fi

# 2. Temporary workspace
WORK="$(mktemp -d "${TMPDIR:-/tmp}/ymmod.XXXXXX")"
cleanup() {
  if [ "$KEEP_WORK" = "1" ]; then
    echo "KEEP_WORK=1: preserving workspace $WORK"
  else
    rm -rf -- "$WORK"
  fi
}
trap cleanup EXIT

extract_zip() {
  local archive="$1" dest="$2"
  mkdir -p -- "$dest"
  if command -v unzip >/dev/null 2>&1; then
    unzip -q -o -- "$archive" -d "$dest"
  else
    "$PYTHON_BIN" - "$archive" "$dest" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], "r") as zf:
    zf.extractall(sys.argv[2])
PY
  fi
}

# 3. Prepare merged APK
INPUT_LOWER="$(printf '%s' "$INPUT" | tr '[:upper:]' '[:lower:]')"
if [ -d "$INPUT" ]; then
  [ -f "$APKEDITOR_JAR" ] || { echo "ERROR: missing $APKEDITOR_JAR (run scripts/download-tools.sh)" >&2; exit 1; }
  echo "[1/6] Merging split APK directory via APKEditor..."
  java "${JAVA_ARGS[@]}" -jar "$APKEDITOR_JAR" m -i "$INPUT" -o "$WORK/merged.apk"
elif [[ "$INPUT_LOWER" == *.apks || "$INPUT_LOWER" == *.xapk || "$INPUT_LOWER" == *.apkm ]]; then
  echo "[1/6] Extracting split archive: $INPUT"
  extract_zip "$INPUT" "$WORK/extracted"
  mkdir -p -- "$WORK/splits"
  APK_COUNT=0
  while IFS= read -r -d '' apk_file; do
    base="$(basename -- "$apk_file")"
    cp -- "$apk_file" "$WORK/splits/$base"
    APK_COUNT=$((APK_COUNT + 1))
  done < <(find "$WORK/extracted" -type f -iname '*.apk' -print0)

  if [ "$APK_COUNT" -eq 0 ]; then
    echo "ERROR: no .apk files found inside $INPUT" >&2
    exit 1
  elif [ "$APK_COUNT" -eq 1 ]; then
    echo "Single APK found inside archive, skipping merge."
    cp -- "$WORK/splits/"*.apk "$WORK/merged.apk"
  else
    [ -f "$APKEDITOR_JAR" ] || { echo "ERROR: missing $APKEDITOR_JAR (run scripts/download-tools.sh)" >&2; exit 1; }
    echo "Merging $APK_COUNT split APKs via APKEditor..."
    java "${JAVA_ARGS[@]}" -jar "$APKEDITOR_JAR" m -i "$WORK/splits" -o "$WORK/merged.apk"
  fi
else
  echo "[1/6] Using single APK input..."
  cp -- "$INPUT" "$WORK/merged.apk"
fi
[ -s "$WORK/merged.apk" ] || { echo "ERROR: merged.apk is missing or empty" >&2; exit 1; }

# 4. Decode
echo "[2/6] Decoding APK via apktool..."
java "${JAVA_ARGS[@]}" -jar "$APKTOOL_JAR" d -f -o "$WORK/src" "$WORK/merged.apk"

# 5. Patch, sanitize manifest splits, and update minSdkVersion
echo "[3/6] Applying patches and sanitizing manifest..."
PREPARE_ARGS=(
  "$REPO_ROOT/scripts/prepare-apk.py"
  --src-dir "$WORK/src"
  --patches-dir "$REPO_ROOT/patches"
)
if [ -n "$MIN_SDK" ]; then
  PREPARE_ARGS+=(--min-sdk "$MIN_SDK")
fi
if [ "$SKIP_QUALITY_PATCHES" = "1" ]; then
  PREPARE_ARGS+=(--skip-quality-patches)
fi
if [ "$STRICT_TARGETS" = "1" ]; then
  PREPARE_ARGS+=(--strict-targets)
fi
"$PYTHON_BIN" "${PREPARE_ARGS[@]}"

# 6. Rebuild
echo "[4/6] Rebuilding APK via apktool..."
java "${JAVA_ARGS[@]}" -jar "$APKTOOL_JAR" b -o "$WORK/unsigned.apk" "$WORK/src"
[ -s "$WORK/unsigned.apk" ] || { echo "ERROR: unsigned.apk is missing or empty" >&2; exit 1; }

# 7. Align & Sign
mkdir -p -- "$WORK/signed"
mkdir -p -- "$(dirname -- "$OUTPUT")"

HAVE_SDK_SIGNER=0
if command -v zipalign >/dev/null 2>&1 && command -v apksigner >/dev/null 2>&1; then
  HAVE_SDK_SIGNER=1
fi

echo "[5/6] Aligning and signing APK..."
if [ "$USE_APKSIGNER" = "always" ] || { [ "$USE_APKSIGNER" = "auto" ] && [ "$HAVE_SDK_SIGNER" -eq 1 ]; }; then
  if zipalign -p -P 16 -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk" 2>/dev/null; then
    echo "Aligned with 16 KB page size (-P 16) for Android 15 compatibility."
  else
    zipalign -p -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"
    echo "Aligned with 4 KB page size (upgrade Android build-tools >= 35 for -P 16)."
  fi
  KS_PASS="$KS_PASS" KS_KEY_PASS="$KS_KEY_PASS" \
    apksigner sign \
      --v1-signing-enabled true \
      --v2-signing-enabled true \
      --v3-signing-enabled true \
      --ks "$KEYSTORE" \
      --ks-key-alias "$KS_ALIAS" \
      --ks-pass env:KS_PASS \
      --key-pass env:KS_KEY_PASS \
      --out "$OUTPUT" \
      "$WORK/aligned.apk"
  apksigner verify --print-certs "$OUTPUT" >/dev/null
else
  [ -f "$SIGNER_JAR" ] || { echo "ERROR: missing $SIGNER_JAR (run scripts/download-tools.sh)" >&2; exit 1; }
  echo "WARN: using uber-apk-signer (credentials passed via argv; uses build-tools 33 zipalign)." >&2
  java "${JAVA_ARGS[@]}" -jar "$SIGNER_JAR" \
    -a "$WORK/unsigned.apk" \
    --out "$WORK/signed" \
    --ks "$KEYSTORE" \
    --ksAlias "$KS_ALIAS" \
    --ksPass "$KS_PASS" \
    --ksKeyPass "$KS_KEY_PASS"

  SIGNED_FILES=()
  while IFS= read -r -d '' f; do
    SIGNED_FILES+=("$f")
  done < <(find "$WORK/signed" -maxdepth 1 -type f -name '*-aligned-signed.apk' -print0)

  if [ "${#SIGNED_FILES[@]}" -ne 1 ]; then
    echo "ERROR: expected exactly 1 *-aligned-signed.apk in $WORK/signed, found ${#SIGNED_FILES[@]}" >&2
    exit 1
  fi
  cp -- "${SIGNED_FILES[0]}" "$OUTPUT"
fi

# 8. Post-build verification & SHA-256
echo "[6/6] Verifying APK packaging and computing SHA-256..."
"$PYTHON_BIN" "$REPO_ROOT/scripts/prepare-apk.py" --check-apk "$OUTPUT"

echo "Done: $OUTPUT"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -- "$OUTPUT"
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 -- "$OUTPUT"
else
  openssl dgst -sha256 "$OUTPUT"
fi