#!/usr/bin/env python3
import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "prepare-apk.py"

spec = importlib.util.spec_from_file_location("prepare_apk", SCRIPT_PATH)
assert spec and spec.loader
prepare_apk = importlib.util.module_from_spec(spec)
# Python 3.12 dataclasses resolve string annotations via sys.modules[__module__]
sys.modules[spec.name] = prepare_apk
spec.loader.exec_module(prepare_apk)


ACCOUNT_SMALI = """\
.class public final Lmd;
.super Ljava/lang/Object;
.source "SourceFile"

# instance fields
.field private final h:Ljava/lang/Boolean;
    .annotation runtime Lcom/google/gson/annotations/SerializedName;
        value = "isChild"
    .end annotation
.end field

.field private final i:Ljava/lang/Boolean;
    .annotation runtime Lcom/google/gson/annotations/SerializedName;
        value = "hasPlus"
    .end annotation
.end field

.field private final j:Ljava/lang/Boolean;
    .annotation runtime Lcom/google/gson/annotations/SerializedName;
        value = "hasMusicSubscription"
    .end annotation
.end field


# virtual methods
.method public final d()Ljava/lang/Boolean;
    .locals 0

    .line 1
    iget-object p0, p0, Lmd;->j:Ljava/lang/Boolean;

    .line 2
    return-object p0
.end method

.method public final e()Ljava/lang/Boolean;
    .locals 0

    .line 1
    iget-object p0, p0, Lmd;->i:Ljava/lang/Boolean;

    .line 2
    return-object p0
.end method

.method public final j()Ljava/lang/Boolean;
    .locals 0

    .line 1
    iget-object p0, p0, Lmd;->h:Ljava/lang/Boolean;

    .line 2
    return-object p0
.end method
"""


def list_dto_smali(class_name, serialized_value, metadata_group, getter_name="a"):
    return "\n".join(
        [
            f".class public final L{class_name};",
            ".super Ljava/lang/Object;",
            '.source "SourceFile"',
            "",
            "# annotations",
            ".annotation runtime Lkotlin/Metadata;",
            "    d1 = {",
            '        "\\u0000"',
            "    }",
            "    d2 = {",
            f'        "L{class_name};",',
            f'        "{serialized_value}",',
            f'        "{metadata_group}"',
            "    }",
            ".end annotation",
            "",
            "# instance fields",
            ".field private final a:Ljava/util/List;",
            "    .annotation runtime Lcom/google/gson/annotations/SerializedName;",
            f'        value = "{serialized_value}"',
            "    .end annotation",
            ".end field",
            "",
            "# virtual methods",
            f".method public final {getter_name}()Ljava/util/List;",
            "    .locals 0",
            "",
            "    .line 1",
            f"    iget-object p0, p0, L{class_name};->a:Ljava/util/List;",
            "",
            "    .line 2",
            "    return-object p0",
            ".end method",
            "",
        ]
    )


TELEMETRY_SMALI = """\
.class public final Lf0p;
.super Ljava/lang/Object;
.source "SourceFile"

# direct methods
.method static constructor <clinit>()V
    .locals 2

    const-string v0, "https://logovo.strm.yandex.ru/log"

    const-string v1, "https://logovo.strm.yandex.ru/perf"

    const-string v2, "https://log.strm.yandex.ru/perf"

    const-string v3, "https://frontend.vh.yandex.ru/uaas/android_player"
.end method

.method public final toString()Ljava/lang/String;
    .locals 1

    const-string v0, "NetworkEndpoints(strmLog="

    return-object v0
.end method
"""


