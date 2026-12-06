# 环境检查只在系统临时目录安装测试包，不修改执行策略或项目依赖。
# 不枚举环境变量，不读取密钥；外部命令输出在显示前做凭据格式脱敏。
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
$script:CheckResults = [System.Collections.Generic.List[object]]::new()
$script:CheckTempRoot = $null

function Protect-Output {
    param([AllowEmptyString()][string]$Value)
    if ($script:CheckTempRoot) {
        $Value = $Value.Replace($script:CheckTempRoot, '<TEMP>')
    }
    $Value = [regex]::Replace($Value, '(?i)(https?://)[^\s/@]+(?::[^\s/@]*)?@', '$1[REDACTED]@')
    $Value = [regex]::Replace($Value, '(?i)\bBearer\s+\S+', 'Bearer [REDACTED]')
    $Value = [regex]::Replace($Value, '(?i)\b(sk-[a-z0-9_-]{16,}|ghp_[a-z0-9]{16,}|github_pat_[a-z0-9_]{16,})\b', '[REDACTED]')
    $Value = [regex]::Replace($Value, '(?im)((?:api[_-]?key|access[_-]?token|authorization|password)\s*[:=]\s*)[^\r\n]+', '$1[REDACTED]')
    return $Value
}

function Write-Check {
    param([string]$Name, [bool]$Passed, [string]$Detail)
    $label = if ($Passed) { '通过' } else { '失败' }
    $safeDetail = Protect-Output $Detail
    $script:CheckResults.Add([pscustomobject]@{ Name = $Name; Passed = $Passed; Detail = $safeDetail })
    Write-Output "[$label] $Name"
    Write-Output $safeDetail
    Write-Output ''
}

