[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$InputPath,

    [Parameter(Position = 1)]
    [string]$OutputPath = "YandexMusic-mod.apk",

    [string]$ApkEditorJar = "",
    [string]$ApktoolJar = "",
    [string]$SignerJar = "",
    [string]$Keystore = $env:KEYSTORE,
    [string]$KsAlias = $(if ($env:KS_ALIAS) { $env:KS_ALIAS } else { "ymmod" }),
    [string]$MinSdk = $(if ($null -ne $env:MIN_SDK) { $env:MIN_SDK } else { "26" }),
    [string]$JavaHeap = $(if ($env:JAVA_HEAP) { $env:JAVA_HEAP } else { "4g" }),
    [switch]$SkipQualityPatches,
    [switch]$StrictTargets,
    [switch]$KeepWork
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $ApkEditorJar) { $ApkEditorJar = if ($env:APKEDITOR_JAR) { $env:APKEDITOR_JAR } else { Join-Path $RepoRoot "tools\APKEditor-1.4.9.jar" } }
if (-not $ApktoolJar)   { $ApktoolJar   = if ($env:APKTOOL_JAR)   { $env:APKTOOL_JAR }   else { Join-Path $RepoRoot "tools\apktool_3.0.3.jar" } }
if (-not $SignerJar)    { $SignerJar    = if ($env:SIGNER_JAR)    { $env:SIGNER_JAR }    else { Join-Path $RepoRoot "tools\uber-apk-signer-1.3.0.jar" } }

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed (exit $LASTEXITCODE): $Exe $($Arguments -join ' ')"
    }
}

# 1. Dependency checks
if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    throw "java not found in PATH (Java 17+ required)"
}
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$javaVerOut = (& java -version 2>&1 | Out-String).Trim()
$ErrorActionPreference = $prevEap
if ($javaVerOut -notmatch 'version\s+"(\d+)' -or [int]$Matches[1] -lt 17) {
    throw "Java 17+ is required. Detected: $javaVerOut"
}

$PythonCmd = $null
if (Get-Command python -ErrorAction SilentlyContinue) { $PythonCmd = "python" }
elseif (Get-Command py -ErrorAction SilentlyContinue) { $PythonCmd = "py" }
if (-not $PythonCmd) {
    throw "Python 3 is required (not found in PATH)"
}

if (-not (Test-Path -LiteralPath $InputPath)) { throw "Input not found: $InputPath" }
if (-not (Test-Path -LiteralPath $ApktoolJar)) { throw "Missing $ApktoolJar (run scripts\download-tools.ps1)" }
if (-not $Keystore -or -not (Test-Path -LiteralPath $Keystore)) { throw "Keystore is not set or not found: $Keystore" }

