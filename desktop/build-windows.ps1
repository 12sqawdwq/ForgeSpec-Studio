$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
    pnpm --dir web install --frozen-lockfile
    if ($LASTEXITCODE) { throw 'Workbench dependency installation failed' }
    pnpm --dir web run build
    if ($LASTEXITCODE) { throw 'Workbench build failed' }

    $target = 'x86_64-pc-windows-gnu'
    cargo build --locked --release --manifest-path desktop/Cargo.toml --target $target
    if ($LASTEXITCODE) { throw 'Desktop build failed' }
    $metadata = cargo metadata --format-version 1 --no-deps --manifest-path desktop/Cargo.toml | ConvertFrom-Json
    $release = Join-Path $metadata.target_directory "$target/release"
    $loader = Get-ChildItem "$release/build/webview2-com-sys-*/out/x64/WebView2Loader.dll" | Select-Object -Last 1
    Copy-Item $loader.FullName $release -Force
    $out = New-Item -ItemType Directory -Force outputs/desktop
    makensis "/DRELEASE_DIR=$release" "/DOUTPUT_DIR=$($out.FullName)" desktop/setup.nsi
    if ($LASTEXITCODE) { throw 'Installer build failed' }
} finally {
    Pop-Location
}