# ProcessStartInfo 在 Windows 上需要正确处理空格和反斜杠。
function ConvertTo-NativeArgument {
    param([AllowEmptyString()][string]$Value)
    $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Invoke-Native {
    param(
        [string]$Executable,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [int]$TimeoutSeconds = 60
    )
    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $argumentText = ($Arguments | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' '
    if ([System.IO.Path]::GetExtension($Executable) -in @('.cmd', '.bat')) {
        $startInfo.FileName = @(Get-Command cmd.exe -CommandType Application -ErrorAction Stop)[0].Source
        $startInfo.Arguments = '/d /s /c ""' + $Executable + '" ' + $argumentText + '"'
    } else {
        $startInfo.FileName = $Executable
        $startInfo.Arguments = $argumentText
    }
    if ($WorkingDirectory) { $startInfo.WorkingDirectory = $WorkingDirectory }
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    try {
        [void]$process.Start()
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $timedOut = -not $process.WaitForExit($TimeoutSeconds * 1000)
        if ($timedOut) {
            # 终止子进程树，避免 npm/pip 留在后台继续写临时文件。
            if ($PSVersionTable.PSEdition -eq 'Core') {
                $process.Kill($true)
            } else {
                $killExecutable = @(Get-Command taskkill.exe -CommandType Application -ErrorAction Stop)[0].Source
                & $killExecutable /PID $process.Id /T /F 2>&1 | Out-Null
            }
            [void]$process.WaitForExit(5000)
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult().TrimEnd()
        $stderr = $stderrTask.GetAwaiter().GetResult().TrimEnd()
        $details = [System.Collections.Generic.List[string]]::new()
        $details.Add('exit_code=' + $process.ExitCode)
        if ($stdout) { $details.Add('stdout:'); $details.Add($stdout) }
        if ($stderr) { $details.Add('stderr:'); $details.Add($stderr) }
        if ($timedOut) { $details.Add("达到 ${TimeoutSeconds} 秒上限，已终止进程树。") }
        if (-not $stdout -and -not $stderr) { $details.Add('(无标准输出或错误输出)') }
        return [pscustomobject]@{
            Passed = (-not $timedOut -and $process.ExitCode -eq 0)
            Detail = $details -join [Environment]::NewLine
        }
    } finally {
        $process.Dispose()
    }
}

function Find-Executable {
    param([string]$Name)
    # npm.cmd 不受 npm.ps1 的执行策略影响；当前执行策略仍单独如实报告。
    $commandName = if ($Name -eq 'npm') { 'npm.cmd' } else { $Name }
    # 同名程序可能有多个安装位置；按命令搜索顺序只使用第一个。
    return @(Get-Command $commandName -CommandType Application -ErrorAction Stop)[0].Source
}

Write-Output 'EchoTown T1 环境核对'
Write-Output ('检查时间：' + [DateTimeOffset]::Now.ToString('yyyy-MM-dd HH:mm:ss zzz'))
Write-Output ('运行宿主：PowerShell ' + $PSVersionTable.PSVersion + ' (' + $PSVersionTable.PSEdition + ')')
Write-Output '说明：安装测试限系统临时目录；不读取环境变量或密钥；临时路径在输出中记为 <TEMP>。'
Write-Output ''

foreach ($toolName in @('python', 'node', 'npm', 'git')) {
    try {
        $result = Invoke-Native -Executable (Find-Executable $toolName) -Arguments @('--version') -TimeoutSeconds 15
        Write-Check "$toolName --version" $result.Passed $result.Detail
    } catch {
        Write-Check "$toolName --version" $false $_.Exception.Message
    }
}

foreach ($url in @('https://registry.npmjs.org/', 'https://pypi.org/')) {
    try {
        $response = Invoke-WebRequest -Uri $url -Method Get -TimeoutSec 10 -UseBasicParsing -ErrorAction Stop
        $httpStatus = [int]$response.StatusCode
        Write-Check "访问 $url（超时 10 秒）" ($httpStatus -ge 200 -and $httpStatus -lt 300) "HTTP $httpStatus"
    } catch {
        Write-Check "访问 $url（超时 10 秒）" $false $_.Exception.Message
    }
}

$tempParent = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$script:CheckTempRoot = Join-Path $tempParent ('echotown-env-' + [guid]::NewGuid().ToString('N'))
$tempReady = $false
try {
    [void][System.IO.Directory]::CreateDirectory($script:CheckTempRoot)
    $tempReady = $true
    $npmDirectory = Join-Path $script:CheckTempRoot 'npm-test'
    $pipDirectory = Join-Path $script:CheckTempRoot 'pip-target'
    [void][System.IO.Directory]::CreateDirectory($npmDirectory)
    # 缓存、锁文件、配置和安装结果均不进入项目。禁用包安装脚本。
    $userConfig = Join-Path $script:CheckTempRoot 'empty-user.npmrc'
    $globalConfig = Join-Path $script:CheckTempRoot 'empty-global.npmrc'
    [System.IO.File]::WriteAllText($userConfig, '')
    [System.IO.File]::WriteAllText($globalConfig, '')
    try {
        $npmArguments = @(
            'install', 'left-pad@1.3.0', '--prefix', $npmDirectory,
            '--registry=https://registry.npmjs.org/', '--ignore-scripts', '--no-audit', '--no-fund',
            '--no-save', '--package-lock=false', '--fetch-retries=0', '--fetch-timeout=10000',
            '--cache', (Join-Path $script:CheckTempRoot 'npm-cache'),
            '--userconfig', $userConfig, '--globalconfig', $globalConfig
        )
        $result = Invoke-Native -Executable (Find-Executable 'npm') -Arguments $npmArguments -WorkingDirectory $npmDirectory
        $installed = Test-Path -LiteralPath (Join-Path $npmDirectory 'node_modules/left-pad/package.json')
        Write-Check '临时目录 npm install left-pad@1.3.0' ($result.Passed -and $installed) ($result.Detail + "`n安装文件存在=$installed")
    } catch {
        Write-Check '临时目录 npm install left-pad@1.3.0' $false $_.Exception.Message
    }
    try {
        $pipArguments = @(
            '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-cache-dir',
            'install', 'six==1.17.0', '--target', $pipDirectory, '--index-url', 'https://pypi.org/simple',
            '--no-input', '--retries', '0', '--timeout', '10', '--no-compile'
        )
        $result = Invoke-Native -Executable (Find-Executable 'python') -Arguments $pipArguments -WorkingDirectory $script:CheckTempRoot
        $installed = Test-Path -LiteralPath (Join-Path $pipDirectory 'six.py')
        Write-Check '临时目录 python -m pip install six==1.17.0' ($result.Passed -and $installed) ($result.Detail + "`n安装文件存在=$installed")
    } catch {
        Write-Check '临时目录 python -m pip install six==1.17.0' $false $_.Exception.Message
    }
} catch {
    Write-Check '临时安装准备' $false $_.Exception.Message
    if (-not $tempReady) {
        Write-Check '临时目录 npm install left-pad@1.3.0' $false '未执行：系统临时目录创建失败。'
        Write-Check '临时目录 python -m pip install six==1.17.0' $false '未执行：系统临时目录创建失败。'
    }
} finally {
    try {
        # 递归删除前核对绝对路径，只允许本次创建的系统临时子目录。
        $cleanupTarget = [System.IO.Path]::GetFullPath($script:CheckTempRoot)
        $actualParent = [System.IO.Directory]::GetParent($cleanupTarget).FullName
        $expectedParent = $tempParent.TrimEnd([char[]]@('\', '/'))
        if (-not [string]::Equals($actualParent, $expectedParent, [StringComparison]::OrdinalIgnoreCase) -or
            [System.IO.Path]::GetFileName($cleanupTarget) -notmatch '^echotown-env-[0-9a-f]{32}$') {
            throw '临时目录路径校验失败，已拒绝递归删除。'
        }
        if (Test-Path -LiteralPath $cleanupTarget) {
            Remove-Item -LiteralPath $cleanupTarget -Recurse -Force -ErrorAction Stop
        }
        $removed = -not (Test-Path -LiteralPath $cleanupTarget)
        Write-Check '清理本次临时安装目录' $removed "临时目录及 npm 缓存已删除=$removed"
    } catch {
        Write-Check '清理本次临时安装目录' $false $_.Exception.Message
    }
}

try {
    $policy = Get-ExecutionPolicy -ErrorAction Stop
    Write-Check 'Get-ExecutionPolicy' $true ([string]$policy)
} catch {
    Write-Check 'Get-ExecutionPolicy' $false $_.Exception.Message
}

foreach ($port in @(8000, 5173)) {
    try {
        $listeners = @([System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
            Where-Object { $_.Port -eq $port })
        if ($listeners.Count -eq 0) {
            Write-Check "TCP 端口 $port" $true "没有 TCP 监听端点；端口 $port 当前未占用。"
        } else {
            $endpoints = ($listeners | ForEach-Object { $_.ToString() }) -join ', '
            Write-Check "TCP 端口 $port" $false "存在 TCP 监听端点：$endpoints"
        }
    } catch {
        Write-Check "TCP 端口 $port" $false $_.Exception.Message
    }
}

$passedCount = @($script:CheckResults | Where-Object { $_.Passed }).Count
$failedCount = $script:CheckResults.Count - $passedCount
Write-Output '========== 可整段复制的汇总 =========='
Write-Output ('PowerShell ' + $PSVersionTable.PSVersion + ' (' + $PSVersionTable.PSEdition + ')')
foreach ($entry in $script:CheckResults) {
    $label = if ($entry.Passed) { '通过' } else { '失败' }
    Write-Output "[$label] $($entry.Name)"
    if (-not $entry.Passed) { Write-Output $entry.Detail }
}
Write-Output "总计 $($script:CheckResults.Count) 项：通过 $passedCount，失败 $failedCount。"
Write-Output '执行策略一项的“通过”仅指查询成功，不代表任意脚本都获准运行。端口结果仅代表检查时的 TCP 监听状态。'
Write-Output '========== 汇总结束 =========='
if ($failedCount -gt 0) { exit 1 }
exit 0
