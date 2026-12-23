# Keeps the PLCSIM Advanced instance "PLC_Samples_1" alive (an instance dies with the process that registered it).
# Stop it by creating plc_samples\holder.quit. Separate from AmatrolStation_1, which is not touched.
Add-Type -Path 'C:\Program Files\Siemens\Automation\PLCSIM_V19\resources\bin\wwwroot\assets\lib\runtime\Siemens.Simatic.Simulation.Runtime.Api.x64.dll'
$here = $PSScriptRoot
$R = [Siemens.Simatic.Simulation.Runtime.SimulationRuntimeManager]
$name = 'PLC_Samples_1'
try { $i = $R::CreateInterface($name) } catch { $i = $R::RegisterInstance([Siemens.Simatic.Simulation.Runtime.ECPUType]::CPU1500_Unspecified, $name) }
if ($i.OperatingState -eq 'Off') { $i.PowerOn(60000) | Out-Null }
"READY $(Get-Date -f T) state=$($i.OperatingState) cpu=$($i.CPUType) comm=$($R::NetworkMode)" | Out-File "$here\holder.log"
while (-not (Test-Path "$here\holder.quit")) { Start-Sleep 1 }
Remove-Item "$here\holder.quit"
$i.PowerOff(30000) | Out-Null
"QUIT $(Get-Date -f T)" | Out-File "$here\holder.log" -Append
