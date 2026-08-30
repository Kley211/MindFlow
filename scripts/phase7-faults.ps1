$ErrorActionPreference = "Stop"
if (-not $env:MINDFLOW_FAULT_COMMAND) {
    throw "MINDFLOW_FAULT_COMMAND must point to the isolated provider fault-drill command."
}
Invoke-Expression $env:MINDFLOW_FAULT_COMMAND
