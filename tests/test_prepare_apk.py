#!/usr/bin/env python3
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "prepare-apk.py"

spec = importlib.util.spec_from_file_location("prepare_apk", SCRIPT_PATH)
assert spec and spec.loader
prepare_apk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_apk)


class TestPrepareApk(unittest.TestCase):
    def test_update_min_sdk_quoted_and_unquoted(self):
        with tempfile.TemporaryDirectory() as tmp:
            yml = Path(tmp) / "apktool.yml"
            yml.write_text("sdkInfo:\n  minSdkVersion: '32'\n  targetSdkVersion: '34'\n", encoding="utf-8")
            changed, old = prepare_apk.update_apktool_min_sdk(yml, 26)
            self.assertTrue(changed)
            self.assertEqual(old, 32)
            self.assertIn("minSdkVersion: '26'", yml.read_text(encoding="utf-8"))

            # Idempotent second run
            changed2, old2 = prepare_apk.update_apktool_min_sdk(yml, 26)
            self.assertFalse(changed2)
            self.assertEqual(old2, 26)

            # Unquoted variant
            yml.write_text("sdkInfo:\n  minSdkVersion: 32\n", encoding="utf-8")
            changed3, old3 = prepare_apk.update_apktool_min_sdk(yml, 28)
            self.assertTrue(changed3)
            self.assertEqual(old3, 32)
            self.assertIn("minSdkVersion: 28", yml.read_text(encoding="utf-8"))

    def test_sanitize_manifest_splits_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            manifest = src / "AndroidManifest.xml"
            manifest.write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
                'package="ru.yandex.music" android:isSplitRequired="true">\n'
                '  <application android:isSplitRequired="true" android:requiredSplitTypes="base__abi">\n'
                '    <meta-data android:name="com.android.vending.splits.required" android:value="true"/>\n'
                '    <meta-data android:name="com.android.vending.derived.apk.id" android:value="1"/>\n'
                '    <meta-data android:name="keep.me" android:value="ok"/>\n'
                '  </application>\n'
                '</manifest>\n',
                encoding="utf-8",
            )
            splits_xml = src / "res" / "xml" / "splits0.xml"
            splits_xml.parent.mkdir(parents=True, exist_ok=True)
            splits_xml.write_text("<splits/>", encoding="utf-8")

            changes = prepare_apk.sanitize_manifest_splits(src)
            self.assertGreaterEqual(len(changes), 4)
            self.assertFalse(splits_xml.exists())
            updated = manifest.read_text(encoding="utf-8")
            self.assertNotIn("isSplitRequired", updated)
            self.assertNotIn("com.android.vending.splits.required", updated)
            self.assertNotIn("com.android.vending.derived.apk.id", updated)
            self.assertIn("keep.me", updated)

            # Second run must be a no-op
            self.assertEqual(prepare_apk.sanitize_manifest_splits(src), [])

    def test_validate_smali_detects_crlf_and_unclosed_method(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "Bad.smali"
            bad.write_bytes(b".class public LBad;\r\n.method public a()V\r\n")
            errors = prepare_apk.validate_smali_file(bad)
            self.assertTrue(any("CRLF" in e for e in errors))
            self.assertTrue(any("EOF" in e for e in errors))

    def test_apply_overlay_skips_service_and_optional_quality_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patches = root / "patches"
            src = root / "src"
            (patches / "smali_classes4").mkdir(parents=True)
            (src / "smali_classes4").mkdir(parents=True)
            (patches / "smali_classes4" / "x7o.smali").write_text(".class public Lx7o;\n", encoding="utf-8")
            (patches / "smali_classes4" / "Other.smali").write_text(".class public LOther;\n", encoding="utf-8")
            (patches / "README.md").write_text("ignored\n", encoding="utf-8")
            (src / "smali_classes4" / "Other.smali").write_text(".class public LOther;\n", encoding="utf-8")

            copied, warnings = prepare_apk.apply_overlay_patches(patches, src, skip_quality_patches=True)
            self.assertEqual(copied, [str(Path("smali_classes4") / "Other.smali")])
            self.assertTrue(any("x7o.smali" in w for w in warnings))
            self.assertFalse((src / "README.md").exists())
            self.assertFalse((src / "smali_classes4" / "x7o.smali").exists())

    def test_check_apk_artifact_detects_compressed_arsc(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok_apk = Path(tmp) / "ok.apk"
            with zipfile.ZipFile(ok_apk, "w") as zf:
                zf.writestr("resources.arsc", b"ARSC", compress_type=zipfile.ZIP_STORED)
                zf.writestr("lib/arm64-v8a/libtest.so", b"ELF", compress_type=zipfile.ZIP_STORED)
            errors, notes = prepare_apk.check_apk_artifact(ok_apk)
            self.assertEqual(errors, [])
            self.assertTrue(any("arm64-v8a" in n for n in notes))

            bad_apk = Path(tmp) / "bad.apk"
            with zipfile.ZipFile(bad_apk, "w") as zf:
                zf.writestr("resources.arsc", b"ARSC" * 100, compress_type=zipfile.ZIP_DEFLATED)
                zf.writestr("res/xml/splits0.xml", b"<splits/>", compress_type=zipfile.ZIP_DEFLATED)
            errors2, _ = prepare_apk.check_apk_artifact(bad_apk)
            self.assertEqual(len(errors2), 2)

    def test_repo_patches_pass_static_validation(self):
        patches_dir = REPO_ROOT / "patches"
        if patches_dir.is_dir():
            errors = prepare_apk.validate_patches_dir(patches_dir)
            self.assertEqual(errors, [], f"Repo patches validation failed: {errors}")


if __name__ == "__main__":
    unittest.main()
