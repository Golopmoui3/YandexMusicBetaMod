#!/usr/bin/env python3
"""APK build preparation, manifest sanitization, and verification helper for Mobile branch.

Uses only Python 3 standard library.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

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
    """Validate all .smali files under patches/."""
    if not patches_dir.is_dir():
        return [f"Patches directory not found: {patches_dir}"]

    smali_files = sorted(patches_dir.rglob("*.smali"))
    if not smali_files:
        return [f"No .smali files found in {patches_dir}"]

    errors: list[str] = []
    for smali in smali_files:
        errors.extend(validate_smali_file(smali))
    return errors


def apply_overlay_patches(
    patches_dir: Path,
    src_dir: Path,
    skip_quality_patches: bool = False,
    strict_targets: bool = False,
    dry_run: bool = False,
) -> tuple[list[str], list[str]]:
    """Copy validated patch files into decoded apktool src_dir, filtering service files."""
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
    parser.add_argument("--patches-dir", type=Path, help="Directory with overlay smali patches")
    parser.add_argument("--min-sdk", type=int, default=None, help="Set minSdkVersion in apktool.yml")
    parser.add_argument(
        "--skip-quality-patches",
        action="store_true",
        help="Skip forced LOSSLESS quality mapper patches (x7o/z7o)",
    )
    parser.add_argument(
        "--strict-targets",
        action="store_true",
        help="Fail if a patch file does not already exist in the decoded APK",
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

    if args.patches_dir:
        patch_errors = validate_patches_dir(args.patches_dir)
        if patch_errors:
            for err in patch_errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1

        copied, warnings = apply_overlay_patches(
            args.patches_dir,
            args.src_dir,
            skip_quality_patches=args.skip_quality_patches,
            strict_targets=args.strict_targets,
            dry_run=args.dry_run,
        )
        for warn in warnings:
            print(f"WARN: {warn}", file=sys.stderr)
        print(f"Applied {len(copied)} patch file(s).")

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
