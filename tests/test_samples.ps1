# Automatic tests for the 4 PLC sample programs, run against the real compiled program in PLCSIM Advanced V19
# (instance PLC_Samples_1, CPU in RUN). Presses buttons / moves sensors through the Runtime API and checks outputs.
# Real time, no time scaling, so timer checks measure real seconds.
# Usage: pwsh -File test_samples.ps1 [-Only motor|traffic|tank|conveyor]
param([string]$Only = '')
Add-Type -Path 'C:\Program Files\Siemens\Automation\PLCSIM_V19\resources\bin\wwwroot\assets\lib\runtime\Siemens.Simatic.Simulation.Runtime.Api.x64.dll'
$i = [Siemens.Simatic.Simulation.Runtime.SimulationRuntimeManager]::CreateInterface('PLC_Samples_1')
if ("$($i.OperatingState)" -ne 'Run') { throw "PLC is not in RUN ($($i.OperatingState))" }
$i.UpdateTagList()
$here = Split-Path $PSScriptRoot -Parent   # repo root; results go to results\
$script:pass = 0; $script:fail = 0; $script:lines = @()
function Log($s) { $script:lines += $s; Write-Host $s }
function Check($name, $ok, $detail = '') {
  if ($ok) { $script:pass++; Log "  PASS  $name $detail" } else { $script:fail++; Log "  FAIL  $name $detail" }
}
function W($tag, $v) { $i.WriteBool($tag, [bool]$v) }
function B($tag) { [bool]$i.ReadBool($tag) }
function N($tag) { [int]$i.ReadInt16($tag) }
function F($tag) { [double]$i.ReadFloat($tag) }
function Pulse($tag) { W $tag 1; Start-Sleep -Milliseconds 150; W $tag 0; Start-Sleep -Milliseconds 150 }
function Settle { Start-Sleep -Milliseconds 200 }
# Wait until a condition is true; returns seconds waited or -1 on timeout. Optional $watch runs on every sample.
# Times are measured on the PLC's own clock (PLCSIM virtual time), the reference its timers use.
function WaitFor([scriptblock]$cond, [double]$timeout, [scriptblock]$watch = $null, $v0 = $null) {
  if (-not $v0) { $v0 = $i.SystemTime }
  $sw = [Diagnostics.Stopwatch]::StartNew()
  while ($sw.Elapsed.TotalSeconds -lt $timeout) {
    if ($watch) { & $watch }
    if (& $cond) { return [math]::Round(($i.SystemTime - $v0).TotalSeconds, 2) }
    Start-Sleep -Milliseconds 50
  }
  return -1
}
# Start from a known state: every input off.
foreach ($t in 'Stop_PB','Fwd_PB','Rev_PB','TL_Enable','TL_Ped_Button','Tank_Enable','Tank_Simulate','Tank_Demand','Tank_Manual','Tank_Ack',
                'Conv_Start','Conv_Stop','Conv_Reset','Conv_Infeed_Eye','Conv_Tall_Eye','Conv_Divert_Eye') { W $t 0 }
$i.WriteInt16('Tank_Raw', 13824)
Start-Sleep 1

