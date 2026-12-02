param(
    [string]$Url = 'http://127.0.0.1:1234',
    [string]$Modelo = '',
    [string]$Token = '',
    [int]$Timeout = 120
)
$ErrorActionPreference = 'Stop'
$Base = $Url.TrimEnd('/') -replace '/v1$', ''
$Headers = @{}
if ($Token) { $Headers['Authorization'] = "Bearer $Token" }
$Lista = Invoke-RestMethod "$Base/v1/models" -Headers $Headers -TimeoutSec $Timeout
if (-not $Modelo) {
    $Qwen = @($Lista.data | Where-Object { $_.id -match 'qwen' -and $_.id -notmatch 'embed|rerank' })
    if ($Qwen.Count -ne 1) {
        $Lista.data | Select-Object -ExpandProperty id
        throw 'Informe o ID exato com -Modelo. A selecao automatica exige um unico Qwen.'
    }
    $Modelo = $Qwen[0].id
}
$Body = @{
    model = $Modelo
    temperature = 0
    max_tokens = 120
    stream = $false
    messages = @(@{ role = 'user'; content = 'Responda com ok verdadeiro no formato JSON solicitado.' })
    response_format = @{
        type = 'json_schema'
        json_schema = @{
            name = 'devflow_preflight'
            strict = $true
            schema = @{
                type = 'object'
                properties = @{ ok = @{ type = 'boolean' } }
                required = @('ok')
                additionalProperties = $false
            }
        }
    }
} | ConvertTo-Json -Depth 12 -Compress
$Result = Invoke-RestMethod "$Base/v1/chat/completions" -Method Post -ContentType 'application/json' -Headers $Headers -Body $Body -TimeoutSec $Timeout
$Content = $Result.choices[0].message.content | ConvertFrom-Json
if ($Result.choices[0].finish_reason -ne 'stop' -or $Content.ok -ne $true) {
    throw 'O modelo nao devolveu o JSON estruturado esperado.'
}
Write-Output "OK - modelo $Modelo respondeu no contrato JSON."
