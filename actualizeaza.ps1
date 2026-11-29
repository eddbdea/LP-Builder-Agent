# Aduce ultima versiune a botului de pe GitHub (Windows). Cheile (.env), pozele si regulile tale raman.
# Pornesti cu dublu-click pe actualizeaza.bat sau pe "Actualizeaza Onyx" de pe Desktop.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$env:Path = "$HOME\.local\bin;$env:Path"
$Zip = "https://github.com/eddbdea/LP-Builder-Agent/archive/refs/heads/main.zip"

Write-Host "Actualizez botul Onyx..." -ForegroundColor Cyan
if ((Test-Path ".git") -and (Get-Command git -ErrorAction SilentlyContinue)) {
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { Write-Host "git pull n-a mers. Daca ai modificat fisiere de mana, spune-i lui Eduard." -ForegroundColor Red; exit 1 }
} else {
    $Tmp = Join-Path $env:TEMP ("onyx-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $Tmp | Out-Null
    try { Invoke-WebRequest $Zip -OutFile "$Tmp\bot.zip" -UseBasicParsing }
    catch { Write-Host "Nu am putut descarca de pe GitHub." -ForegroundColor Red; exit 1 }
    Expand-Archive "$Tmp\bot.zip" -DestinationPath $Tmp -Force
    $Sursa = Get-ChildItem $Tmp -Directory | Where-Object { $_.Name -like "*-main" } | Select-Object -First 1
    $Pastrez = @{}
    foreach ($f in "invatat.md", "reguli-sterse.txt") { if (Test-Path $f) { $Pastrez[$f] = Get-Content $f -Raw -Encoding UTF8 } }
    Copy-Item "$($Sursa.FullName)\*" . -Recurse -Force
    foreach ($f in $Pastrez.Keys) { [IO.File]::WriteAllText((Join-Path $PSScriptRoot $f), $Pastrez[$f], (New-Object Text.UTF8Encoding $false)) }
    Remove-Item $Tmp -Recurse -Force
}
# Python: intai cel oficial de pe python.org (semnat, Windows nu-l blocheaza),
# abia apoi cel adus de uv (pe unele calculatoare Smart App Control il blocheaza)
function Python-Merge {
    if (-not (Test-Path ".venv\Scripts\python.exe")) { return $false }
    $v = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    & .venv\Scripts\python.exe -c "print(1)" 2>$null | Out-Null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $v
    return $ok
}
function Fa-Python {
    $v = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    if (Test-Path ".venv") { Rename-Item .venv (".venv-vechi-" + (Get-Date -Format "yyyyMMddHHmmss")) }
    uv venv --python 3.13 --python-preference only-system .venv 2>&1 | Out-Null
    if (-not (Python-Merge)) {
        if (Test-Path ".venv") { Remove-Item .venv -Recurse -Force }
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Write-Host "  Instalez Python oficial de pe python.org (1-2 minute)..."
            winget install -e --id Python.Python.3.13 --scope user --silent --accept-source-agreements --accept-package-agreements | Out-Null
        }
        uv venv --python 3.13 --python-preference only-system .venv 2>&1 | Out-Null
    }
    if (-not (Python-Merge)) {
        if (Test-Path ".venv") { Remove-Item .venv -Recurse -Force }
        uv venv --python 3.13 .venv 2>&1 | Out-Null
    }
    $ErrorActionPreference = $v
    return (Python-Merge)
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression | Out-Null
    $env:Path = "$HOME\.local\bin;$env:Path"
}
if (-not (Python-Merge)) {
    if (-not (Fa-Python)) { Write-Host "Windows nu lasa Python sa ruleze. Instaleaza Python 3.13 de pe https://www.python.org/downloads/ (bifeaza Add python.exe to PATH), apoi ruleaza din nou instalarea." -ForegroundColor Red; exit 1 }
}
uv pip install --python .venv\Scripts\python.exe -r requirements.txt | Out-Null
# Pillow (pozele) nu merge pe Python prea nou: refacem mediul pe 3.13
& .venv\Scripts\python.exe -c "import PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    if (Fa-Python) { uv pip install --python .venv\Scripts\python.exe -r requirements.txt | Out-Null }
}

Write-Host "Gata. Daca botul mergea, opreste-l (Ctrl + C) si porneste-l din nou." -ForegroundColor Green
