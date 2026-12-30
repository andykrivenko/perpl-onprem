# start-ngrok-bridge-fok.ps1 - service wrapper for the public MCP bridge tunnel.
# The tunnel publishes the local bridge (127.0.0.1:8099) as an HTTPS endpoint.
# NGROK_AUTHTOKEN comes from the service environment that module 11 sets with
# nssm (AppEnvironmentExtra): the token is no longer written to the machine-wide
# registry environment (decision of 30.12.2026). The machine environment stays as
# a fallback read for sites installed before that change (laptop_2), where the
# token still lives there. ngrok inherits the variable from this process, so the
# value never has to be passed on a command line. The token is never printed and
# never written to a file.
# The local port comes from PERPL_MCP_PROXY_PORT (default 8099) so the wrapper
# stays portable between sites, the same way bin\start-mcp-bridge.cmd does.
# The traffic policy file is rendered by module 11 from the vault token; without
# it the endpoint would answer without the Bearer check, so its absence stops
# the service with a named code instead of starting an open endpoint.
# No configuration file is used: the field error of the site says ngrok does not
# start from a config file there but does start from the environment variable.

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$ngrok = Join-Path $root 'ngrok\ngrok.exe'
$policy = Join-Path $root 'config\ngrok-policy.yml'

$token = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Process')
if ([string]::IsNullOrWhiteSpace($token)) {
    $token = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')
}
if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Output 'NGROK_AUTHTOKEN_NOT_SET'
    exit 3
}

if (-not (Test-Path -LiteralPath $policy)) {
    Write-Output 'NGROK_BRIDGE_POLICY_ABSENT'
    exit 4
}

$port = [Environment]::GetEnvironmentVariable('PERPL_MCP_PROXY_PORT', 'Process')
if ([string]::IsNullOrWhiteSpace($port)) { $port = '8099' }

& $ngrok http $port --traffic-policy-file $policy --log (Join-Path $root 'logs\ngrok-bridge.log') --log-format logfmt
exit $LASTEXITCODE
