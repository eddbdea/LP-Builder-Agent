# Porneste botul pe Windows si tine calculatorul treaz cat merge botul,
# chiar si cu capacul laptopului inchis. La oprire (Ctrl+C) totul revine cum era.
# Il pornesti cu dublu-click pe porneste.bat (sau pe scurtatura "Porneste Onyx").

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"

# 1. Calculatorul nu adoarme cat timp ruleaza fereastra asta (fara drepturi de administrator)
Add-Type -Namespace Onyx -Name Somn -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);
"@
$ES_CONTINUOUS = [uint32]"0x80000000"
$ES_SYSTEM_REQUIRED = [uint32]"0x00000001"
[void][Onyx.Somn]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED)

# 2. Capacul inchis nu mai pune laptopul in repaus (tinem minte setarea veche)
$Capac = $null
try {
    $iesire = powercfg /query SCHEME_CURRENT SUB_BUTTONS LIDACTION 2>$null | Out-String
    $valori = [regex]::Matches($iesire, "0x[0-9a-fA-F]{8}") | ForEach-Object { $_.Value }
    if ($valori.Count -ge 2) {
        $Capac = @{ AC = [Convert]::ToInt32($valori[-2], 16); DC = [Convert]::ToInt32($valori[-1], 16) }
        powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 | Out-Null
        powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 | Out-Null
        powercfg /setactive SCHEME_CURRENT | Out-Null
        Write-Host "Calculatorul ramane treaz cat merge botul, chiar si cu capacul inchis." -ForegroundColor Green
    } else {
        Write-Host "Calculatorul ramane treaz cat merge botul." -ForegroundColor Green
    }
} catch {
    Write-Host "Calculatorul ramane treaz cat merge botul (setarea capacului n-am putut-o schimba)." -ForegroundColor Yellow
}
Write-Host "Opresti botul cu Ctrl + C. Nu inchide fereastra din X, ca sa revina setarile." -ForegroundColor Yellow
Write-Host ""

# 3. Pornim botul; la oprire refacem setarile
try {
    & "$PSScriptRoot\.venv\Scripts\python.exe" bot.py
} finally {
    [void][Onyx.Somn]::SetThreadExecutionState($ES_CONTINUOUS)
    if ($Capac) {
        powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION $Capac.AC | Out-Null
        powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION $Capac.DC | Out-Null
        powercfg /setactive SCHEME_CURRENT | Out-Null
    }
    Write-Host "`nGata. Calculatorul poate adormi din nou normal." -ForegroundColor Green
}