QUALITY_ENUM_SMALI = """\
.class public final enum Ld7f;
.super Ljava/lang/Enum;
.source "SourceFile"

# static fields
.field public static final enum b:Ld7f;
.field public static final enum c:Ld7f;
.field public static final enum d:Ld7f;
.field public static final enum e:Ld7f;

# instance fields
.field public final a:Ljava/lang/String;

# direct methods
.method static constructor <clinit>()V
    .locals 7

    new-instance v0, Ld7f;

    const/4 v1, 0x0

    const-string v2, "high_quality"

    const-string v3, "LOSSLESS"

    invoke-direct {v0, v3, v1, v2}, Ld7f;-><init>(Ljava/lang/String;ILjava/lang/String;)V

    sput-object v0, Ld7f;->b:Ld7f;

    new-instance v1, Ld7f;

    const/4 v2, 0x1

    const-string v3, "balanced"

    const-string v4, "NORMAL"

    invoke-direct {v1, v4, v2, v3}, Ld7f;-><init>(Ljava/lang/String;ILjava/lang/String;)V

    sput-object v1, Ld7f;->c:Ld7f;

    new-instance v2, Ld7f;

    const/4 v3, 0x2

    const-string v4, "efficient"

    const-string v5, "LOW"

    invoke-direct {v2, v5, v3, v4}, Ld7f;-><init>(Ljava/lang/String;ILjava/lang/String;)V

    sput-object v2, Ld7f;->d:Ld7f;

    new-instance v3, Ld7f;

    const/4 v4, 0x3

    const-string v5, "auto"

    const-string v6, "AUTO"

    invoke-direct {v3, v6, v4, v5}, Ld7f;-><init>(Ljava/lang/String;ILjava/lang/String;)V

    sput-object v3, Ld7f;->e:Ld7f;

    return-void
.end method

.method public static valueOf(Ljava/lang/String;)Ld7f;
    .locals 1

    const-class v0, Ld7f;

    invoke-static {v0, p0}, Ljava/lang/Enum;->valueOf(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;

    move-result-object p0

    check-cast p0, Ld7f;

    return-object p0
.end method
"""


def mapper_smali(class_name, enum_name):
    return "\n".join(
        [
            f".class public final L{class_name};",
            ".super Ljava/lang/Object;",
            '.source "SourceFile"',
            "",
            "# direct methods",
            f".method public static a(L{enum_name};)Ld7f;",
            "    .locals 1",
            "",
            "    invoke-virtual {p0}, Ljava/lang/Enum;->ordinal()I",
            "",
            "    move-result p0",
            "",
            "    if-eqz p0, :cond_0",
            "",
            "    sget-object p0, Ld7f;->e:Ld7f;",
            "",
            "    return-object p0",
            "",
            "    :cond_0",
            "    sget-object p0, Ld7f;->c:Ld7f;",
            "",
            "    return-object p0",
            ".end method",
            "",
        ]
    )


DECOY_QUALITY_ENUM_SMALI = """\
.class public final enum Lm3f;
.super Ljava/lang/Enum;
.source "SourceFile"

# direct methods
.method static constructor <clinit>()V
    .locals 1

    const-string v0, "high_quality_on"

    const-string v1, "high_quality_off"
.end method
"""


PASSPORT_SIGNATURE_SMALI = """\
.class public final Lf03;
.super Ljava/lang/Object;
.source "SourceFile"

# direct methods
.method private final k()Ljava/lang/Object;
    .locals 8

    :cond_6
    invoke-static {}, LX;->a()Z
    move-result v2

    if-eqz v2, :cond_7

    goto/16 :goto_4

    :cond_7
    invoke-static {}, LX;->b()Z
    move-result v2

    if-eqz v2, :cond_d

    goto/16 :goto_3

    :cond_d
    move v2, v7

    goto :goto_5

    :cond_e
    :goto_4
    const-string v3, "releaseRuntimeChecks: valid alien signature: passed"

    :cond_f
    invoke-static {p1, p0}, Lcom/yandex/passport/internal/u;->b(Landroid/content/Context;Lio/appmetrica/analytics/IReporterYandex;)Z
    move-result v2

    :goto_5
    if-eqz v2, :cond_10

    goto :goto_7

    :cond_10
    invoke-virtual {v0}, Lcom/yandex/passport/internal/entities/i;->d()Z
    move-result v0

    if-eqz v0, :cond_11

    sget-object v0, Lcom/yandex/passport/common/logger/b;->b:Lcom/yandex/passport/common/logger/b;
    goto :goto_6

    :cond_11
    sget-object v0, Lcom/yandex/passport/common/logger/b;->b:Lcom/yandex/passport/common/logger/b;

    :goto_6
    new-instance v1, Ljava/lang/IllegalStateException;
    const-string v2, "Internal error, application signature mismatch"
    invoke-direct {v1, v2}, Ljava/lang/IllegalStateException;-><init>(Ljava/lang/String;)V
    const-string v0, "Passport initial error: "
    invoke-static {v0, v1}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;)I
    sget-object p0, Lkotlin/Unit;->a:Lkotlin/Unit;
    return-object p0

    :goto_7
    sget-object p0, Lkotlin/Unit;->a:Lkotlin/Unit;
    return-object p0
.end method
"""


