[CmdletBinding()]
param(
    [string]$ToolsDir = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $ToolsDir) { $ToolsDir = Join-Path $RepoRoot "tools" }
New-Item -ItemType Directory -Path $ToolsDir -Force | Out-Null

$Items = @(
    @{
        Name   = "APKEditor-1.4.9.jar"
        Url    = "https://github.com/REAndroid/APKEditor/releases/download/V1.4.9/APKEditor-1.4.9.jar"
        Sha256 = $env:APKEDITOR_SHA256
    },
    @{
        Name   = "apktool_3.0.3.jar"
        Url    = "https://github.com/iBotPeaches/Apktool/releases/download/v3.0.3/apktool_3.0.3.jar"
        Sha256 = "dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423"
    },
    @{
        Name   = "uber-apk-signer-1.3.0.jar"
        Url    = "https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar"
        Sha256 = $env:SIGNER_SHA256
    }
)

foreach ($item in $Items) {
    $dest = Join-Path $ToolsDir $item.Name
    $tmp = "$dest.part"

    if (Test-Path -LiteralPath $dest) {
        $cur = (Get-FileHash -Algorithm SHA256 -LiteralPath $dest).Hash.ToLowerInvariant()
        if (-not $item.Sha256 -or $cur -eq $item.Sha256.ToLowerInvariant()) {
            Write-Host "OK (cached): $($item.Name) (sha256=$cur)"
            continue
        }
        Write-Warning "Checksum mismatch for $($item.Name), re-downloading..."
    }

    Write-Host "Downloading $($item.Name)..."
    Invoke-WebRequest -Uri $item.Url -OutFile $tmp -UseBasicParsing
    $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $tmp).Hash.ToLowerInvariant()
    if ($item.Sha256 -and $got -ne $item.Sha256.ToLowerInvariant()) {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        throw "SHA-256 mismatch for $($item.Name): expected $($item.Sha256), got $got"
    }
    Move-Item -LiteralPath $tmp -Destination $dest -Force
    Write-Host "OK: $($item.Name) (sha256=$got)"
}
