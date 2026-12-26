#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS_DIR="${TOOLS_DIR:-$REPO_ROOT/tools}"
mkdir -p -- "$TOOLS_DIR"

APKEDITOR_VER="1.4.9"
APKTOOL_VER="3.0.3"
SIGNER_VER="1.3.0"

APKTOOL_SHA256="dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423"
APKEDITOR_SHA256="${APKEDITOR_SHA256:-}"
SIGNER_SHA256="${SIGNER_SHA256:-}"

sha256_of() {
  local file="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -- "$file" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 -- "$file" | awk '{print $1}'
  else
    openssl dgst -sha256 "$file" | awk '{print $NF}'
  fi
}

fetch() {
  local url="$1" dest="$2"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 3 --retry-delay 2 -o "$dest" "$url"
  elif command -v wget >/dev/null 2>&1; then
    wget -q --tries=3 -O "$dest" "$url"
  else
    echo "ERROR: neither curl nor wget found" >&2
    exit 1
  fi
}

download_and_verify() {
  local name="$1" url="$2" expected="$3"
  local dest="$TOOLS_DIR/$name"
  local tmp="$dest.part"

  if [ -f "$dest" ]; then
    local cur
    cur="$(sha256_of "$dest")"
    if [ -n "$expected" ] && [ "$cur" = "$expected" ]; then
      echo "OK (cached): $name"
      return 0
    elif [ -z "$expected" ]; then
      echo "OK (cached): $name (sha256=$cur)"
      return 0
    fi
    echo "WARN: checksum mismatch for $name, re-downloading..."
  fi

  echo "Downloading $name..."
  fetch "$url" "$tmp"
  local got
  got="$(sha256_of "$tmp")"

  if [ -n "$expected" ] && [ "$got" != "$expected" ]; then
    rm -f -- "$tmp"
    echo "ERROR: SHA-256 mismatch for $name: expected $expected, got $got" >&2
    exit 1
  fi

  mv -f -- "$tmp" "$dest"
  echo "OK: $name (sha256=$got)"
}

download_and_verify \
  "APKEditor-${APKEDITOR_VER}.jar" \
  "https://github.com/REAndroid/APKEditor/releases/download/V${APKEDITOR_VER}/APKEditor-${APKEDITOR_VER}.jar" \
  "$APKEDITOR_SHA256"

download_and_verify \
  "apktool_${APKTOOL_VER}.jar" \
  "https://github.com/iBotPeaches/Apktool/releases/download/v${APKTOOL_VER}/apktool_${APKTOOL_VER}.jar" \
  "$APKTOOL_SHA256"

download_and_verify \
  "uber-apk-signer-${SIGNER_VER}.jar" \
  "https://github.com/patrickfav/uber-apk-signer/releases/download/v${SIGNER_VER}/uber-apk-signer-${SIGNER_VER}.jar" \
  "$SIGNER_SHA256"