$KsPass = $env:KS_PASS
if ($null -eq $KsPass) {
    $sec = Read-Host -Prompt "Keystore password for $Keystore" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { $KsPass = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
$KsKeyPass = if ($null -ne $env:KS_KEY_PASS) { $env:KS_KEY_PASS } else { $KsPass }

$WorkDir = Join-Path ([System.IO.Path]::GetTempPath()) ("ymmod_" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null

try {
    $MergedApk = Join-Path $WorkDir "merged.apk"
    $SrcDir = Join-Path $WorkDir "src"
    $UnsignedApk = Join-Path $WorkDir "unsigned.apk"
    $SignedDir = Join-Path $WorkDir "signed"
    New-Item -ItemType Directory -Path $SignedDir -Force | Out-Null

    $item = Get-Item -LiteralPath $InputPath
    if ($item.PSIsContainer) {
        if (-not (Test-Path -LiteralPath $ApkEditorJar)) { throw "Missing $ApkEditorJar (run scripts\download-tools.ps1)" }
        Write-Host "[1/6] Merging split APK directory via APKEditor..."
        Invoke-Checked java @("-Xmx$JavaHeap", "-jar", $ApkEditorJar, "m", "-i", $InputPath, "-o", $MergedApk)
    } elseif ($item.Extension.ToLowerInvariant() -in @(".apks", ".xapk", ".apkm")) {
        Write-Host "[1/6] Extracting split archive: $InputPath"
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $ExtractedDir = Join-Path $WorkDir "extracted"
        [System.IO.Compression.ZipFile]::ExtractToDirectory($item.FullName, $ExtractedDir)
        $SplitsDir = Join-Path $WorkDir "splits"
        New-Item -ItemType Directory -Path $SplitsDir -Force | Out-Null
        $apks = @(Get-ChildItem -Path $ExtractedDir -Recurse -File -Filter "*.apk")
        if ($apks.Count -eq 0) { throw "No .apk files found inside $InputPath" }
        foreach ($apk in $apks) {
            Copy-Item -LiteralPath $apk.FullName -Destination (Join-Path $SplitsDir $apk.Name) -Force
        }
        if ($apks.Count -eq 1) {
            Copy-Item -LiteralPath (Join-Path $SplitsDir $apks[0].Name) -Destination $MergedApk -Force
        } else {
            if (-not (Test-Path -LiteralPath $ApkEditorJar)) { throw "Missing $ApkEditorJar (run scripts\download-tools.ps1)" }
            Write-Host "Merging $($apks.Count) split APKs via APKEditor..."
            Invoke-Checked java @("-Xmx$JavaHeap", "-jar", $ApkEditorJar, "m", "-i", $SplitsDir, "-o", $MergedApk)
        }
    } else {
        Write-Host "[1/6] Using single APK input..."
        Copy-Item -LiteralPath $InputPath -Destination $MergedApk -Force
    }

    Write-Host "[2/6] Decoding APK via apktool..."
    Invoke-Checked java @("-Xmx$JavaHeap", "-jar", $ApktoolJar, "d", "-f", "-o", $SrcDir, $MergedApk)

    Write-Host "[3/6] Applying patches and sanitizing manifest..."
    $prepArgs = @(
        (Join-Path $RepoRoot "scripts\prepare-apk.py"),
        "--src-dir", $SrcDir,
        "--patches-dir", (Join-Path $RepoRoot "patches")
    )
    if ($MinSdk) { $prepArgs += @("--min-sdk", $MinSdk) }
    if ($SkipQualityPatches) { $prepArgs += "--skip-quality-patches" }
    if ($StrictTargets) { $prepArgs += "--strict-targets" }
    Invoke-Checked $PythonCmd $prepArgs

    Write-Host "[4/6] Rebuilding APK via apktool..."
    Invoke-Checked java @("-Xmx$JavaHeap", "-jar", $ApktoolJar, "b", "-o", $UnsignedApk, $SrcDir)

    $OutParent = Split-Path -Parent $OutputPath
    if ($OutParent) { New-Item -ItemType Directory -Path $OutParent -Force | Out-Null }

    $zipalignCmd = Get-Command zipalign -ErrorAction SilentlyContinue
    $apksignerCmd = Get-Command apksigner -ErrorAction SilentlyContinue

    Write-Host "[5/6] Aligning and signing APK..."
    if ($zipalignCmd -and $apksignerCmd) {
        $AlignedApk = Join-Path $WorkDir "aligned.apk"
        $prev = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & $zipalignCmd.Source -p -P 16 -f 4 $UnsignedApk $AlignedApk 2>$null
        $alignRc = $LASTEXITCODE
        $ErrorActionPreference = $prev
        if ($alignRc -ne 0) {
            Invoke-Checked $zipalignCmd.Source @("-p", "-f", "4", $UnsignedApk, $AlignedApk)
        }
        $env:KS_PASS = $KsPass
        $env:KS_KEY_PASS = $KsKeyPass
        try {
            Invoke-Checked $apksignerCmd.Source @(
                "sign",
                "--v1-signing-enabled", "true",
                "--v2-signing-enabled", "true",
                "--v3-signing-enabled", "true",
                "--ks", $Keystore,
                "--ks-key-alias", $KsAlias,
                "--ks-pass", "env:KS_PASS",
                "--key-pass", "env:KS_KEY_PASS",
                "--out", $OutputPath,
                $AlignedApk
            )
            Invoke-Checked $apksignerCmd.Source @("verify", "--print-certs", $OutputPath)
        } finally {
            Remove-Item Env:KS_PASS -ErrorAction SilentlyContinue
            Remove-Item Env:KS_KEY_PASS -ErrorAction SilentlyContinue
        }
    } else {
        if (-not (Test-Path -LiteralPath $SignerJar)) { throw "Missing $SignerJar (run scripts\download-tools.ps1)" }
        Write-Warning "Using uber-apk-signer (credentials passed via process args; uses build-tools 33 zipalign)."
        Invoke-Checked java @(
            "-Xmx$JavaHeap", "-jar", $SignerJar,
            "-a", $UnsignedApk,
            "--out", $SignedDir,
            "--ks", $Keystore,
            "--ksAlias", $KsAlias,
            "--ksPass", $KsPass,
            "--ksKeyPass", $KsKeyPass
        )
        $signedApks = @(Get-ChildItem -Path $SignedDir -File -Filter "*-aligned-signed.apk")
        if ($signedApks.Count -ne 1) {
            throw "Expected exactly 1 *-aligned-signed.apk in $SignedDir, found $($signedApks.Count)"
        }
        Copy-Item -LiteralPath $signedApks[0].FullName -Destination $OutputPath -Force
    }

    Write-Host "[6/6] Verifying APK packaging and computing SHA-256..."
    Invoke-Checked $PythonCmd @((Join-Path $RepoRoot "scripts\prepare-apk.py"), "--check-apk", $OutputPath)

    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $OutputPath).Hash.ToLowerInvariant()
    Write-Host "Done: $OutputPath"
    Write-Host "$hash  $OutputPath"
} finally {
    if ($KeepWork) {
        Write-Host "KeepWork enabled: preserving $WorkDir"
    } elseif (Test-Path -LiteralPath $WorkDir) {
        Remove-Item -LiteralPath $WorkDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
