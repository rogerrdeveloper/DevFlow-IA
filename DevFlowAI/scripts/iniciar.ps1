param([switch]$Demo, [switch]$SomentePainel)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')

# Confere a versao do interpretador associado a cada comando.
$Python = $null
foreach ($Command in @('py.exe', 'python.exe')) {
    $Candidate = Get-Command $Command -ErrorAction SilentlyContinue
    if (-not $Candidate) { continue }
    $PythonArgs = @()
    if ($Command -eq 'py.exe') { $PythonArgs += '-3' }
    & $Candidate.Source @PythonArgs -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
    if ($LASTEXITCODE -eq 0) {
        $Python = $Candidate
        break
    }
}
if (-not $Python) {
    throw 'Instale Python 3.11 ou superior e abra um novo terminal.'
}
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}

if (-not $SomentePainel) {
    $N8nAtivo = $false
    try {
        $Health = Invoke-WebRequest -Uri 'http://127.0.0.1:5678/healthz' -UseBasicParsing -TimeoutSec 2
        $N8nAtivo = $Health.StatusCode -eq 200
    } catch {
        $N8nAtivo = $false
    }
    if (-not $N8nAtivo) {
        if (-not (Get-Command n8n.cmd -ErrorAction SilentlyContinue)) {
            throw 'Instale o n8n no CMD com npm install -g n8n@2.48.8. Abra um novo terminal e tente de novo.'
        }
        $env:N8N_LISTEN_ADDRESS = '127.0.0.1'
        $env:N8N_HOST = 'localhost'
        $env:N8N_PORT = '5678'
        $env:WEBHOOK_URL = 'http://localhost:5678/'
        $env:N8N_EDITOR_BASE_URL = 'http://localhost:5678/'
        $env:GENERIC_TIMEZONE = 'America/Sao_Paulo'
        $env:N8N_RUNNERS_ENABLED = 'true'
        $env:EXECUTIONS_DATA_SAVE_ON_SUCCESS = 'none'
        $env:EXECUTIONS_DATA_SAVE_ON_ERROR = 'none'
        $env:EXECUTIONS_DATA_SAVE_ON_PROGRESS = 'false'
        $env:EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS = 'false'
        Start-Process -FilePath $env:ComSpec -ArgumentList '/d', '/k', 'n8n.cmd start'
    }
}

$DevFlowArgs = @('-u', 'app/server.py')
if ($Demo) { $DevFlowArgs += '--demo' }
Write-Host 'n8n: http://localhost:5678'
Write-Host 'Painel: http://localhost:8787'
Write-Host 'Deixe esta janela aberta enquanto usar o painel.'
& $Python.Source @PythonArgs @DevFlowArgs
exit $LASTEXITCODE
