# Instalarea automata a botului Onyx pe Windows.
# Rulezi in PowerShell (nu trebuie ca Administrator):
#   irm https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.ps1 | iex
# sau, daca ai primit folderul (zip): click dreapta pe instaleaza.ps1 -> Run with PowerShell.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Repo = "eddbdea/LP-Builder-Agent"
$Zip  = "https://github.com/$Repo/archive/refs/heads/main.zip"
$Dest = Join-Path $HOME "LP-Builder-Agent"
$env:Path = "$HOME\.local\bin;$env:Path"

function Pas($t)  { Write-Host "`n> $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "  [OK] $t" -ForegroundColor Green }
function Opreste($t) { Write-Host "`n[EROARE] $t" -ForegroundColor Red; Read-Host "Apasa Enter ca sa inchizi"; exit 1 }
function Are($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

Write-Host ""
Write-Host "Instalez botul Onyx. Dureaza cateva minute; la final iti pun cateva intrebari." -ForegroundColor Yellow

# 1. Proiectul: folderul in care e scriptul (zip primit) sau il descarcam de pe GitHub
Pas "1/6 Descarc botul"
$Aici = if ($PSScriptRoot) { $PSScriptRoot } else { "" }
if ($Aici -and (Test-Path (Join-Path $Aici "bot.py"))) {
    $Dest = $Aici
    Ok "Folosesc folderul primit: $Dest"
} elseif ((Test-Path (Join-Path $Dest ".git")) -and (Are "git")) {
    git -C $Dest pull --ff-only
    if ($LASTEXITCODE -ne 0) { Opreste "Nu am putut actualiza cu git pull (ai modificari locale?)." }
    Ok "Am actualizat botul cu git pull: $Dest"
} elseif (-not (Test-Path $Dest) -and (Are "git")) {
    git clone "https://github.com/$Repo.git" $Dest
    if ($LASTEXITCODE -ne 0) { Opreste "Nu am putut descarca botul cu git. Daca proiectul e privat, cere-i lui Eduard acces sau folderul (zip)." }
    Ok "Botul e in $Dest (cu git, se actualizeaza cu git pull)"
} else {
    $Tmp = Join-Path $env:TEMP ("onyx-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $Tmp | Out-Null
    try { Invoke-WebRequest $Zip -OutFile "$Tmp\bot.zip" -UseBasicParsing }
    catch { Opreste "Nu am putut descarca botul de pe GitHub. Daca proiectul e privat, cere-i lui Eduard folderul (zip), dezarhiveaza-l si ruleaza instaleaza.ps1 din el." }
    Expand-Archive "$Tmp\bot.zip" -DestinationPath $Tmp -Force
    $Sursa = Get-ChildItem $Tmp -Directory | Where-Object { $_.Name -like "*-main" } | Select-Object -First 1
    New-Item -ItemType Directory -Path $Dest -Force | Out-Null
    $Pastrez = @{}
    foreach ($f in "invatat.md", "reguli-sterse.txt") {      # regulile tale raman, cele noi vin la pornire
        $c = Join-Path $Dest $f
        if (Test-Path $c) { $Pastrez[$f] = Get-Content $c -Raw -Encoding UTF8 }
    }
    Copy-Item "$($Sursa.FullName)\*" $Dest -Recurse -Force    # .env, .venv si uploads existente raman
    foreach ($f in $Pastrez.Keys) { [IO.File]::WriteAllText((Join-Path $Dest $f), $Pastrez[$f], (New-Object Text.UTF8Encoding $false)) }
    Remove-Item $Tmp -Recurse -Force
    Ok "Botul e in $Dest"
}
Set-Location $Dest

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

# 2. uv: instaleaza Python si pachetele, fara drepturi de administrator
Pas "2/6 Pregatesc Python"
if (-not (Are "uv")) {
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression | Out-Null
    $env:Path = "$HOME\.local\bin;$env:Path"
}
if (-not (Are "uv")) { Opreste "Nu am putut instala uv (instalatorul de Python)." }
if (-not (Python-Merge)) {
    if (-not (Fa-Python)) { Opreste "Windows nu lasa Python sa ruleze. Instaleaza Python 3.13 de pe https://www.python.org/downloads/ (bifeaza Add python.exe to PATH), apoi ruleaza din nou instalarea." }
}
Ok "Python e gata"

Pas "3/6 Instalez pachetele botului"
uv pip install --python .venv\Scripts\python.exe -r requirements.txt | Out-Null
if ($LASTEXITCODE -ne 0) { Opreste "Nu am putut instala pachetele." }
$vechi = $ErrorActionPreference; $ErrorActionPreference = "Continue"
# Pillow (pozele) nu merge pe Python prea nou: refacem mediul pe 3.13
& .venv\Scripts\python.exe -c "import PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    if (Fa-Python) { uv pip install --python .venv\Scripts\python.exe -r requirements.txt | Out-Null }
}
& .venv\Scripts\python.exe -c "import PIL" 2>$null
$merge = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $vechi
if (-not $merge) { Opreste "Nu am putut instala Pillow (pentru poze)." }
Ok "Pachetele sunt instalate"

# 3. Claude Code: doar ca sa te loghezi o data cu abonamentul Claude
Pas "4/6 Instalez Claude"
if (-not (Are "claude")) {
    Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression | Out-Null
    $env:Path = "$HOME\.local\bin;$env:Path"
}
if (-not (Are "claude")) { Opreste "Nu am putut instala Claude Code." }
Ok "Claude e instalat"

# 4. Asistentul: tokenuri, ID, Shopify -> .env
Pas "5/6 Configurez botul"
$env:PYTHONIOENCODING = "utf-8"
& .venv\Scripts\python.exe configureaza.py
if ($LASTEXITCODE -ne 0) { Opreste "Configurarea nu s-a terminat. Ruleaza din nou instalarea cand ai cheile." }

# 4b. Codex: pozele pe abonamentul ChatGPT (doar daca ai ales asta)
if ((Test-Path ".env") -and (Select-String -Path ".env" -Pattern "^POZE_PRIN=chatgpt" -Quiet)) {
    Pas "Pozele pe contul ChatGPT (Codex)"
    if (-not (Are "codex")) {
        if (-not (Are "npm") -and (Are "winget")) {
            winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements | Out-Null
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        }
        if (Are "npm") { npm install -g @openai/codex | Out-Null }
    }
    if (Are "codex") {
        $vechi = $ErrorActionPreference; $ErrorActionPreference = "Continue"
        $stare = (codex login status 2>&1 | Out-String)
        if ($stare -match "(?i)chatgpt") { Ok "Codex e logat in contul ChatGPT" }
        else {
            Write-Host "  Se deschide browserul: logheaza-te cu contul ChatGPT (Plus sau Pro)."
            codex login
            $stare = (codex login status 2>&1 | Out-String)
            if ($stare -match "(?i)chatgpt") { Ok "Codex e logat in contul ChatGPT" }
            else { Write-Host "  [!] Nu pare logat. Mai tarziu, in PowerShell: codex login" -ForegroundColor Yellow }
        }
        $ErrorActionPreference = $vechi
    } else {
        Write-Host "  [!] N-am putut instala Codex. Instaleaza Node.js de pe https://nodejs.org (LTS) si ruleaza din nou instalarea." -ForegroundColor Yellow
    }
}

# 5. Logarea in Claude
Pas "6/6 Te loghezi in Claude"
function Logat {
    $vechi = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { $null = claude -p "Raspunde doar cu OK" 2>&1; $rez = ($LASTEXITCODE -eq 0) } catch { $rez = $false }
    $ErrorActionPreference = $vechi
    return $rez
}
if (Logat) {
    Ok "Esti deja logat in Claude"
} else {
    Write-Host "  Acum se deschide Claude. Alege logarea cu contul Claude (Pro sau Max),"
    Write-Host "  termina in browser, iar cand vezi ecranul Claude scrie /exit si apasa Enter."
    Read-Host "  Apasa Enter ca sa continui"
    claude
    if (Logat) { Ok "Logat in Claude" }
    else { Write-Host "  [!] Nu pare sa fii logat. Mai incearca: deschide PowerShell, scrie claude si urmeaza pasii." -ForegroundColor Yellow }
}

# 6. Scurtatura de pe Desktop
$Desktop = [Environment]::GetFolderPath("Desktop")
$Lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Desktop "Porneste Onyx.lnk"))
$Lnk.TargetPath = Join-Path $Dest "porneste.bat"
$Lnk.WorkingDirectory = $Dest
$Lnk.Save()
$Lnk2 = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Desktop "Actualizeaza Onyx.lnk"))
$Lnk2.TargetPath = Join-Path $Dest "actualizeaza.bat"
$Lnk2.WorkingDirectory = $Dest
$Lnk2.Save()

Write-Host ""
Write-Host "Gata! Botul e instalat." -ForegroundColor Green
Write-Host "  Ca sa-l pornesti: dublu-click pe 'Porneste Onyx' de pe Desktop."
Write-Host "  Lasi fereastra deschisa cat vrei sa mearga botul; il opresti cu Ctrl + C."
Write-Host "  Cat merge botul, calculatorul nu adoarme (nici cu capacul inchis); la oprire revine normal."
Write-Host ""
$R = Read-Host "Il pornesc acum? (Enter = da, n = nu)"
if ($R -ne "n") { Start-Process (Join-Path $Dest "porneste.bat") -WorkingDirectory $Dest }
