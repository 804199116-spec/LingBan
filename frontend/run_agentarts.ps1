param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$frontendDir = Join-Path $repoRoot "frontend"

if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到项目虚拟环境：$python。请先在仓库根目录创建 .venv 并安装 PySide6。"
}

# Clear stale AgentArts settings before running tests.
Get-ChildItem Env: | Where-Object { $_.Name -like "AGENTARTS_*" } | ForEach-Object {
    Remove-Item ("Env:" + $_.Name) -ErrorAction SilentlyContinue
}

if ($SkipTests) {
    Write-Host "已按要求跳过本地回归测试（仅用于演示启动）；GitHub Actions 仍会执行完整测试。" -ForegroundColor Yellow
}
else {
    # Run the frontend regression suite before opening the live application.
    $env:QT_QPA_PLATFORM = "offscreen"
    $testExit = 1
    Push-Location $frontendDir
    try {
        & $python -m unittest discover -s tests -v
        $testExit = $LASTEXITCODE
    }
    finally {
        Pop-Location
        Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    }
    if ($testExit -ne 0) {
        throw "前端回归测试未通过，已停止启动。请先处理测试错误。"
    }
}

# Use the verified LingBan Runtime contract; identity travels in the gateway header.
$env:AGENTARTS_API_URL = "https://defaultgw-mm4ggzbumf.cn-southwest-2.huaweicloud-agentarts.com/runtimes/agent-arts-7c6148a04be54e038c3e096d7b2e662e/invocations"
$env:AGENTARTS_REQUEST_TEMPLATE_JSON = '{"query":"{message}"}'
$env:AGENTARTS_AUTH_HEADER = "Authorization"
$env:AGENTARTS_AUTH_SCHEME = "Bearer"
$env:AGENTARTS_USER_ID = "u_demo_001"
$env:AGENTARTS_TIMEOUT_SECONDS = "120"
$env:AGENTARTS_SESSION_ID = [guid]::NewGuid().ToString()

$secureKey = Read-Host "请输入 AgentArts API Key（输入内容不会显示）" -AsSecureString
$apiKey = [System.Net.NetworkCredential]::new("", $secureKey).Password
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    throw "API Key 不能为空，已取消启动。"
}
$env:AGENTARTS_API_KEY = $apiKey

Write-Host ""
Write-Host "AgentArts Runtime 配置已加载：" -ForegroundColor Green
Write-Host "  User ID: u_demo_001"
Write-Host "  Runtime ID: agent-arts-7c6148a04be54e038c3e096d7b2e662e"
Write-Host '  Request body: {"query":"{message}"}'
Write-Host "  API Key: 已安全载入（不显示）"
Write-Host "正在启动灵伴桌面端……"

try {
    Set-Location $repoRoot
    & $python -m frontend.main
}
finally {
    Get-ChildItem Env: | Where-Object { $_.Name -like "AGENTARTS_*" } | ForEach-Object {
        Remove-Item ("Env:" + $_.Name) -ErrorAction SilentlyContinue
    }
}
