#!/usr/bin/env python3
"""APK build preparation, signature-based smali patching, manifest sanitization, and verification helper for Mobile branch.

Uses only Python 3 standard library.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)

SPLIT_APP_ATTRS = (
    f"{{{ANDROID_NS}}}isSplitRequired",
    f"{{{ANDROID_NS}}}requiredSplitTypes",
    f"{{{ANDROID_NS}}}splitTypes",
)

SPLIT_META_NAMES = {
    "com.android.vending.splits.required",
    "com.android.vending.splits",
    "com.android.vending.derived.apk.id",
    "com.android.stamp.source",
    "com.android.stamp.type",
}

QUALITY_PATCH_FILENAMES = {"x7o.smali", "z7o.smali"}
IGNORE_OVERLAY_NAMES = {".gitkeep", ".DS_Store", "Thumbs.db"}
IGNORE_OVERLAY_SUFFIXES = {".py", ".pyc", ".sh", ".ps1", ".md"}

# Signature discovery markers for in-place patching across every smali* directory.
ACCOUNT_SERIALIZED_FLAGS = ("hasPlus", "hasMusicSubscription")
SKELETON_BLOCKS_METADATA = "skeleton-blocks"
TELEMETRY_MARKER = "NetworkEndpoints(strmLog="
BLOCKED_ENDPOINT_HOST = "127.0.0.1:9"
QUALITY_LITERALS = ('"high_quality"', '"balanced"', '"efficient"', '"auto"', '"LOSSLESS"')
QUALITY_LITERAL_BYTES = tuple(literal.encode("utf-8") for literal in QUALITY_LITERALS)
QUALITY_MARKER = "# ymmod:lossless"
PASSPORT_SIGNATURE_ERROR = "Internal error, application signature mismatch"
PASSPORT_SIGNATURE_MARKER = "# ymmod:passport-signature"
CONFLICTING_PERMISSION_PREFIXES = ("com.yandex.permission.",)

LISTENING_PROMO_RETURN = "Lj5l;"
LISTENING_PROMO_KEYS = ("promoTitle", "intervalDays", "thresholdSec", "subtitle", "imageUrl")
LISTENING_PROMO_MARKER = "# ymmod:listening-promo"
PASSPORT_ACCOUNT_TYPE_NAME = "passport_account_type"
PASSPORT_ACCOUNT_TYPE_ORIGINAL = "com.yandex.passport"
PASSPORT_ACCOUNT_TYPE_PATCHED = "com.yandex.passport.sso"
PASSPORT_ACCOUNT_TYPE_STRINGS_PATH = "res/values/strings.xml"
PASSPORT_ACCOUNT_TYPE_RE = re.compile(
    r'(<string\s+name="' + PASSPORT_ACCOUNT_TYPE_NAME + r'"[^>]*>)([^<]*)(</string>)'
)

SERIALIZED_VALUE_RE = re.compile(r'^\s*value\s*=\s*"([^"]*)"\s*$')
FIELD_NAME_RE = re.compile(r"\s([A-Za-z0-9_$]+):(\S+)\s*$")
METHOD_SIG_RE = re.compile(r"^\.method\s+(?P<flags>[^(]*?)\s*(?P<name>[^\s(]+)(?P<sig>\([^)]*\)\S+)\s*$")
CONST_STRING_RE = re.compile(r'^(\s*const-string(?:/jumbo)?\s+\S+,\s*)"(https?://[^"]+)"(\s*)$')
SMALI_LABEL_RE = re.compile(r"^\s*(:\w+)\s*$")
SMALI_GOTO_RE = re.compile(r"^\s*goto(?:/16|/32)?\s+(:\w+)\s*$")
SMALI_COND_RE = re.compile(r"^\s*(if-[a-z]+)\s+(v\d+|p\d+),\s*(:\w+)\s*$")


@dataclass
class PatchReport:
    target: str
    status: str  # patched | already | missing | ambiguous
    path: str = ""
    detail: str = ""


@dataclass
class MethodSpan:
    start: int
    end: int
    header: str
    flags: str
    name: str
    params: str
    ret: str


@dataclass
class SmaliIndex:
    account: list[Path] = field(default_factory=list)
    donations: list[Path] = field(default_factory=list)
    promotions: list[Path] = field(default_factory=list)
    telemetry: list[Path] = field(default_factory=list)
    quality_enums: list[Path] = field(default_factory=list)
    ordinal_methods: list[Path] = field(default_factory=list)
    passport_signature: list[Path] = field(default_factory=list)
    listening_promo: list[Path] = field(default_factory=list)
    marker_files: list[Path] = field(default_factory=list)


@dataclass(frozen=True)
class QualityEnumInfo:
    descriptor: str
    class_name: str
    lossless_field: str


def update_apktool_min_sdk(apktool_yml: Path, min_sdk: int, dry_run: bool = False) -> tuple[bool, int | None]:
    """Safely update minSdkVersion in apktool.yml (handles quoted and unquoted forms)."""
    if not apktool_yml.is_file():
        raise FileNotFoundError(f"apktool.yml not found: {apktool_yml}")

    text = apktool_yml.read_text(encoding="utf-8")
    pattern = re.compile(r"(^([ \t]*)minSdkVersion:[ \t]*)(['\"]?)(\d+)\3([ \t]*$)", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return False, None

    old_sdk = int(match.group(4))
    if old_sdk == min_sdk:
        return False, old_sdk

    new_text = pattern.sub(rf"\g<1>\g<3>{min_sdk}\g<3>\g<5>", text, count=1)
    if not dry_run:
        apktool_yml.write_text(new_text, encoding="utf-8", newline="\n")
    return True, old_sdk


def sanitize_manifest_splits(src_dir: Path, dry_run: bool = False) -> list[str]:
    """Remove leftover App Bundle split markers from AndroidManifest.xml and res/xml/splits0.xml."""
    manifest_path = src_dir / "AndroidManifest.xml"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"AndroidManifest.xml not found: {manifest_path}")

    changes: list[str] = []
    tree = ET.parse(manifest_path)
    root = tree.getroot()

    for attr in SPLIT_APP_ATTRS:
        if attr in root.attrib:
            changes.append(f"manifest: removed {attr.split('}')[-1]}")
            del root.attrib[attr]

    application = root.find("application")
    if application is not None:
        for attr in SPLIT_APP_ATTRS:
            if attr in application.attrib:
                changes.append(f"application: removed {attr.split('}')[-1]}")
                del application.attrib[attr]

        to_remove = []
        for child in list(application):
            if child.tag != "meta-data":
                continue
            name = child.attrib.get(f"{{{ANDROID_NS}}}name", "")
            if name in SPLIT_META_NAMES:
                to_remove.append((child, name))

        for elem, name in to_remove:
            application.remove(elem)
            changes.append(f"application/meta-data: removed {name}")

    # A mod-signed APK cannot redeclare Yandex shared permissions: if a genuine
    # Yandex app (e.g. ru.yandex.key) already owns the permission, install fails
    # with INSTALL_FAILED_DUPLICATE_PERMISSION. Keep <uses-permission> intact.
    for child in list(root):
        if child.tag != "permission":
            continue
        name = child.attrib.get(f"{{{ANDROID_NS}}}name", "")
        if any(name.startswith(prefix) for prefix in CONFLICTING_PERMISSION_PREFIXES):
            root.remove(child)
            changes.append(f"manifest: removed <permission> {name}")

    if changes and not dry_run:
        tree.write(manifest_path, encoding="utf-8", xml_declaration=True)

    splits_xml = src_dir / "res" / "xml" / "splits0.xml"
    if splits_xml.is_file():
        changes.append("removed res/xml/splits0.xml")
        if not dry_run:
            splits_xml.unlink()

    return changes


def validate_smali_file(path: Path) -> list[str]:
    """Run static integrity checks on a .smali file."""
    errors: list[str] = []
    raw = path.read_bytes()
    if b"\r\n" in raw:
        errors.append(f"{path}: contains CRLF line endings")

    text = raw.decode("utf-8", errors="strict")
    lines = text.splitlines()
    in_method = False
    has_class = False

    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith(".class "):
            has_class = True
        if stripped.startswith(".method "):
            if in_method:
                errors.append(f"{path}:{idx}: nested .method without .end method")
            in_method = True
        elif stripped == ".end method":
            if not in_method:
                errors.append(f"{path}:{idx}: unmatched .end method")
            in_method = False
        if stripped.startswith(("<<<<<<<", "=======", ">>>>>>>")):
            errors.append(f"{path}:{idx}: git merge conflict marker")
        if "http://127.0.0.1" in stripped:
            errors.append(f"{path}:{idx}: cleartext http://127.0.0.1 is blocked on Android 9+ without NSC")

    if in_method:
        errors.append(f"{path}: EOF reached inside .method block")
    if not has_class:
        errors.append(f"{path}: missing .class directive")

    return errors


def validate_patches_dir(patches_dir: Path) -> list[str]:
    """Validate all .smali files under patches/ (an empty overlay directory is allowed)."""
    if not patches_dir.is_dir():
        return [f"Patches directory not found: {patches_dir}"]

    errors: list[str] = []
    for smali in sorted(patches_dir.rglob("*.smali")):
        errors.extend(validate_smali_file(smali))
    return errors


def apply_overlay_patches(
    patches_dir: Path,
    src_dir: Path,
    skip_quality_patches: bool = False,
    strict_targets: bool = False,
    dry_run: bool = False,
) -> tuple[list[str], list[str]]:
    """Copy validated overlay patch files into decoded apktool src_dir, filtering service files."""
    copied: list[str] = []
    warnings: list[str] = []

    for item in sorted(patches_dir.rglob("*")):
        if item.is_dir():
            continue
        if item.name in IGNORE_OVERLAY_NAMES or item.suffix.lower() in IGNORE_OVERLAY_SUFFIXES:
            continue
        if skip_quality_patches and item.name in QUALITY_PATCH_FILENAMES:
            warnings.append(f"Skipped quality patch: {item.relative_to(patches_dir)}")
            continue

        rel = item.relative_to(patches_dir)
        target = src_dir / rel
        if not target.exists():
            msg = f"Target file not found in decoded APK (possible app version/obfuscation mismatch): {rel}"
            if strict_targets:
                raise FileNotFoundError(msg)
            warnings.append(msg)

        copied.append(str(rel))
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)

    return copied, warnings


def _read_smali(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _split_smali(text: str) -> tuple[list[str], str]:
    trailing = "\n" if text.endswith("\n") else ""
    return text.splitlines(), trailing


def _join_smali(lines: list[str], trailing: str) -> str:
    return "\n".join(lines) + trailing


def _parse_methods(lines: list[str]) -> list[MethodSpan]:
    spans: list[MethodSpan] = []
    start: int | None = None
    for index, line in enumerate(lines):
        if line.startswith(".method "):
            start = index
            continue
        if not line.startswith(".end method") or start is None:
            continue
        header = lines[start]
        match = METHOD_SIG_RE.match(header)
        if match:
            sig = match.group("sig")
            sig_match = re.match(r"\(([^)]*)\)(\S+)$", sig)
            if sig_match:
                spans.append(
                    MethodSpan(
                        start=start,
                        end=index,
                        header=header,
                        flags=match.group("flags").strip(),
                        name=match.group("name"),
                        params=sig_match.group(1),
                        ret=sig_match.group(2),
                    )
                )
        start = None
    return spans


def _replace_method(lines: list[str], method: MethodSpan, body: list[str]) -> list[str]:
    return lines[: method.start] + [method.header, *body, ".end method"] + lines[method.end + 1 :]


def _parse_serialized_fields(lines: list[str]) -> dict[str, tuple[str, str]]:
    """Map Gson @SerializedName value -> (field_name, field_descriptor)."""
    result: dict[str, tuple[str, str]] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.startswith(".field "):
            index += 1
            continue

        field_match = FIELD_NAME_RE.search(line)
        block: list[str] = []
        cursor = index + 1
        while cursor < len(lines):
            nxt = lines[cursor]
            if nxt.startswith((".field ", ".method ", "#")) or nxt.strip() == "":
                break
            block.append(nxt)
            cursor += 1
            if nxt.strip() == ".end field":
                break

        if field_match and any("Lcom/google/gson/annotations/SerializedName;" in entry for entry in block):
            for entry in block:
                value_match = SERIALIZED_VALUE_RE.match(entry)
                if value_match:
                    result[value_match.group(1)] = (field_match.group(1), field_match.group(2))
                    break
        index = cursor
    return result


def iter_smali_files(src_dir: Path) -> list[Path]:
    files: list[Path] = []
    for entry in sorted(src_dir.iterdir(), key=lambda item: item.name):
        if not entry.is_dir():
            continue
        if entry.name != "smali" and not entry.name.startswith("smali_classes"):
            continue
        for root, dirs, names in os.walk(entry):
            dirs.sort()
            for name in sorted(names):
                if name.endswith(".smali"):
                    files.append(Path(root) / name)
    return files


def scan_smali_tree(src_dir: Path) -> SmaliIndex:
    index = SmaliIndex()
    for path in iter_smali_files(src_dir):
        data = path.read_bytes()
        if b'value = "hasPlus"' in data and b'value = "hasMusicSubscription"' in data:
            index.account.append(path)
        if b'value = "donations"' in data:
            index.donations.append(path)
        if b'value = "promotions"' in data:
            index.promotions.append(path)
        if TELEMETRY_MARKER.encode("utf-8") in data:
            index.telemetry.append(path)
        if all(literal in data for literal in QUALITY_LITERAL_BYTES):
            index.quality_enums.append(path)
        if b"Ljava/lang/Enum;->ordinal()I" in data:
            index.ordinal_methods.append(path)
        if PASSPORT_SIGNATURE_ERROR.encode("utf-8") in data:
            index.passport_signature.append(path)
        if LISTENING_PROMO_MARKER.encode("utf-8") in data or all(
            f'"{key}"'.encode("utf-8") in data for key in LISTENING_PROMO_KEYS
        ):
            index.listening_promo.append(path)
        if b"# ymmod:" in data:
            index.marker_files.append(path)
    return index


def patch_account_flags_text(text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Force hasPlus/hasMusicSubscription getters in the Account DTO to return Boolean.TRUE.

    Returns (new_text, hits) where hit = (serialized_flag, getter_name, status).
    """
    lines, trailing = _split_smali(text)
    serialized = _parse_serialized_fields(lines)
    target_fields: dict[str, str] = {}
    for flag in ACCOUNT_SERIALIZED_FLAGS:
        info = serialized.get(flag)
        if info is not None and info[1] == "Ljava/lang/Boolean;":
            target_fields[info[0]] = flag
    if not target_fields:
        return text, []

    hits: list[tuple[str, str, str]] = []
    replacements: list[tuple[MethodSpan, list[str], str, str]] = []
    for method in _parse_methods(lines):
        if method.ret != "Ljava/lang/Boolean;" or method.params != "":
            continue
        body = lines[method.start + 1 : method.end]
        body_text = "\n".join(body)

        marker_match = re.search(r"#\s*ymmod:plus-flag\s+(\S+)", body_text)
        if marker_match and "Ljava/lang/Boolean;->TRUE" in body_text:
            flag = marker_match.group(1)
            if flag in ACCOUNT_SERIALIZED_FLAGS:
                hits.append((flag, method.name, "already"))
            continue

        field_read = None
        for entry in body:
            read_match = re.search(
                r"iget-object\s+\S+,\s*p0,\s*L[^;]+;->([A-Za-z0-9_$]+):Ljava/lang/Boolean;", entry
            )
            if read_match:
                field_read = read_match.group(1)
                break
        if field_read in target_fields and "invoke-" not in body_text:
            flag = target_fields[field_read]
            new_body = [
                "    .locals 0",
                "",
                f"    # ymmod:plus-flag {flag}",
                "    sget-object p0, Ljava/lang/Boolean;->TRUE:Ljava/lang/Boolean;",
                "",
                "    return-object p0",
            ]
            replacements.append((method, new_body, flag, method.name))

    for method, new_body, flag, name in reversed(replacements):
        lines = _replace_method(lines, method, new_body)
        hits.append((flag, name, "patched"))

    hits.sort(key=lambda hit: ACCOUNT_SERIALIZED_FLAGS.index(hit[0]))
    if not replacements:
        return text, hits
    return _join_smali(lines, trailing), hits