# ---------------- 1. Motor forward/reverse (LAD) ----------------
if (-not $Only -or $Only -eq 'motor') {
  Log "1. Motor forward/reverse (ladder, FC1)"
  Pulse 'Stop_PB'; Settle
  Check 'idle: both contactors off' ((-not (B 'KM1_Fwd')) -and (-not (B 'KM2_Rev'))) "status=$(N 'Motor_Status')"
  $c0 = N 'Start_Count'
  Pulse 'Fwd_PB'; Settle
  Check 'FWD press latches KM1' ((B 'KM1_Fwd') -and -not (B 'KM2_Rev')) "status=$(N 'Motor_Status')"
  Check 'status = 1 (forward)' ((N 'Motor_Status') -eq 1)
  Check 'start counter +1' ((N 'Start_Count') -eq $c0 + 1) "count=$(N 'Start_Count')"
  $script:both = $false
  $watch = { if ((B 'KM1_Fwd') -and (B 'KM2_Rev')) { $script:both = $true } }
  $swR = $i.SystemTime; Pulse 'Rev_PB'
  Check 'REV while running: both off, status 3 (changing)' ((-not (B 'KM1_Fwd')) -and (-not (B 'KM2_Rev')) -and (N 'Motor_Status') -eq 3)
  $t = WaitFor { B 'KM2_Rev' } 6 $watch $swR
  Check 'reverse starts after the dead time' ($t -ge 2.6 -and $t -le 3.4) "KM2 on $t s after the REV press (want 3 s)"
  Check 'status = 2 (reverse)' ((N 'Motor_Status') -eq 2)
  Check 'KM1 and KM2 never on together' (-not $script:both)
  Pulse 'Stop_PB'; Settle
  Check 'STOP drops everything' ((-not (B 'KM1_Fwd')) -and (-not (B 'KM2_Rev')) -and (N 'Motor_Status') -eq 0)
  Start-Sleep 1
  Check 'stays off after STOP is released' ((-not (B 'KM1_Fwd')) -and (-not (B 'KM2_Rev')))
  W 'Fwd_PB' 1; W 'Rev_PB' 1; Settle; W 'Fwd_PB' 0; W 'Rev_PB' 0; Settle
  Check 'FWD and REV together start nothing' ((-not (B 'KM1_Fwd')) -and (-not (B 'KM2_Rev')))
}

# ---------------- 2. Traffic light (LAD) ----------------
if (-not $Only -or $Only -eq 'traffic') {
  Log "2. Traffic light with pedestrian button (ladder, FC2)"
  W 'TL_Enable' 0; Settle
  Check 'switched off: red only, no walk' ((B 'TL_Red') -and -not (B 'TL_Green') -and -not (B 'TL_Amber') -and -not (B 'TL_Walk'))
  $script:multi = $false; $script:trace = @()
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $watch = {
    $on = @(); foreach ($l in 'TL_Red','TL_Amber','TL_Green') { if (B $l) { $on += $l } }
    if ($on.Count -ne 1) { $script:multi = $true }
    $s = ($on -join '+') + $(if (B 'TL_Walk') { '+Walk' } else { '' })
    if (-not $script:trace -or $script:trace[-1].s -ne $s) { $script:trace += [pscustomobject]@{ t = [math]::Round($sw.Elapsed.TotalSeconds, 2); s = $s } }
  }
  W 'TL_Enable' 1
  Check 'switched on: starts in red with walk' ((WaitFor { (B 'TL_Red') -and (B 'TL_Walk') } 1 $watch) -ge 0)
  $tRed = WaitFor { B 'TL_Green' } 18 $watch
  Check 'red phase 10 s, then green' ($tRed -ge 9.6 -and $tRed -le 10.5) "red lasted $tRed s"
  $tG = WaitFor { B 'TL_Amber' } 35 $watch
  Check 'green 20 s, then amber' ($tG -ge 19.6 -and $tG -le 20.5) "green lasted $tG s"
  $tA = WaitFor { B 'TL_Red' } 8 $watch
  Check 'amber 3 s, then red' ($tA -ge 2.6 -and $tA -le 3.5) "amber lasted $tA s"
  Check 'walk lamp on during red' (B 'TL_Walk')
  $null = WaitFor { B 'TL_Green' } 18 $watch
  Start-Sleep 2
  $swP = $i.SystemTime; Pulse 'TL_Ped_Button'
  $tP = WaitFor { B 'TL_Amber' } 35 $watch $swP
  Check 'pedestrian button cuts green to 5 s' ($tP -ge 4.3 -and $tP -le 5.5) "amber came $tP s after the press"
  $null = WaitFor { B 'TL_Red' } 8 $watch
  Check 'request cleared once red starts' (-not (B 'TL_Ped_Req'))
  Check 'never two lamps (or none) at once' (-not $script:multi)
  W 'TL_Enable' 0; Settle
  Check 'switched off again: red, no walk' ((B 'TL_Red') -and -not (B 'TL_Walk'))
  $script:trace | ForEach-Object { "$($_.t),$($_.s)" } | Set-Content "$here\results\traffic_trace.csv"
}

