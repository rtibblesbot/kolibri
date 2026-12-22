param([string]$New, [string]$Scenario)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$EnvKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
$App = 'C:\Program Files\Kolibri'
$script:Failures = 0
function Check([bool]$Ok, [string]$What) { if ($Ok) { Write-Host "PASS: $What" } else { Write-Host "FAIL: $What"; $script:Failures++ } }
function RawPath { (Get-Item $EnvKey).GetValue('Path', '', 'DoNotExpandEnvironmentNames') }
function PathKind { (Get-Item $EnvKey).GetValueKind('Path') }
function Entries([string]$E) { @((RawPath) -split ';' | Where-Object { $_ -eq $E }).Count }
function NewTerminalEnv {
  $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
}
function Install([string]$Log) {
  $t = Get-Date
  $p = Start-Process $New -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=$Log" -PassThru
  if (-not $p.WaitForExit(600000)) { throw "installer hung" }
  "installer exit $($p.ExitCode) in $([int]((Get-Date)-$t).TotalSeconds)s"
  Check ($p.ExitCode -eq 0) "installer exits 0 ($Log)"
}
function StartWaiting {
  $i = New-Object Diagnostics.ProcessStartInfo "$App\kolibri.exe", 'manage deletefacility'
  $i.UseShellExecute = $false; $i.RedirectStandardInput = $true; $i.RedirectStandardOutput = $true
  $p = [Diagnostics.Process]::Start($i)
  Start-Sleep 25
  Check (-not $p.HasExited) 'a kolibri command is waiting for input'
  $p
}
Add-Type @'
using System; using System.Runtime.InteropServices;
public class W { [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindow(string c, string t);
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l); }
'@
function Uninstall {
  $p = Start-Process "$App\unins000.exe" -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=uninstall.log" -PassThru
  $deadline = (Get-Date).AddMinutes(4)
  # The uninstaller runs from a copy in TEMP, and asks about user data even when silent.
  while ((Get-Date) -lt $deadline -and ((Test-Path "$App\unins000.exe") -or (Get-Process _unins*,unins000 -EA 0))) {
    $h = [W]::FindWindow('#32770', $null)
    if ($h -ne [IntPtr]::Zero) { [void][W]::PostMessage($h, 0x111, [IntPtr]7, [IntPtr]0) }
    Start-Sleep -Milliseconds 500
  }
  Check (-not (Test-Path "$App\unins000.exe")) 'uninstaller finished'
  $left = @(Get-ChildItem $App -Recurse -File -EA 0)
  Check ($left.Count -eq 0) "no files left in the install directory ($($left.Count))"
  $left | Select-Object -First 5 | ForEach-Object FullName
}
function Subsystem([string]$F) { $b=[IO.File]::ReadAllBytes($F); $o=[BitConverter]::ToInt32($b,0x3c); [BitConverter]::ToInt16($b,$o+0x5c) }