def patch_empty_list_text(text: str, serialized_value: str) -> tuple[str, list[tuple[str, str]]]:
    """Force the DTO getter for a List SerializedName field to return a fresh empty ArrayList.

    Returns (new_text, hits) where hit = (getter_name, status).
    """
    lines, trailing = _split_smali(text)
    serialized = _parse_serialized_fields(lines)
    info = serialized.get(serialized_value)
    if info is None or info[1] != "Ljava/util/List;":
        return text, []
    field_name = info[0]
    marker = f"# ymmod:empty-list {serialized_value}"

    hits: list[tuple[str, str]] = []
    replacements: list[tuple[MethodSpan, list[str], str]] = []
    for method in _parse_methods(lines):
        if method.ret != "Ljava/util/List;" or method.params != "":
            continue
        body = lines[method.start + 1 : method.end]
        body_text = "\n".join(body)

        if marker in body_text and "Ljava/util/ArrayList;" in body_text:
            hits.append((method.name, "already"))
            continue

        uses_field = any(
            re.search(rf"iget-object\s+\S+,\s*p0,\s*L[^;]+;->{re.escape(field_name)}:Ljava/util/List;", entry)
            for entry in body
        )
        if uses_field and not any("invoke-" in entry for entry in body):
            new_body = [
                "    .locals 1",
                "",
                f"    {marker}",
                "    new-instance v0, Ljava/util/ArrayList;",
                "",
                "    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V",
                "",
                "    return-object v0",
            ]
            replacements.append((method, new_body, method.name))

    for method, new_body, name in reversed(replacements):
        lines = _replace_method(lines, method, new_body)
        hits.append((name, "patched"))

    if not replacements:
        return text, hits
    return _join_smali(lines, trailing), hits