# ---------------- 3. Tank level (SCL) ----------------
if (-not $Only -or $Only -eq 'tank') {
  Log "3. Tank level control (SCL, FB1)"
  # Real sensor mode first: raw values from the 4-20 mA card.
  W 'Tank_Simulate' 0; W 'Tank_Enable' 1; W 'Tank_Demand' 1
  $i.WriteInt16('Tank_Raw', 13824); Settle
  Check 'raw 13824 reads as 50 %' ([math]::Abs((F 'Tank_Level_Pct') - 50) -lt 0.1) ("level={0:N1}" -f (F 'Tank_Level_Pct'))
  Check 'outlet open on demand' (B 'Tank_Outlet')
  $i.WriteInt16('Tank_Raw', 4000); Settle
  Check 'below 20 %: pump starts' (B 'Tank_Pump') ("level={0:N1}" -f (F 'Tank_Level_Pct'))
  $i.WriteInt16('Tank_Raw', 1000); Settle
  Check 'below 5 %: low alarm, outlet shut' ((B 'Tank_Alarm_Low') -and -not (B 'Tank_Outlet'))
  $i.WriteInt16('Tank_Raw', 2200); Settle
  Check 'at 8 %: still shut (hysteresis to 10 %)' ((B 'Tank_Alarm_Low') -and -not (B 'Tank_Outlet'))
  $i.WriteInt16('Tank_Raw', 3000); Settle
  Check 'above 10 %: outlet opens again' ((-not (B 'Tank_Alarm_Low')) -and (B 'Tank_Outlet'))
  $swF = $i.SystemTime; $i.WriteInt16('Tank_Raw', 32767)
  Start-Sleep -Milliseconds 800
  Check 'bad raw value ignored for the first 2 s' (-not (B 'Tank_Fault'))
  $tF = WaitFor { B 'Tank_Fault' } 4 $null $swF
  Check 'sensor fault after 2 s' ($tF -ge 1.8 -and $tF -le 2.4) "fault came $tF s after the bad value"
  Check 'fault: pump off, outlet shut, status 4' ((-not (B 'Tank_Pump')) -and -not (B 'Tank_Outlet') -and (N 'Tank_Status') -eq 4)
  $i.WriteInt16('Tank_Raw', 13824); Start-Sleep 1
  Check 'fault clears when the value is good again' (-not (B 'Tank_Fault'))

  # Simulated tank: real filling and draining over time.
  W 'Tank_Simulate' 1; W 'Tank_Demand' 1; Settle
  $l0 = F 'Tank_Level_Pct'
  $tLow = WaitFor { B 'Tank_Pump' } 40
  Check 'model drains, pump starts at 20 %' ($tLow -ge 0 -and [math]::Abs((F 'Tank_Level_Pct') - 20) -lt 1.5) ("from {0:N1} %, pump on at {1:N1} % after {2} s" -f $l0, (F 'Tank_Level_Pct'), $tLow)
  $tHigh = WaitFor { -not (B 'Tank_Pump') } 60
  Check 'pump stops at 80 %' ($tHigh -ge 0 -and [math]::Abs((F 'Tank_Level_Pct') - 80) -lt 1.5) ("pump off at {0:N1} % after {1} s" -f (F 'Tank_Level_Pct'), $tHigh)
  W 'Tank_Demand' 0; W 'Tank_Manual' 1
  $tTrip = WaitFor { B 'Tank_Alarm_High' } 15
  Check 'manual pump trips at 95 %' ($tTrip -ge 0 -and -not (B 'Tank_Pump') -and (N 'Tank_Status') -eq 3) ("level={0:N1}" -f (F 'Tank_Level_Pct'))
  W 'Tank_Manual' 0; Pulse 'Tank_Ack'
  Check 'ack while still at 95 % does not clear' (B 'Tank_Alarm_High')
  W 'Tank_Demand' 1; Start-Sleep 1.5; Pulse 'Tank_Ack'
  Check 'ack below 95 % clears the alarm' (-not (B 'Tank_Alarm_High')) ("level={0:N1}" -f (F 'Tank_Level_Pct'))
  W 'Tank_Enable' 0; W 'Tank_Demand' 0; Settle
  Check 'disabled: pump and outlet off, status 0' ((-not (B 'Tank_Pump')) -and -not (B 'Tank_Outlet') -and (N 'Tank_Status') -eq 0)
}

