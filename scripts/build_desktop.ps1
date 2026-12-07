param(
    [string]$Python = "python",
    [string]$Version = "0.1.0",
    [switch]$InstallDependencies,
    [switch]$Clean,
    [switch]$Console,
    [switch]$Package
)

$ErrorActionPreference = "Stop"
$workspaceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$entryPoint = Join-Path $workspaceRoot "desktop.py"
$distPath = Join-Path $workspaceRoot "dist"
$workPath = Join-Path $workspaceRoot "build\desktop"

if ($InstallDependencies) {
    & $Python -m pip install -e "$workspaceRoot[desktop]"
    if ($LASTEXITCODE -ne 0) { throw "Failed to install desktop dependencies." }
}

if ($Clean) {
    if (Test-Path -LiteralPath $workPath) {
        $resolvedWorkPath = (Resolve-Path -LiteralPath $workPath).Path
        if (-not $resolvedWorkPath.StartsWith((Join-Path $workspaceRoot "build"), [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove build output outside the workspace."
        }
        Remove-Item -LiteralPath $resolvedWorkPath -Recurse -Force
    }
}

$windowMode = if ($Console) { "--console" } else { "--windowed" }
& $Python -m PyInstaller --noconfirm --clean --onedir $windowMode `
    --name "AI Workspace" `
    --distpath $distPath `
    --workpath $workPath `
    --specpath $workPath `
    --add-data "$workspaceRoot\config\system.toml;config" `
    --add-data "$workspaceRoot\DASHBOARD\frontend;DASHBOARD\frontend" `
    $entryPoint

if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
Write-Host "Built: $distPath\AI Workspace\AI Workspace.exe"

if ($Package) {
    $appPath = Join-Path $distPath "AI Workspace"
    $readmePath = Join-Path $workspaceRoot "DASHBOARD\DESKTOP_APP.md"
    $archivePath = Join-Path $distPath "AI-Workspace-windows-x64-v$Version.zip"
    if (Test-Path -LiteralPath $archivePath) { Remove-Item -LiteralPath $archivePath -Force }
    Compress-Archive -LiteralPath $appPath, $readmePath -DestinationPath $archivePath -CompressionLevel Optimal
    Write-Host "Packaged: $archivePath"
}