def _next_executable_line(lines: list[str], start: int) -> int | None:
    for index in range(start, len(lines)):
        stripped = lines[index].strip()
        if not stripped or stripped.startswith((".line", "#")):
            continue
        return index
    return None


def _guard_reaches_passport_error(
    body: list[str], start: int, error_index: int, labels: dict[str, int]
) -> bool:
    """Follow fallthrough at conditional branches; track unconditional gotos/returns."""
    cursor = start
    seen: set[int] = set()
    while 0 <= cursor < len(body):
        if cursor in seen:
            return False
        seen.add(cursor)
        line = body[cursor]
        stripped = line.strip()
        if not stripped or stripped.startswith((".line", "#")) or SMALI_LABEL_RE.match(stripped):
            cursor += 1
            continue
        if cursor == error_index:
            return True
        if stripped.startswith(("return", "throw")):
            return False
        goto_match = SMALI_GOTO_RE.match(line)
        if goto_match:
            target = labels.get(goto_match.group(1))
            if target is None:
                return False
            cursor = target
            continue
        cursor += 1
    return False


def patch_passport_signature_text(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Neutralize Passport releaseRuntimeChecks signature-mismatch crash guard.

    Returns (new_text, hits) where hit = (branch detail, status).
    """
    lines, trailing = _split_smali(text)
    hits: list[tuple[str, str]] = []
    replacements: list[tuple[MethodSpan, list[str]]] = []

    for method in reversed(_parse_methods(lines)):
        body = lines[method.start + 1 : method.end]
        error_index = next(
            (
                index
                for index, line in enumerate(body)
                if "const-string" in line and PASSPORT_SIGNATURE_ERROR in line
            ),
            None,
        )
        if error_index is None:
            continue

        labels: dict[str, int] = {}
        for index, line in enumerate(body):
            match = SMALI_LABEL_RE.match(line)
            if match and match.group(1) not in labels:
                labels[match.group(1)] = index

        insertions: list[tuple[int, list[str]]] = []
        for index, line in enumerate(body):
            cond = SMALI_COND_RE.match(line)
            if not cond or cond.group(1) not in ("if-eqz", "if-nez"):
                continue
            next_index = _next_executable_line(body, index + 1)
            if next_index is None or not SMALI_GOTO_RE.match(body[next_index]):
                continue
            target_label = cond.group(3)
            target_index = labels.get(target_label)
            if target_index is None or not _guard_reaches_passport_error(
                body, target_index, error_index, labels
            ):
                continue

            branch_detail = f"{cond.group(1)} {cond.group(2)} @ {target_label}"
            nearby = "\n".join(body[max(0, index - 4) : index])
            if PASSPORT_SIGNATURE_MARKER in nearby:
                hits.append((branch_detail, "already"))
                continue

            register = cond.group(2)
            forced_value = "0x1" if cond.group(1) == "if-eqz" else "0x0"
            insertions.append(
                (
                    index,
                    [
                        f"    {PASSPORT_SIGNATURE_MARKER}",
                        f"    const/4 {register}, {forced_value}",
                        "",
                    ],
                )
            )
            hits.append((branch_detail, "patched"))

        if insertions:
            new_body = list(body)
            for insert_at, inserted in sorted(insertions, key=lambda item: item[0], reverse=True):
                new_body[insert_at:insert_at] = inserted
            replacements.append((method, new_body))

    if not replacements:
        return text, hits
    for method, new_body in sorted(replacements, key=lambda item: item[0].start, reverse=True):
        lines = _replace_method(lines, method, new_body)
    return _join_smali(lines, trailing), hits


def patch_listening_promo_text(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Force the ListeningPromo remote-config parser to return null.

    The parser is the single producer of Lj5l promo configs; returning null makes
    h5l.a() report "disabled" and skips the promo audio/toast lifecycle.
    Returns (new_text, hits) where hit = (method_name, status).
    """
    lines, trailing = _split_smali(text)
    hits: list[tuple[str, str]] = []
    replacements: list[tuple[MethodSpan, list[str], str]] = []

    for method in reversed(_parse_methods(lines)):
        if method.ret != LISTENING_PROMO_RETURN or method.params != "":
            continue
        if " static " not in f" {method.flags} ":
            continue
        body = lines[method.start + 1 : method.end]
        body_text = "\n".join(body)

        if LISTENING_PROMO_MARKER in body_text and "return-object" in body_text:
            hits.append((method.name, "already"))
            continue
        if not all(f'"{key}"' in body_text for key in LISTENING_PROMO_KEYS):
            continue

        new_body = [
            "    .locals 1",
            "",
            f"    {LISTENING_PROMO_MARKER}",
            "    const/4 v0, 0x0",
            "",
            "    return-object v0",
        ]
        replacements.append((method, new_body, method.name))

    for method, new_body, name in sorted(replacements, key=lambda item: item[0].start, reverse=True):
        lines = _replace_method(lines, method, new_body)
        hits.append((name, "patched"))

    if not replacements:
        return text, hits
    return _join_smali(lines, trailing), hits


def patch_passport_account_type(src_dir: Path, dry_run: bool = False) -> PatchReport:
    """Switch passport_account_type from com.yandex.passport to com.yandex.passport.sso.

    The mod cannot own shared accounts of the installed Yandex app, so it registers
    a distinct passport account type. Byte-level read/write preserves the original
    XML line endings and encoding.
    """
    rel_path = PASSPORT_ACCOUNT_TYPE_STRINGS_PATH
    path = src_dir / rel_path
    if not path.is_file():
        return PatchReport(
            target="passport-account-type",
            status="missing",
            path="",
            detail=f"{rel_path} not found",
        )

    text = path.read_bytes().decode("utf-8")
    matches = list(PASSPORT_ACCOUNT_TYPE_RE.finditer(text))
    if len(matches) > 1:
        return PatchReport(
            target="passport-account-type",
            status="ambiguous",
            path=rel_path,
            detail=f"{len(matches)} {PASSPORT_ACCOUNT_TYPE_NAME} entries found",
        )
    if not matches:
        return PatchReport(
            target="passport-account-type",
            status="missing",
            path=rel_path,
            detail=f"{PASSPORT_ACCOUNT_TYPE_NAME} string not found",
        )

    match = matches[0]
    current = match.group(2)
    if current == PASSPORT_ACCOUNT_TYPE_PATCHED:
        return PatchReport(
            target="passport-account-type",
            status="already",
            path=rel_path,
            detail=f"{PASSPORT_ACCOUNT_TYPE_NAME} = {PASSPORT_ACCOUNT_TYPE_PATCHED}",
        )
    if current != PASSPORT_ACCOUNT_TYPE_ORIGINAL:
        return PatchReport(
            target="passport-account-type",
            status="missing",
            path=rel_path,
            detail=f"unexpected {PASSPORT_ACCOUNT_TYPE_NAME} value {current!r}",
        )

    new_text = text[: match.start(2)] + PASSPORT_ACCOUNT_TYPE_PATCHED + text[match.end(2) :]
    if not dry_run:
        path.write_bytes(new_text.encode("utf-8"))
    return PatchReport(
        target="passport-account-type",
        status="patched",
        path=rel_path,
        detail=f"{PASSPORT_ACCOUNT_TYPE_NAME}: {PASSPORT_ACCOUNT_TYPE_ORIGINAL} -> {PASSPORT_ACCOUNT_TYPE_PATCHED}",
    )


def _blocked_url(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.hostname:
        return None
    if parts.hostname == "127.0.0.1" and parts.port == 9:
        return None
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return f"https://{BLOCKED_ENDPOINT_HOST}{path}"


def patch_telemetry_text(text: str) -> tuple[str, list[str], int]:
    """Rewrite every http(s) const-string URL in the NetworkEndpoints class to blocked localhost URLs.

    Returns (new_text, rewritten_pairs, already_blocked_count).
    """
    lines, trailing = _split_smali(text)
    rewritten: list[str] = []
    already = 0
    for index, line in enumerate(lines):
        match = CONST_STRING_RE.match(line)
        if not match:
            continue
        url = match.group(2)
        blocked = _blocked_url(url)
        if blocked is None:
            already += 1
            continue
        lines[index] = f'{match.group(1)}"{blocked}"{match.group(3)}'
        rewritten.append(f"{url} -> {blocked}")
    if not rewritten:
        return text, rewritten, already
    return _join_smali(lines, trailing), rewritten, already


def find_quality_enums(paths: list[Path]) -> list[tuple[Path, QualityEnumInfo]]:
    """Locate enum classes representing audio quality tiers and their LOSSLESS constant field."""
    found: list[tuple[Path, QualityEnumInfo]] = []
    for path in paths:
        text = _read_smali(path)
        if not all(literal in text for literal in QUALITY_LITERALS):
            continue
        lines, _ = _split_smali(text)
        if not lines:
            continue
        class_match = re.search(r"^\.class\s+.*\benum\s+(L[^;\s]+;)", lines[0])
        if not class_match:
            continue
        descriptor = class_match.group(1)
        clinit = next((method for method in _parse_methods(lines) if method.name == "<clinit>"), None)
        if clinit is None:
            continue

        sput_re = re.compile(r"sput-object\s+\S+,\s*" + re.escape(descriptor) + r"->([A-Za-z0-9_$]+):")
        chunks: list[tuple[str, str]] = []
        current: list[str] = []
        for entry in lines[clinit.start + 1 : clinit.end]:
            current.append(entry)
            sput = sput_re.search(entry)
            if sput:
                chunks.append((sput.group(1), "\n".join(current)))
                current = []

        lossless_fields = [
            field_name
            for field_name, chunk_text in chunks
            if '"high_quality"' in chunk_text and '"LOSSLESS"' in chunk_text
        ]
        if len(lossless_fields) != 1:
            continue
        found.append(
            (
                path,
                QualityEnumInfo(
                    descriptor=descriptor,
                    class_name=descriptor[1:-1],
                    lossless_field=lossless_fields[0],
                ),
            )
        )
    return found


def patch_quality_text(
    text: str, quality_infos: dict[str, QualityEnumInfo]
) -> tuple[str, list[tuple[str, str, str]]]:
    """Force enum->quality mapper methods to always return the LOSSLESS tier.

    Returns (new_text, hits) where hit = (quality_descriptor, method_name, status).
    """
    lines, trailing = _split_smali(text)
    hits: list[tuple[str, str, str]] = []
    replacements: list[tuple[MethodSpan, list[str], str, str]] = []
    for method in _parse_methods(lines):
        info = quality_infos.get(method.ret)
        if info is None or " static " not in f" {method.flags} ":
            continue
        body = lines[method.start + 1 : method.end]
        body_text = "\n".join(body)

        if QUALITY_MARKER in body_text and "sget-object" in body_text and info.descriptor in body_text:
            hits.append((info.descriptor, method.name, "already"))
            continue
        if "Ljava/lang/Enum;->ordinal()I" not in body_text:
            continue

        new_body = [
            "    .locals 1",
            "",
            f"    {QUALITY_MARKER}",
            f"    sget-object v0, {info.descriptor}->{info.lossless_field}:{info.descriptor}",
            "",
            "    return-object v0",
        ]
        replacements.append((method, new_body, info.descriptor, method.name))

    for method, new_body, descriptor, name in reversed(replacements):
        lines = _replace_method(lines, method, new_body)
        hits.append((descriptor, name, "patched"))

    if not replacements:
        return text, hits
    return _join_smali(lines, trailing), hits


def apply_signature_patches(
    src_dir: Path,
    skip_quality_patches: bool = False,
    strict_targets: bool = False,
    dry_run: bool = False,
) -> list[PatchReport]:
    """Discover patch targets by signature across all smali* dirs and patch them in place."""
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Decoded source directory not found: {src_dir}")

    index = scan_smali_tree(src_dir)
    reports: list[PatchReport] = []

    def rel(path: Path) -> str:
        return path.relative_to(src_dir).as_posix()

    def save(path: Path, old_text: str, new_text: str) -> None:
        if new_text != old_text and not dry_run:
            path.write_text(new_text, encoding="utf-8", newline="\n")

    def find_metadata_candidates(paths: list[Path]) -> list[tuple[Path, str]]:
        matched: list[tuple[Path, str]] = []
        for path in paths:
            text = _read_smali(path)
            if f'"{SKELETON_BLOCKS_METADATA}"' in text:
                matched.append((path, text))
        return matched

    def note_problem(target: str, status: str, path: str, detail: str) -> None:
        reports.append(PatchReport(target=target, status=status, path=path, detail=detail))

    # 1. Plus unlock: Account DTO hasPlus / hasMusicSubscription getters -> Boolean.TRUE.
    if len(index.account) > 1:
        note_problem(
            "plus-flags",
            "ambiguous",
            "",
            "multiple classes match hasPlus + hasMusicSubscription: "
            + ", ".join(rel(path) for path in index.account),
        )
    elif not index.account:
        note_problem(
            "plus-flags",
            "missing",
            "",
            "no smali class has Gson @SerializedName hasPlus and hasMusicSubscription",
        )
    else:
        path = index.account[0]
        old_text = _read_smali(path)
        new_text, hits = patch_account_flags_text(old_text)
        save(path, old_text, new_text)
        for flag in ACCOUNT_SERIALIZED_FLAGS:
            flag_hits = [hit for hit in hits if hit[0] == flag]
            if flag_hits:
                _, getter_name, status = flag_hits[0]
                reports.append(
                    PatchReport(
                        target="plus-flags",
                        status=status,
                        path=rel(path),
                        detail=f"{flag} via {getter_name}()",
                    )
                )
            else:
                note_problem("plus-flags", "missing", rel(path), f"getter for {flag} not found in Account DTO")

    # 2. Donations / promotions block DTO getters -> empty ArrayList.
    for target_name, serialized_value in (("donations", "donations"), ("promotions", "promotions")):
        raw_candidates = index.donations if target_name == "donations" else index.promotions
        candidates = find_metadata_candidates(raw_candidates)
        if len(candidates) > 1:
            note_problem(
                target_name,
                "ambiguous",
                "",
                f"multiple skeleton-blocks DTOs with SerializedName {serialized_value}: "
                + ", ".join(rel(path) for path, _ in candidates),
            )
            continue
        if not candidates:
            note_problem(
                target_name,
                "missing",
                "",
                f"no {SKELETON_BLOCKS_METADATA} DTO with Gson @SerializedName {serialized_value}",
            )
            continue
        path, old_text = candidates[0]
        new_text, hits = patch_empty_list_text(old_text, serialized_value)
        save(path, old_text, new_text)
        if hits:
            getter_name, status = hits[0]
            reports.append(
                PatchReport(
                    target=target_name,
                    status=status,
                    path=rel(path),
                    detail=f"{getter_name}() -> empty ArrayList",
                )
            )
        else:
            note_problem(target_name, "missing", rel(path), f"List getter for SerializedName {serialized_value} not found")

    # 3. Telemetry: NetworkEndpoints URLs -> blocked https://127.0.0.1:9/...
    if len(index.telemetry) > 1:
        note_problem(
            "telemetry",
            "ambiguous",
            "",
            "multiple classes contain NetworkEndpoints(strmLog=: " + ", ".join(rel(path) for path in index.telemetry),
        )
    elif not index.telemetry:
        note_problem("telemetry", "missing", "", f"no smali class contains {TELEMETRY_MARKER}")
    else:
        path = index.telemetry[0]
        old_text = _read_smali(path)
        new_text, rewritten, already_blocked = patch_telemetry_text(old_text)
        save(path, old_text, new_text)
        if rewritten:
            reports.append(
                PatchReport(
                    target="telemetry",
                    status="patched",
                    path=rel(path),
                    detail=f"rewrote {len(rewritten)} URL(s) to https://{BLOCKED_ENDPOINT_HOST}/...",
                )
            )
        elif already_blocked:
            reports.append(
                PatchReport(
                    target="telemetry",
                    status="already",
                    path=rel(path),
                    detail=f"{already_blocked} URL(s) already blocked",
                )
            )
        else:
            note_problem("telemetry", "missing", rel(path), "no http(s) const-string URLs found in NetworkEndpoints class")

    # 4. Forced LOSSLESS: enum->quality mappers always return the LOSSLESS tier.
    if not skip_quality_patches:
        quality_matches = find_quality_enums(index.quality_enums)
        if not quality_matches:
            note_problem("quality", "missing", "", "no audio quality enum with high_quality/balanced/efficient/auto/LOSSLESS found")
        elif len(quality_matches) > 1:
            note_problem(
                "quality",
                "ambiguous",
                "",
                "multiple audio quality enums found: " + ", ".join(rel(path) for path, _ in quality_matches),
            )
        else:
            enum_path, quality_info = quality_matches[0]
            descriptors = {quality_info.descriptor: quality_info}
            descriptor_bytes = quality_info.descriptor.encode("utf-8")
            candidate_paths = sorted(set(index.ordinal_methods) | set(index.marker_files))
            mapper_count = 0
            for path in candidate_paths:
                data = path.read_bytes()
                if descriptor_bytes not in data:
                    continue
                old_text = data.decode("utf-8")
                new_text, hits = patch_quality_text(old_text, descriptors)
                if not hits:
                    continue
                save(path, old_text, new_text)
                for _, method_name, status in hits:
                    mapper_count += 1
                    reports.append(
                        PatchReport(
                            target="quality",
                            status=status,
                            path=rel(path),
                            detail=(
                                f"{method_name}() -> LOSSLESS "
                                f"({quality_info.descriptor}->{quality_info.lossless_field})"
                            ),
                        )
                    )
            if mapper_count == 0:
                note_problem(
                    "quality",
                    "missing",
                    rel(enum_path),
                    f"no enum->{quality_info.descriptor} mapper methods found",
                )

    # 5. Passport runtime check: skip signature-mismatch crash guard.
    if len(index.passport_signature) > 1:
        note_problem(
            "passport-signature",
            "ambiguous",
            "",
            "multiple classes contain Passport signature mismatch error: "
            + ", ".join(rel(path) for path in index.passport_signature),
        )
    elif not index.passport_signature:
        note_problem(
            "passport-signature",
            "missing",
            "",
            f"no smali class contains {PASSPORT_SIGNATURE_ERROR!r}",
        )
    else:
        path = index.passport_signature[0]
        old_text = _read_smali(path)
        new_text, hits = patch_passport_signature_text(old_text)
        save(path, old_text, new_text)
        if hits:
            for detail, status in hits:
                reports.append(
                    PatchReport(
                        target="passport-signature",
                        status=status,
                        path=rel(path),
                        detail=f"bypassed {detail}",
                    )
                )
        else:
            note_problem(
                "passport-signature",
                "missing",
                rel(path),
                "no signature-mismatch guard branch found",
            )

    # 6. Listening promo: remote-config parser returns null (disables promo audio/toast).
    if len(index.listening_promo) > 1:
        note_problem(
            "listening-promo",
            "ambiguous",
            "",
            "multiple classes contain ListeningPromo config keys: "
            + ", ".join(rel(path) for path in index.listening_promo),
        )
    elif not index.listening_promo:
        note_problem(
            "listening-promo",
            "missing",
            "",
            "no smali class contains ListeningPromo config keys "
            + "/".join(LISTENING_PROMO_KEYS),
        )
    else:
        path = index.listening_promo[0]
        old_text = _read_smali(path)
        new_text, hits = patch_listening_promo_text(old_text)
        save(path, old_text, new_text)
        if hits:
            for method_name, status in hits:
                reports.append(
                    PatchReport(
                        target="listening-promo",
                        status=status,
                        path=rel(path),
                        detail=f"{method_name}() -> null",
                    )
                )
        else:
            note_problem(
                "listening-promo",
                "missing",
                rel(path),
                "no static no-arg Lj5l method with promo config keys found",
            )

    # 7. Passport account type: com.yandex.passport -> com.yandex.passport.sso.
    reports.append(patch_passport_account_type(src_dir, dry_run=dry_run))

    problems = [report for report in reports if report.status in ("missing", "ambiguous")]
    if strict_targets and problems:
        details = "; ".join(
            f"[{report.target}] {report.detail}" + (f" ({report.path})" if report.path else "")
            for report in problems
        )
        raise FileNotFoundError(f"Signature patch target(s) not found: {details}")
    return reports


def check_apk_artifact(apk_path: Path) -> tuple[list[str], list[str]]:
    """Verify packaging invariants on the final APK (Android 11+ resources.arsc, ABIs, splits)."""
    if not apk_path.is_file():
        return [f"APK not found: {apk_path}"], []

    errors: list[str] = []
    notes: list[str] = []

    with zipfile.ZipFile(apk_path, "r") as zf:
        infos = {info.filename: info for info in zf.infolist()}

        arsc = infos.get("resources.arsc")
        if arsc is None:
            errors.append("resources.arsc is missing from APK")
        elif arsc.compress_type != zipfile.ZIP_STORED:
            errors.append(
                f"resources.arsc is compressed (method={arsc.compress_type}); "
                "Android 11+ (API 30+) requires STORED (uncompressed) resources.arsc"
            )
        else:
            notes.append(f"resources.arsc: STORED ({arsc.file_size} bytes)")

        if "res/xml/splits0.xml" in infos:
            errors.append("Leftover res/xml/splits0.xml found in APK")

        abis = sorted({name.split("/")[1] for name in infos if name.startswith("lib/") and name.count("/") >= 2})
        notes.append(f"Native ABIs: {', '.join(abis) if abis else 'none (arch-independent)'}")

        so_compressed = [
            info.filename
            for info in infos.values()
            if info.filename.startswith("lib/") and info.filename.endswith(".so") and info.compress_type != zipfile.ZIP_STORED
        ]
        if so_compressed:
            notes.append(f"Compressed .so count: {len(so_compressed)} (requires extractNativeLibs=true)")

    return errors, notes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare and verify Mobile APK build workspace.")
    parser.add_argument("--src-dir", type=Path, help="Decoded apktool source directory")
    parser.add_argument("--patches-dir", type=Path, help="Optional directory with overlay smali patches")
    parser.add_argument("--min-sdk", type=int, default=None, help="Set minSdkVersion in apktool.yml")
    parser.add_argument(
        "--skip-quality-patches",
        action="store_true",
        help="Skip forced LOSSLESS quality mapper patches",
    )
    parser.add_argument(
        "--strict-targets",
        action="store_true",
        help="Fail if a signature patch target or overlay file is missing in the decoded APK",
    )
    parser.add_argument("--verify-patches-only", action="store_true", help="Only validate .smali files in --patches-dir")
    parser.add_argument("--check-apk", type=Path, help="Verify packaging invariants of a built APK")
    parser.add_argument("--dry-run", action="store_true", help="Report actions without modifying files")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.verify_patches_only:
        patches_dir = args.patches_dir or Path("patches")
        errors = validate_patches_dir(patches_dir)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"OK: validated patches in {patches_dir}")
        return 0

    if args.check_apk:
        errors, notes = check_apk_artifact(args.check_apk)
        for note in notes:
            print(f"INFO: {note}")
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"OK: APK packaging checks passed for {args.check_apk}")
        return 0

    if not args.src_dir:
        print("ERROR: --src-dir is required unless --verify-patches-only or --check-apk is used", file=sys.stderr)
        return 2

    try:
        signature_reports = apply_signature_patches(
            args.src_dir,
            skip_quality_patches=args.skip_quality_patches,
            strict_targets=args.strict_targets,
            dry_run=args.dry_run,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for report in signature_reports:
        location = f" {report.path}" if report.path else ""
        if report.status in ("patched", "already"):
            print(f"{report.status.upper()}: [{report.target}]{location}: {report.detail}")
        else:
            print(f"WARN: [{report.target}] {report.status}{location}: {report.detail}", file=sys.stderr)

    if any(report.status == "ambiguous" for report in signature_reports):
        print("ERROR: ambiguous signature match; refusing to patch", file=sys.stderr)
        return 1

    patched = sum(1 for report in signature_reports if report.status == "patched")
    already = sum(1 for report in signature_reports if report.status == "already")
    missing = sum(1 for report in signature_reports if report.status == "missing")
    print(f"Signature patches: {patched} patched, {already} already applied, {missing} missing.")

    if args.patches_dir:
        patch_errors = validate_patches_dir(args.patches_dir)
        if patch_errors:
            for err in patch_errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1

        try:
            copied, warnings = apply_overlay_patches(
                args.patches_dir,
                args.src_dir,
                skip_quality_patches=args.skip_quality_patches,
                strict_targets=args.strict_targets,
                dry_run=args.dry_run,
            )
        except FileNotFoundError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        for warn in warnings:
            print(f"WARN: {warn}", file=sys.stderr)
        print(f"Applied {len(copied)} overlay patch file(s).")

    manifest_changes = sanitize_manifest_splits(args.src_dir, dry_run=args.dry_run)
    for change in manifest_changes:
        print(f"Manifest fix: {change}")

    if args.min_sdk is not None:
        if args.min_sdk < 21 or args.min_sdk > 36:
            print(f"ERROR: --min-sdk out of valid Android API range (21..36): {args.min_sdk}", file=sys.stderr)
            return 2
        changed, old_sdk = update_apktool_min_sdk(args.src_dir / "apktool.yml", args.min_sdk, dry_run=args.dry_run)
        if old_sdk is None:
            print("WARN: minSdkVersion not found in apktool.yml", file=sys.stderr)
        elif changed:
            print(f"Updated minSdkVersion: {old_sdk} -> {args.min_sdk}")
            if args.min_sdk < old_sdk:
                print(
                    f"WARN: Lowering minSdkVersion ({old_sdk} -> {args.min_sdk}) is experimental; "
                    "devices below the original minSdk may hit missing-API crashes.",
                    file=sys.stderr,
                )
        else:
            print(f"minSdkVersion already {old_sdk}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
