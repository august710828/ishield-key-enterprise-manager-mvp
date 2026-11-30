$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$downloadsDir = Join-Path $env:USERPROFILE 'Downloads'
$defaultKitDir = Join-Path $downloadsDir 'iShield_Key_Management_Kit_Windows (2)\iShield_Key_Management_Kit_Windows'
$kitDir = if ($env:IKM_KIT_DIR) { $env:IKM_KIT_DIR } else { $defaultKitDir }
$cliDir = Join-Path $kitDir 'iKMcli'
$cliExe = Join-Path $cliDir 'iKMcli.exe'
$kitLicense = Join-Path $kitDir 'LICENSE'
$versionFile = Join-Path $kitDir 'version.txt'
$releaseRoot = Join-Path $projectDir 'portable-release'
$packageName = 'iShieldKeyManagerPortable-v0.1.0'
$packageDir = Join-Path $releaseRoot $packageName
$distDir = Join-Path $releaseRoot 'build-output'
$workDir = Join-Path $releaseRoot 'pyinstaller-work'

if (!(Test-Path -LiteralPath $cliExe -PathType Leaf)) {
    throw "找不到 iKMcli.exe：$cliExe。請設定 IKM_KIT_DIR 指向 Swissbit 套件資料夾。"
}
if (!(Test-Path -LiteralPath $kitLicense -PathType Leaf)) {
    throw "找不到 Swissbit LICENSE：$kitLicense。"
}
if (!(Test-Path -LiteralPath (Join-Path $cliDir 'opensource-licenses') -PathType Container)) {
    throw "找不到 iKMcli 第三方授權資料夾。"
}

python -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw '尚未安裝 PyInstaller。請先執行：python -m pip install PyInstaller' }
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

python -m PyInstaller --clean --noconfirm --onefile --console `
    --name iShieldKeyManagerPortable `
    --distpath $distDir `
    --specpath $workDir `
    --workpath $workDir `
    --add-data "$projectDir\index.html;." `
    --add-data "$cliDir;vendor\iKMcli" `
    (Join-Path $projectDir 'server.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 建置失敗。' }

New-Item -ItemType Directory -Force -Path $packageDir | Out-Null
$licenseDir = Join-Path $packageDir 'LICENSES\iKMcli'
New-Item -ItemType Directory -Force -Path $licenseDir | Out-Null
Copy-Item -LiteralPath (Join-Path $distDir 'iShieldKeyManagerPortable.exe') -Destination $packageDir -Force
Copy-Item -LiteralPath $kitLicense -Destination (Join-Path $packageDir 'Swissbit-iShield-Key-Management-Kit-LICENSE.txt') -Force
Copy-Item -LiteralPath (Join-Path $cliDir 'opensource-licenses') -Destination $licenseDir -Recurse -Force
if (Test-Path -LiteralPath $versionFile) {
    Copy-Item -LiteralPath $versionFile -Destination (Join-Path $packageDir 'Swissbit-Kit-version.txt') -Force
}
@'
iShield Key 管理台｜免安裝版

1. 解壓縮此 ZIP。
2. 執行 iShieldKeyManagerPortable.exe。
3. 管理台會在瀏覽器開啟；若瀏覽器沒有自動開啟，請看執行視窗顯示的本機網址。
4. 連接一把 iShield Key，掃描裝置後即可使用「自動盤點服務」。
5. 關閉執行視窗即可停止。資產與服務盤點資料保存在 EXE 同一資料夾的 ishield_inventory.sqlite3。

此版本包含原始 Swissbit iKMcli 二進位檔及其授權聲明。請依 Swissbit 授權和本發佈包內的 LICENSES 使用；本管理台不是 Swissbit 官方產品。
'@ | Set-Content -LiteralPath (Join-Path $packageDir '使用說明.txt') -Encoding UTF8

$zipPath = Join-Path $releaseRoot "$packageName.zip"
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
Compress-Archive -Path (Join-Path $packageDir '*') -DestinationPath $zipPath -CompressionLevel Optimal
Write-Output "Portable package created: $zipPath"