$Before = RawPath
if ($Scenario -eq 'fresh') {
  Install install1.log
  Check ((RawPath) -ceq "$App;$Before") 'PATH gains only the install directory'
  Check ((PathKind) -eq 'ExpandString') 'PATH stays REG_EXPAND_SZ'
  NewTerminalEnv
  $env:KOLIBRI_HOME = $null
  "cmd: $(cmd /c 'kolibri --version')"; Check ($LASTEXITCODE -eq 0) 'kolibri --version in cmd'
  "ps51: $(powershell -NoProfile -Command 'kolibri --version')"; Check ($LASTEXITCODE -eq 0) 'kolibri --version in PowerShell'
  try {
    $pw = 'Aa1!' + [guid]::NewGuid().ToString('N').Substring(0,12)
    net user stduser $pw /add | Out-Null
    $cred = New-Object PSCredential('stduser', (ConvertTo-SecureString $pw -AsPlainText -Force))
    New-Item -ItemType Directory C:\pub -Force | Out-Null; icacls C:\pub /grant 'Users:(OI)(CI)M' | Out-Null
    $p = Start-Process cmd -ArgumentList '/c kolibri --version > C:\pub\v.txt 2>&1 & kolibri manage deletefacility < NUL > C:\pub\d.txt 2>&1' -Credential $cred -LoadUserProfile -WorkingDirectory C:\pub -PassThru
    [void]$p.WaitForExit(90000)
    "standard user: $(Get-Content C:\pub\v.txt -Raw)"; Check ((Get-Content C:\pub\v.txt -Raw) -match 'version') 'kolibri --version as a standard user'
    Get-Content C:\pub\d.txt -Tail 4
  } catch { "INCONCLUSIVE standard user: $_" }
  sc.exe query Kolibri | Select-String STATE
  Check ((Subsystem "$App\KolibriApp.exe") -eq 2) 'KolibriApp.exe is a windowed executable'
  Check ((Subsystem "$App\kolibri.exe") -eq 3) 'kolibri.exe is a console executable'
  "sizes: app $((Get-Item "$App\KolibriApp.exe").Length) command $((Get-Item "$App\kolibri.exe").Length)"
  $svc = (Get-CimInstance Win32_Service -Filter "Name='Kolibri'").ProcessId
  foreach ($c in 'start','stop','restart','services') {
    $o = cmd /c "kolibri $c 2>&1"; $code = $LASTEXITCODE; "$c -> $code $o"
    Check ($code -ne 0 -and "$o" -match 'Kolibri app') "kolibri $c is blocked"
  }
  Start-Sleep 3
  Check ((Get-CimInstance Win32_Service -Filter "Name='Kolibri'").ProcessId -eq $svc) 'the service still runs in the same process'
  cmd /c 'kolibri status'; "status exit $LASTEXITCODE"
  cmd /c 'kolibri manage help > help.txt'; Check ($LASTEXITCODE -eq 0 -and (Select-String deletefacility help.txt -Quiet)) 'manage help redirects to a file'
  cmd /c 'kolibri manage nosuchcommand 2>nul'; Check ($LASTEXITCODE -ne 0) "a failing command exits non-zero ($LASTEXITCODE)"
  cmd /c 'kolibri manage provisiondevice --facility Alpha --superusername admin --superuserpassword password --preset nonformal --language_id en --noinput' | Select-Object -Last 3
  cmd /c 'kolibri manage shell -c "from kolibri.core.auth.models import Facility; Facility.objects.create(name=chr(66)+chr(101)+chr(116)+chr(97))"' | Select-Object -Last 3
  "2`nyes`nyes" | Out-File answers.txt -Encoding ascii
  $t = Get-Date
  $o = cmd /c 'kolibri manage deletefacility < answers.txt 2>&1'; $code = $LASTEXITCODE
  $o; "deletefacility exit $code after $([int]((Get-Date)-$t).TotalSeconds)s"
  Check (("$o" -match 'Alpha') -and ("$o" -match 'Beta')) 'deletefacility lists the facilities'
  Check ($code -eq 0 -and "$o" -match 'Deletion complete') 'deletefacility returns after it has finished'
  cmd /c 'kolibri manage shell -c "from kolibri.core.auth.models import Facility; Facility.objects.create(name=chr(67))"' | Out-Null
  $w = StartWaiting
  Install install2.log
  Check $w.HasExited 'the waiting command was closed by the upgrade'
  Check ((RawPath) -ceq "$App;$Before") 'one PATH entry after a second install'
  $w = StartWaiting
  Uninstall
  Check $w.HasExited 'the waiting command was closed by the uninstall'
  Check ((RawPath) -ceq $Before) 'uninstall restores PATH exactly'
}
else {
  Invoke-WebRequest https://www.python.org/ftp/python/3.8.10/python-3.8.10-amd64.exe -OutFile py.exe
  Invoke-WebRequest https://github.com/learningequality/kolibri/releases/download/v0.19.5/kolibri-0.19.5-windows-setup.exe -OutFile old.exe
  # Arguments copied from the old installer's python-exe.bat, for all users so that the 0.19.5 installer finds it.
  Start-Process .\py.exe -Wait -ArgumentList '/quiet TargetDir=C:\Python38 InstallAllUsers=0 Include_doc=0 Include_pip=1 Include_test=0 Include_launcher=0 Include_tcltk=0'
  $p = Start-Process .\old.exe -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LOG=old.log' -PassThru
  if (-not $p.WaitForExit(600000)) { Get-Content old.log -Tail 20; throw 'old installer hung' }
  "old installer exit $($p.ExitCode)"
  $vars = 'KOLIBRI_SCRIPT_DIR','KOLIBRI_GUI_LANG','KOLIBRI_INSTALLATION_TYPE','KOLIBRI_INSTALLER_VERSION'
  $vars | ForEach-Object { "$_ = $((Get-Item $EnvKey).GetValue($_, $null, 'DoNotExpandEnvironmentNames'))" }
  $sd = (Get-Item $EnvKey).GetValue('KOLIBRI_SCRIPT_DIR'); $py = Join-Path (Split-Path $sd) 'python.exe'
  $OldPath = RawPath; "PATH: $OldPath"
  Check ((Entries '%KOLIBRI_SCRIPT_DIR%') -eq 1 -and (Test-Path "$sd\kolibri.exe")) 'the 0.19.5 install is in place'
  if ($Scenario -eq 'legacy-no-pip') { Remove-Item "$sd\pip.exe" }
  Install install.log
  Select-String -Path install.log -Pattern 'pip|legacy|environment|PATH to' | ForEach-Object Line
  if ($Scenario -eq 'legacy') {
    & $py -m pip show kolibri; Check ($LASTEXITCODE -ne 0) 'the pip package is gone'
    Check (-not (Test-Path "$sd\kolibri.exe")) 'the old kolibri.exe is gone'
  }
  Check (Test-Path $py) 'Python is still installed'
  foreach ($v in $vars) { Check ($null -eq (Get-Item $EnvKey).GetValue($v)) "$v is gone" }
  Check ((Entries '%KOLIBRI_SCRIPT_DIR%') -eq 0) 'the old PATH entry is gone'
  Check ((RawPath) -ceq ("$App;" + $OldPath.Replace('%KOLIBRI_SCRIPT_DIR%;',''))) 'other PATH entries are unchanged'
  NewTerminalEnv
  $v = cmd /c 'kolibri --version'; $v; Check ($LASTEXITCODE -eq 0 -and "$v" -notmatch '0\.19') 'kolibri runs the new version'
  cmd /c 'where kolibri'
}
"failures: $script:Failures"
exit $script:Failures
