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

# 2. uv: instaleaza Python si pachetele, fara drepturi de administrator
Pas "2/6 Pregatesc Python"
if (-not (Are "uv")) {
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression | Out-Null
    $env:Path = "$HOME\.local\bin;$env:Path"
}
if (-not (Are "uv")) { Opreste "Nu am putut instala uv (instalatorul de Python)." }
if (-not (Test-Path ".venv")) { uv venv --python 3.13 .venv | Out-Null }
Ok "Python e gata"

Pas "3/6 Instalez pachetele botului"
uv pip install --python .venv\Scripts\python.exe -r requirements.txt | Out-Null
if ($LASTEXITCODE -ne 0) { Opreste "Nu am putut instala pachetele." }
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

Write-Host ""
Write-Host "Gata! Botul e instalat." -ForegroundColor Green
Write-Host "  Ca sa-l pornesti: dublu-click pe 'Porneste Onyx' de pe Desktop."
Write-Host "  Lasi fereastra deschisa cat vrei sa mearga botul; il opresti cu Ctrl + C."
Write-Host "  Cat merge botul, calculatorul nu adoarme (nici cu capacul inchis); la oprire revine normal."
Write-Host ""
$R = Read-Host "Il pornesc acum? (Enter = da, n = nu)"
if ($R -ne "n") { Start-Process (Join-Path $Dest "porneste.bat") -WorkingDirectory $Dest }