LISTENING_PROMO_SMALI = """\
.class public final Lnly;
.super Ljava/lang/Object;
.source "SourceFile"

# direct methods
.method public static h()Lj5l;
    .locals 14

    .line 1
    const-string v1, "url"

    .line 2
    const-string v3, "promoTitle"

    .line 3
    const-string v4, "intervalDays"

    .line 4
    const-string v5, "thresholdSec"

    .line 5
    const-string v7, "subtitle"

    .line 6
    const-string v8, "imageUrl"

    .line 7
    new-instance v9, Lj5l;

    .line 8
    invoke-direct {v9}, Lj5l;-><init>()V

    .line 9
    return-object v9
.end method

.method public final i()Lj5l;
    .locals 1

    .line 1
    const-string v0, "promoTitle"

    .line 2
    const-string v1, "intervalDays"

    .line 3
    const-string v2, "thresholdSec"

    .line 4
    const-string v3, "subtitle"

    .line 5
    const-string v4, "imageUrl"

    .line 6
    sget-object v0, Lj5l;->a:Lj5l;

    .line 7
    return-object v0
.end method

.method public static j()Ljava/lang/String;
    .locals 1

    .line 1
    const-string v0, "promoTitle"

    .line 2
    return-object v0
.end method
"""


class TestPrepareApk(unittest.TestCase):
    def _write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def _build_sample_tree(self, root: Path) -> None:
        self._write(root, "smali_classes2/md.smali", ACCOUNT_SMALI)
        self._write(root, "smali_classes3/d7f.smali", QUALITY_ENUM_SMALI)
        self._write(root, "smali_classes3/m3f.smali", DECOY_QUALITY_ENUM_SMALI)
        self._write(root, "smali_classes3/xsw.smali", mapper_smali("xsw", "hb50"))
        self._write(root, "smali_classes4/zsw.smali", mapper_smali("zsw", "usw"))
        self._write(root, "smali_classes4/gfd.smali", list_dto_smali("gfd", "donations", "skeleton-blocks"))
        self._write(root, "smali_classes4/huf.smali", list_dto_smali("huf", "promotions", "skeleton-blocks"))
        self._write(root, "smali_classes2/g20.smali", list_dto_smali("g20", "donations", "shared-model-parsers"))
        self._write(root, "smali_classes6/f0p.smali", TELEMETRY_SMALI)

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
                '  <uses-permission android:name="com.yandex.permission.READ_CREDENTIALS"/>\n'
                '  <permission android:name="com.yandex.permission.READ_CREDENTIALS" '
                'android:protectionLevel="signature"/>\n'
                '  <permission android:name="com.yandex.music.RELAY_PERMISSION" '
                'android:protectionLevel="signature"/>\n'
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
            self.assertNotIn('<permission android:name="com.yandex.permission.READ_CREDENTIALS"', updated)
            self.assertIn('<uses-permission android:name="com.yandex.permission.READ_CREDENTIALS"', updated)
            self.assertIn('<permission android:name="com.yandex.music.RELAY_PERMISSION"', updated)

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

    def test_signature_patches_plus_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._write(src, "smali_classes2/md.smali", ACCOUNT_SMALI)
            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            plus_reports = [r for r in reports if r.target == "plus-flags"]
            self.assertEqual(len(plus_reports), 2)
            self.assertTrue(all(r.status == "patched" for r in plus_reports))

            patched = (src / "smali_classes2/md.smali").read_text(encoding="utf-8")
            d_method = patched.split(".method public final d()Ljava/lang/Boolean;")[1].split(".end method")[0]
            e_method = patched.split(".method public final e()Ljava/lang/Boolean;")[1].split(".end method")[0]
            j_method = patched.split(".method public final j()Ljava/lang/Boolean;")[1].split(".end method")[0]
            self.assertIn("sget-object p0, Ljava/lang/Boolean;->TRUE:Ljava/lang/Boolean;", d_method)
            self.assertIn("sget-object p0, Ljava/lang/Boolean;->TRUE:Ljava/lang/Boolean;", e_method)
            self.assertNotIn("iget-object", d_method)
            self.assertIn("iget-object p0, p0, Lmd;->h:Ljava/lang/Boolean;", j_method)
            self.assertEqual(prepare_apk.validate_smali_file(src / "smali_classes2" / "md.smali"), [])

            # Idempotent second run
            before = (src / "smali_classes2/md.smali").read_bytes()
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            plus_reports2 = [r for r in reports2 if r.target == "plus-flags"]
            self.assertTrue(all(r.status == "already" for r in plus_reports2))
            self.assertEqual(before, (src / "smali_classes2/md.smali").read_bytes())

    def test_signature_patches_empty_donation_and_promotion_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._build_sample_tree(src)
            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            by_target = {r.target: r for r in reports if r.status in ("patched", "already")}
            self.assertEqual(by_target["donations"].path, "smali_classes4/gfd.smali")
            self.assertEqual(by_target["promotions"].path, "smali_classes4/huf.smali")

            for rel in ("smali_classes4/gfd.smali", "smali_classes4/huf.smali"):
                text = (src / rel).read_text(encoding="utf-8")
                self.assertIn("new-instance v0, Ljava/util/ArrayList;", text)
                self.assertIn("invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V", text)
                self.assertNotIn("iget-object p0, p0", text)
                self.assertEqual(prepare_apk.validate_smali_file(src / rel), [])

            # Decoy DTO without skeleton-blocks metadata must stay untouched.
            decoy = (src / "smali_classes2/g20.smali").read_text(encoding="utf-8")
            self.assertIn("iget-object p0, p0, Lg20;->a:Ljava/util/List;", decoy)

            first_bytes = {
                rel: (src / rel).read_bytes() for rel in ("smali_classes4/gfd.smali", "smali_classes4/huf.smali")
            }
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            self.assertTrue(all(r.status == "already" for r in reports2 if r.target in ("donations", "promotions")))
            for rel, before in first_bytes.items():
                self.assertEqual(before, (src / rel).read_bytes())

    def test_signature_patches_telemetry_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._write(src, "smali_classes6/f0p.smali", TELEMETRY_SMALI)
            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            telemetry = [r for r in reports if r.target == "telemetry"]
            self.assertEqual(len(telemetry), 1)
            self.assertEqual(telemetry[0].status, "patched")

            text = (src / "smali_classes6/f0p.smali").read_text(encoding="utf-8")
            self.assertIn('const-string v0, "https://127.0.0.1:9/log"', text)
            self.assertIn('const-string v1, "https://127.0.0.1:9/perf"', text)
            self.assertIn('const-string v3, "https://127.0.0.1:9/uaas/android_player"', text)
            self.assertNotIn("strm.yandex.ru", text)
            self.assertNotIn("frontend.vh.yandex.ru", text)
            self.assertEqual(prepare_apk.validate_smali_file(src / "smali_classes6" / "f0p.smali"), [])

            before = (src / "smali_classes6/f0p.smali").read_bytes()
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            telemetry2 = [r for r in reports2 if r.target == "telemetry"]
            self.assertEqual(telemetry2[0].status, "already")
            self.assertEqual(before, (src / "smali_classes6/f0p.smali").read_bytes())

    def test_signature_patches_quality_mappers_and_skip_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._build_sample_tree(src)

            # With --skip-quality-patches the mappers must stay untouched.
            skipped = prepare_apk.apply_signature_patches(src, skip_quality_patches=True, strict_targets=False)
            self.assertFalse([r for r in skipped if r.target == "quality"])
            self.assertIn("Ljava/lang/Enum;->ordinal()I", (src / "smali_classes3/xsw.smali").read_text(encoding="utf-8"))

            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            quality = [r for r in reports if r.target == "quality"]
            self.assertEqual({r.status for r in quality}, {"patched"})
            self.assertEqual({r.path for r in quality}, {"smali_classes3/xsw.smali", "smali_classes4/zsw.smali"})

            for rel in ("smali_classes3/xsw.smali", "smali_classes4/zsw.smali"):
                text = (src / rel).read_text(encoding="utf-8")
                self.assertIn("sget-object v0, Ld7f;->b:Ld7f;", text)
                self.assertNotIn("ordinal()I", text)
                self.assertEqual(prepare_apk.validate_smali_file(src / rel), [])

            # Enum's own valueOf and decoy enum must stay untouched.
            self.assertIn("Enum;->valueOf", (src / "smali_classes3/d7f.smali").read_text(encoding="utf-8"))
            self.assertNotIn("ymmod:lossless", (src / "smali_classes3/d7f.smali").read_text(encoding="utf-8"))
            self.assertNotIn("ymmod", (src / "smali_classes3/m3f.smali").read_text(encoding="utf-8"))

            first_bytes = {
                rel: (src / rel).read_bytes() for rel in ("smali_classes3/xsw.smali", "smali_classes4/zsw.smali")
            }
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            quality2 = [r for r in reports2 if r.target == "quality"]
            self.assertEqual({r.status for r in quality2}, {"already"})
            for rel, before in first_bytes.items():
                self.assertEqual(before, (src / rel).read_bytes())

    def test_signature_patches_passport_signature_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._write(src, "smali/f03.smali", PASSPORT_SIGNATURE_SMALI)

            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            passport = [r for r in reports if r.target == "passport-signature"]
            self.assertEqual(len(passport), 1)
            self.assertEqual(passport[0].status, "patched")
            self.assertEqual(passport[0].path, "smali/f03.smali")

            patched = (src / "smali/f03.smali").read_text(encoding="utf-8")
            self.assertIn("# ymmod:passport-signature", patched)
            self.assertIn("    :goto_5\n    # ymmod:passport-signature\n    const/4 v2, 0x1\n", patched)
            self.assertEqual(patched.count("ymmod:passport-signature"), 1)
            self.assertEqual(prepare_apk.validate_smali_file(src / "smali" / "f03.smali"), [])

            before = (src / "smali" / "f03.smali").read_bytes()
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            passport2 = [r for r in reports2 if r.target == "passport-signature"]
            self.assertEqual(len(passport2), 1)
            self.assertEqual(passport2[0].status, "already")
            self.assertEqual(before, (src / "smali" / "f03.smali").read_bytes())

    def test_signature_patches_listening_promo_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._write(src, "smali/nly.smali", LISTENING_PROMO_SMALI)

            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            promo = [r for r in reports if r.target == "listening-promo"]
            self.assertEqual(len(promo), 1)
            self.assertEqual(promo[0].status, "patched")
            self.assertEqual(promo[0].path, "smali/nly.smali")

            text = (src / "smali/nly.smali").read_text(encoding="utf-8")
            h_method = text.split(".method public static h()Lj5l;")[1].split(".end method")[0]
            self.assertIn("# ymmod:listening-promo", h_method)
            self.assertIn("const/4 v0, 0x0", h_method)
            self.assertIn("return-object v0", h_method)
            self.assertNotIn("promoTitle", h_method)
            # Both non-matching methods must stay untouched.
            i_method = text.split(".method public final i()Lj5l;")[1].split(".end method")[0]
            j_method = text.split(".method public static j()Ljava/lang/String;")[1].split(".end method")[0]
            self.assertIn("Lj5l;->a:Lj5l;", i_method)
            self.assertNotIn("ymmod:listening-promo", i_method)
            self.assertIn('"promoTitle"', j_method)
            self.assertNotIn("ymmod:listening-promo", j_method)
            self.assertEqual(prepare_apk.validate_smali_file(src / "smali" / "nly.smali"), [])

            before = (src / "smali" / "nly.smali").read_bytes()
            reports2 = prepare_apk.apply_signature_patches(src, strict_targets=False)
            promo2 = [r for r in reports2 if r.target == "listening-promo"]
            self.assertEqual(len(promo2), 1)
            self.assertEqual(promo2[0].status, "already")
            self.assertEqual(before, (src / "smali" / "nly.smali").read_bytes())

    def test_patch_passport_account_type_resource(self):
        original_xml = (
            '<?xml version="1.0" encoding="utf-8"?>\r\n'
            "<resources>\r\n"
            '    <string name="passport_account_type">com.yandex.passport</string>\r\n'
            '    <string name="keep_me">com.yandex.passport</string>\r\n'
            "</resources>\r\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            strings_xml = src / "res" / "values" / "strings.xml"
            strings_xml.parent.mkdir(parents=True)
            strings_xml.write_bytes(original_xml.encode("utf-8"))

            report = prepare_apk.patch_passport_account_type(src)
            self.assertEqual(report.target, "passport-account-type")
            self.assertEqual(report.status, "patched")
            self.assertEqual(report.path, "res/values/strings.xml")

            patched_bytes = strings_xml.read_bytes()
            patched = patched_bytes.decode("utf-8")
            self.assertIn(
                '<string name="passport_account_type">com.yandex.passport.sso</string>', patched
            )
            self.assertIn('<string name="keep_me">com.yandex.passport</string>', patched)
            self.assertIn(b"\r\n", patched_bytes)
            self.assertEqual(patched_bytes.count(b"\r\n"), original_xml.count("\r\n"))

            report2 = prepare_apk.patch_passport_account_type(src)
            self.assertEqual(report2.status, "already")
            self.assertEqual(patched_bytes, strings_xml.read_bytes())

    def test_patch_passport_account_type_missing_and_ambiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            strings_xml = src / "res" / "values" / "strings.xml"
            strings_xml.parent.mkdir(parents=True)

            missing = prepare_apk.patch_passport_account_type(src)
            self.assertEqual(missing.status, "missing")

            strings_xml.write_text(
                '<resources>\n'
                '  <string name="passport_account_type">com.yandex.passport</string>\n'
                '  <string name="passport_account_type">com.yandex.passport</string>\n'
                "</resources>\n",
                encoding="utf-8",
            )
            ambiguous = prepare_apk.patch_passport_account_type(src)
            self.assertEqual(ambiguous.status, "ambiguous")
            self.assertIn("com.yandex.passport<", strings_xml.read_text(encoding="utf-8"))

    def test_signature_patches_strict_and_missing_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            self._write(src, "smali_classes2/md.smali", ACCOUNT_SMALI)

            with self.assertRaises(FileNotFoundError):
                prepare_apk.apply_signature_patches(src, strict_targets=True)

            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            missing_targets = {r.target for r in reports if r.status == "missing"}
            self.assertTrue({"donations", "promotions", "telemetry", "quality"}.issubset(missing_targets))

    def test_signature_patches_reports_ambiguous_candidates_without_patching(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            self._write(src, "smali_classes4/gfd.smali", list_dto_smali("gfd", "donations", "skeleton-blocks"))
            self._write(src, "smali_classes4/gfx.smali", list_dto_smali("gfx", "donations", "skeleton-blocks"))
            before = (src / "smali_classes4/gfd.smali").read_bytes()

            reports = prepare_apk.apply_signature_patches(src, strict_targets=False)
            donations = [r for r in reports if r.target == "donations"]
            self.assertEqual(len(donations), 1)
            self.assertEqual(donations[0].status, "ambiguous")
            self.assertEqual(before, (src / "smali_classes4/gfd.smali").read_bytes())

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