# ---------------- 4. Conveyor sorting (SCL) ----------------
if (-not $Only -or $Only -eq 'conveyor') {
  Log "4. Conveyor with height sorting (SCL, FB2)"
  Pulse 'Conv_Reset'
  Pulse 'Conv_Start'
  Check 'start: belt runs, status 1' ((B 'Conv_Motor') -and (N 'Conv_Status') -eq 1)
  $boxes = @($true, $false, $true, $false, $false)   # tall, short, tall, short, short
  foreach ($tall in $boxes) { W 'Conv_Tall_Eye' $tall; Pulse 'Conv_Infeed_Eye'; W 'Conv_Tall_Eye' 0 }
  Check '5 boxes tracked on the belt' ((N 'Conv_Queue_Len') -eq 5)
  $pushes = @()
  foreach ($k in 0..4) {
    W 'Conv_Divert_Eye' 1; Start-Sleep -Milliseconds 120
    $pushes += (B 'Conv_Diverter')
    W 'Conv_Divert_Eye' 0
    $null = WaitFor { -not (B 'Conv_Diverter') } 2
  }
  Check 'diverter pushes only the tall boxes, in order' (($pushes -join ',') -eq 'True,False,True,False,False') "pushes=$($pushes -join ',')"
  Check 'counts: 2 tall, 3 short, belt empty' ((N 'Conv_Count_Tall') -eq 2 -and (N 'Conv_Count_Short') -eq 3 -and (N 'Conv_Queue_Len') -eq 0)
  W 'Conv_Divert_Eye' 1; Start-Sleep -Milliseconds 120
  Check 'divert eye with an empty belt: no push' (-not (B 'Conv_Diverter')); W 'Conv_Divert_Eye' 0
  $swJ = $i.SystemTime; W 'Conv_Infeed_Eye' 1
  $tJ = WaitFor { B 'Conv_Jam' } 6 $null $swJ
  Check 'jam after the infeed eye is blocked 4 s' ($tJ -ge 3.6 -and $tJ -le 4.5) "jam after $tJ s"
  Check 'jam stops the belt, status 2' ((-not (B 'Conv_Motor')) -and (N 'Conv_Status') -eq 2)
  W 'Conv_Infeed_Eye' 0; Pulse 'Conv_Start'
  Check 'start is refused while jammed' (-not (B 'Conv_Motor'))
  Pulse 'Conv_Reset'; Pulse 'Conv_Start'
  Check 'reset clears the jam and counters, belt restarts' ((B 'Conv_Motor') -and -not (B 'Conv_Jam') -and (N 'Conv_Count_Tall') -eq 0)
  W 'Conv_Stop' 1; Settle
  Check 'stop button stops the belt' (-not (B 'Conv_Motor')); W 'Conv_Stop' 0
}

$ca = $i.SystemTime; $cw = Get-Date; Start-Sleep 3; $rate = ($i.SystemTime - $ca).TotalSeconds / ((Get-Date) - $cw).TotalSeconds
Log ""
Log ("PLC clock rate vs wall clock: {0:N2} (timer checks use the PLC clock)" -f $rate)
Log "RESULT: $($script:pass) passed, $($script:fail) failed  ($(Get-Date -Format 'yyyy-MM-dd HH:mm'), PLCSIM Advanced V19, CPU 1511-1 PN, real time)"
$script:lines | Set-Content "$here\results\test_results$(if ($Only) { "_$Only" }).txt"
if ($script:fail) { exit 1 }
