[CmdletBinding()]
param(
    [string]$Target = 'ubuntu@43.157.224.59',
    [string]$IdentityFile = 'D:/vps/.ssh/id_ed25519',
    [string]$AwsProfile = 'default',
    [string]$AwsRegion = 'us-east-1',
    [string]$PolicyName = 'vistra-new-vps-monitor-policy',
    [string]$ThingName = 'vistra-new-vps-monitor',
    [string]$ClientId = 'vistra-security-monitor-new-vps',
    [string]$MetricsSourceId = 'vistra-new-vps'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-Command {
    param([Parameter(Mandatory)][string]$Name)

    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command was not found: $Name"
    }
}

function Invoke-AwsText {
    param([Parameter(Mandatory)][string[]]$Arguments)

    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = @(& aws @Arguments 2>&1)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    if ($exitCode -ne 0) {
        throw "AWS CLI failed: $text"
    }
    return $text
}

function Invoke-AwsJson {
    param([Parameter(Mandatory)][string[]]$Arguments)

    $text = Invoke-AwsText -Arguments ($Arguments + @('--output', 'json'))
    if ([string]::IsNullOrWhiteSpace($text)) {
        return $null
    }
    return $text | ConvertFrom-Json
}

function Invoke-SshText {
    param(
        [Parameter(Mandatory)][string]$Command,
        [switch]$Quiet
    )

    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = @(& ssh @script:SshOptions $script:Target $Command 2>&1)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    if ($exitCode -ne 0) {
        throw "SSH command failed: $text"
    }
    if (-not $Quiet -and -not [string]::IsNullOrWhiteSpace($text)) {
        Write-Host $text
    }
    return $text
}

function Copy-ToVps {
    param([Parameter(Mandatory)][string[]]$Paths)

    $arguments = @($script:ScpOptions) + $Paths + @("${script:Target}:$script:RemoteStage/")
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = @(& scp @arguments 2>&1)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($exitCode -ne 0) {
        $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
        throw "SCP upload failed: $text"
    }
}

function Write-Utf8NoBom {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Content
    )

    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $encoding)
}

function Update-IotPolicy {
    param(
        [Parameter(Mandatory)][object]$Document,
        [Parameter(Mandatory)][string]$DocumentPath
    )

    $policyUri = 'file://' + ($DocumentPath -replace '\\', '/')
    $listed = Invoke-AwsJson -Arguments @(
        'iot', 'list-policies',
        '--profile', $script:AwsProfile,
        '--region', $script:AwsRegion,
        '--page-size', '100'
    )
    $existing = @($listed.policies | Where-Object { $_.policyName -eq $script:PolicyName })
    if ($existing.Count -eq 0) {
        $null = Invoke-AwsJson -Arguments @(
            'iot', 'create-policy',
            '--profile', $script:AwsProfile,
            '--region', $script:AwsRegion,
            '--policy-name', $script:PolicyName,
            '--policy-document', $policyUri
        )
        return
    }

    $current = Invoke-AwsJson -Arguments @(
        'iot', 'get-policy',
        '--profile', $script:AwsProfile,
        '--region', $script:AwsRegion,
        '--policy-name', $script:PolicyName
    )
    $currentDocument = $current.policyDocument
    if ($currentDocument -is [string]) {
        $currentDocument = [Uri]::UnescapeDataString($currentDocument) | ConvertFrom-Json
    }
    $wantedJson = $Document | ConvertTo-Json -Depth 20 -Compress
    $currentJson = $currentDocument | ConvertTo-Json -Depth 20 -Compress
    if ($wantedJson -eq $currentJson) {
        return
    }

    $versions = Invoke-AwsJson -Arguments @(
        'iot', 'list-policy-versions',
        '--profile', $script:AwsProfile,
        '--region', $script:AwsRegion,
        '--policy-name', $script:PolicyName
    )
    $allVersions = @($versions.policyVersions)
    while ($allVersions.Count -ge 5) {
        $oldest = @(
            $allVersions |
                Where-Object { -not $_.isDefaultVersion } |
                Sort-Object createDate
        )[0]
        if ($null -eq $oldest) {
            throw "Could not rotate AWS IoT policy versions for $script:PolicyName"
        }
        $null = Invoke-AwsText -Arguments @(
            'iot', 'delete-policy-version',
            '--profile', $script:AwsProfile,
            '--region', $script:AwsRegion,
            '--policy-name', $script:PolicyName,
            '--policy-version-id', [string]$oldest.versionId
        )
        $allVersions = @($allVersions | Where-Object { $_.versionId -ne $oldest.versionId })
    }
    $null = Invoke-AwsJson -Arguments @(
        'iot', 'create-policy-version',
        '--profile', $script:AwsProfile,
        '--region', $script:AwsRegion,
        '--policy-name', $script:PolicyName,
        '--policy-document', $policyUri,
        '--set-as-default'
    )
}

foreach ($command in @('ssh', 'scp', 'tar', 'aws')) {
    Assert-Command -Name $command
}
if ($Target -notmatch '^[A-Za-z_][A-Za-z0-9_-]*@[A-Za-z0-9.-]+$') {
    throw 'Target must use the form user@host.'
}
foreach ($value in @($PolicyName, $ThingName, $ClientId, $MetricsSourceId)) {
    if ($value -notmatch '^[A-Za-z0-9:_-]{1,96}$') {
        throw "Unsupported AWS/monitor identifier: $value"
    }
}
if ($AwsRegion -notmatch '^[a-z]{2}(?:-gov)?-[a-z]+-[0-9]$') {
    throw "Unsupported AWS region: $AwsRegion"
}

$IdentityFile = (Resolve-Path -LiteralPath $IdentityFile).Path
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$monitorRoot = Join-Path $repoRoot 'vps-monitor'
if (-not (Test-Path (Join-Path $monitorRoot 'install.sh') -PathType Leaf)) {
    throw "VPS monitor source was not found under $monitorRoot"
}

$script:Target = $Target
$script:AwsProfile = $AwsProfile
$script:AwsRegion = $AwsRegion
$script:PolicyName = $PolicyName
$script:RemoteStage = "/tmp/vistra-monitor-$([Guid]::NewGuid().ToString('N'))"
$script:SshOptions = @(
    '-i', $IdentityFile,
    '-o', 'BatchMode=yes',
    '-o', 'IdentitiesOnly=yes',
    '-o', 'ConnectTimeout=15',
    '-o', 'StrictHostKeyChecking=yes'
)
$script:ScpOptions = @(
    '-i', $IdentityFile,
    '-o', 'BatchMode=yes',
    '-o', 'IdentitiesOnly=yes',
    '-o', 'ConnectTimeout=15',
    '-o', 'StrictHostKeyChecking=yes'
)

$tempRoot = Join-Path $env:TEMP "vistra-monitor-$([Guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory -Path $tempRoot
$remoteStageCreated = $false
$certificateCreated = $false
$certificateArn = $null
$certificateId = $null

try {
    Write-Host 'Checking the VPS and AWS identity...'
    $null = Invoke-SshText -Command 'sudo -n true && test "$(uname -s)" = Linux' -Quiet
    $identity = Invoke-AwsJson -Arguments @(
        'sts', 'get-caller-identity',
        '--profile', $AwsProfile,
        '--region', $AwsRegion
    )
    $accountId = [string]$identity.Account
    if ($accountId -notmatch '^[0-9]{12}$') {
        throw 'AWS CLI returned an invalid account ID.'
    }
    $endpointResult = Invoke-AwsJson -Arguments @(
        'iot', 'describe-endpoint',
        '--profile', $AwsProfile,
        '--region', $AwsRegion,
        '--endpoint-type', 'iot:Data-ATS'
    )
    $iotEndpoint = [string]$endpointResult.endpointAddress

    $policyDocument = [ordered]@{
        Version = '2012-10-17'
        Statement = @(
            [ordered]@{
                Effect = 'Allow'
                Action = 'iot:Connect'
                Resource = @(
                    "arn:aws:iot:${AwsRegion}:${accountId}:client/${ClientId}",
                    "arn:aws:iot:${AwsRegion}:${accountId}:client/${ClientId}-publish-*"
                )
            },
            [ordered]@{
                Effect = 'Allow'
                Action = @('iot:Publish', 'iot:RetainPublish')
                Resource = @(
                    "arn:aws:iot:${AwsRegion}:${accountId}:topic/monitoring/esp8266/command",
                    "arn:aws:iot:${AwsRegion}:${accountId}:topic/monitoring/security/alert",
                    "arn:aws:iot:${AwsRegion}:${accountId}:topic/monitoring/vps/metrics",
                    "arn:aws:iot:${AwsRegion}:${accountId}:topic/monitoring/mikrotik/metrics"
                )
            },
            [ordered]@{
                Effect = 'Allow'
                Action = 'iot:Subscribe'
                Resource = "arn:aws:iot:${AwsRegion}:${accountId}:topicfilter/monitoring/security/control"
            },
            [ordered]@{
                Effect = 'Allow'
                Action = 'iot:Receive'
                Resource = "arn:aws:iot:${AwsRegion}:${accountId}:topic/monitoring/security/control"
            }
        )
    }
    $policyPath = Join-Path $tempRoot 'iot-policy.json'
    Write-Utf8NoBom -Path $policyPath -Content ($policyDocument | ConvertTo-Json -Depth 20)
    Update-IotPolicy -Document $policyDocument -DocumentPath $policyPath

    $things = Invoke-AwsJson -Arguments @(
        'iot', 'list-things',
        '--profile', $AwsProfile,
        '--region', $AwsRegion,
        '--page-size', '100'
    )
    if (@($things.things | Where-Object { $_.thingName -eq $ThingName }).Count -eq 0) {
        $null = Invoke-AwsJson -Arguments @(
            'iot', 'create-thing',
            '--profile', $AwsProfile,
            '--region', $AwsRegion,
            '--thing-name', $ThingName
        )
    }

    $certificateProbe = Invoke-SshText -Quiet -Command @'
if sudo test -s /etc/vistra-security-monitor/certificate-arn \
  && sudo test -s /etc/vistra-security-monitor/certs/device-certificate.pem \
  && sudo test -s /etc/vistra-security-monitor/certs/private-key.pem \
  && sudo test -s /etc/vistra-security-monitor/certs/AmazonRootCA1.pem; then
  sudo cat /etc/vistra-security-monitor/certificate-arn
else
  echo __MISSING__
fi
'@
    if ($certificateProbe.Trim() -ne '__MISSING__') {
        $certificateArn = $certificateProbe.Trim()
        if ($certificateArn -notmatch '^arn:aws:iot:[a-z0-9-]+:[0-9]{12}:cert/([a-f0-9]+)$') {
            throw 'The VPS has invalid AWS IoT certificate metadata.'
        }
        $certificateId = $Matches[1]
        $describedCertificate = Invoke-AwsJson -Arguments @(
            'iot', 'describe-certificate',
            '--profile', $AwsProfile,
            '--region', $AwsRegion,
            '--certificate-id', $certificateId
        )
        if ($describedCertificate.certificateDescription.status -ne 'ACTIVE') {
            throw "The existing VPS certificate is not active: $certificateId"
        }
    }
    else {
        Write-Host 'Creating a dedicated AWS IoT certificate for the new VPS...'
        $created = Invoke-AwsJson -Arguments @(
            'iot', 'create-keys-and-certificate',
            '--profile', $AwsProfile,
            '--region', $AwsRegion,
            '--set-as-active'
        )
        $certificateCreated = $true
        $certificateArn = [string]$created.certificateArn
        $certificateId = [string]$created.certificateId
        Write-Utf8NoBom -Path (Join-Path $tempRoot 'device-certificate.pem') -Content ($created.certificatePem.Trim() + "`n")
        Write-Utf8NoBom -Path (Join-Path $tempRoot 'private-key.pem') -Content ($created.keyPair.PrivateKey.Trim() + "`n")
        Write-Utf8NoBom -Path (Join-Path $tempRoot 'certificate-arn') -Content ($certificateArn + "`n")
        Write-Utf8NoBom -Path (Join-Path $tempRoot 'certificate-id') -Content ($certificateId + "`n")

        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing `
            -Uri 'https://www.amazontrust.com/repository/AmazonRootCA1.pem' `
            -OutFile (Join-Path $tempRoot 'AmazonRootCA1.pem')
        $rootCa = Get-Content (Join-Path $tempRoot 'AmazonRootCA1.pem') -Raw
        if ($rootCa -notmatch 'BEGIN CERTIFICATE') {
            throw 'The downloaded Amazon Root CA is invalid.'
        }
    }

    $null = Invoke-AwsText -Arguments @(
        'iot', 'attach-policy',
        '--profile', $AwsProfile,
        '--region', $AwsRegion,
        '--policy-name', $PolicyName,
        '--target', $certificateArn
    )
    $null = Invoke-AwsText -Arguments @(
        'iot', 'attach-thing-principal',
        '--profile', $AwsProfile,
        '--region', $AwsRegion,
        '--thing-name', $ThingName,
        '--principal', $certificateArn
    )

    $hasNginx = (Invoke-SshText -Quiet -Command 'if command -v nginx >/dev/null 2>&1; then echo yes; else echo no; fi').Trim() -eq 'yes'
    $config = Get-Content (Join-Path $monitorRoot 'config.example.json') -Raw | ConvertFrom-Json
    $config.metrics_source_id = $MetricsSourceId
    $config.collector_id = $MetricsSourceId
    if (-not $hasNginx) {
        $config.sources = @($config.sources | Where-Object { $_.id -ne 'nginx-access' })
        $config.rules = @($config.rules | Where-Object { @($_.sources) -notcontains 'nginx-access' })
        foreach ($detectionRule in @($config.detection_rules)) {
            if ($detectionRule.id -eq 'sensitive-web-path-scan') {
                $detectionRule.enabled = $false
            }
        }
    }
    $configPath = Join-Path $tempRoot 'config.json'
    Write-Utf8NoBom -Path $configPath -Content ($config | ConvertTo-Json -Depth 20)

    $environment = @"
AWS_DEFAULT_REGION=$AwsRegion
AWS_IOT_ENDPOINT=$iotEndpoint
AWS_IOT_COMMAND_TOPIC=monitoring/esp8266/command
AWS_IOT_ALERT_TOPIC=monitoring/security/alert
AWS_IOT_CONTROL_TOPIC=monitoring/security/control
AWS_IOT_METRICS_TOPIC=monitoring/vps/metrics
AWS_IOT_MIKROTIK_METRICS_TOPIC=monitoring/mikrotik/metrics
AWS_IOT_MONITOR_CLIENT_ID=$ClientId
AWS_IOT_MQTT_AUTH=mtls
AWS_IOT_CERT_PATH=/etc/vistra-security-monitor/certs/device-certificate.pem
AWS_IOT_PRIVATE_KEY_PATH=/etc/vistra-security-monitor/certs/private-key.pem
AWS_IOT_ROOT_CA_PATH=/etc/vistra-security-monitor/certs/AmazonRootCA1.pem
VISTRA_METRICS_SOURCE_ID=$MetricsSourceId
VISTRA_COLLECTOR_ID=$MetricsSourceId
VISTRA_MONITOR_DRY_RUN=false
LOG_LEVEL=INFO
"@ -replace "`r`n", "`n"
    $environmentPath = Join-Path $tempRoot 'environment'
    Write-Utf8NoBom -Path $environmentPath -Content $environment

    $archivePath = Join-Path $tempRoot 'vps-monitor.tar.gz'
    $tarArguments = @(
        '-czf', $archivePath,
        '--exclude=*/__pycache__',
        '--exclude=*.pyc',
        '--exclude=vps-monitor/.venv',
        '-C', $repoRoot,
        'vps-monitor'
    )
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $tarOutput = @(& tar @tarArguments 2>&1)
        $tarExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($tarExitCode -ne 0) {
        throw "Could not package the VPS monitor: $($tarOutput -join "`n")"
    }

    $remoteInstaller = @'
#!/usr/bin/env bash
set -euo pipefail

STAGE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cleanup() {
  find "${STAGE}" -xdev -depth -delete 2>/dev/null || true
}
trap cleanup EXIT

sudo -n true
if grep -q 'mirrors\.tencentyun\.com' /etc/apt/sources.list.d/ubuntu.sources \
  && ! getent ahostsv4 mirrors.tencentyun.com >/dev/null 2>&1; then
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  sudo cp -a /etc/apt/sources.list.d/ubuntu.sources \
    "/etc/apt/sources.list.d/ubuntu.sources.before-vistra-${stamp}"
  sudo python3 - /etc/apt/sources.list.d/ubuntu.sources <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
mirror = "URIs: http://mirrors.tencentyun.com/ubuntu/"
if text.count(mirror) != 2:
    raise SystemExit("unexpected Tencent Ubuntu source layout")
text = text.replace(mirror, "URIs: https://archive.ubuntu.com/ubuntu/", 1)
text = text.replace(mirror, "URIs: https://security.ubuntu.com/ubuntu/", 1)
path.write_text(text, encoding="utf-8")
PY
fi
sudo apt-get update -qq
sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  python3-venv ca-certificates iproute2 openssh-client

mkdir -p "${STAGE}/source"
tar -xzf "${STAGE}/vps-monitor.tar.gz" -C "${STAGE}/source"
sudo env \
  VISTRA_CONFIG_SOURCE="${STAGE}/config.json" \
  VISTRA_ENVIRONMENT_SOURCE="${STAGE}/environment" \
  bash "${STAGE}/source/vps-monitor/install.sh" --no-start

sudo install -d -m 0750 -o root -g vistra-monitor \
  /etc/vistra-security-monitor/certs
if [[ -f "${STAGE}/device-certificate.pem" ]]; then
  sudo install -m 0644 -o root -g vistra-monitor \
    "${STAGE}/device-certificate.pem" \
    /etc/vistra-security-monitor/certs/device-certificate.pem
  sudo install -m 0640 -o root -g vistra-monitor \
    "${STAGE}/private-key.pem" \
    /etc/vistra-security-monitor/certs/private-key.pem
  sudo install -m 0644 -o root -g vistra-monitor \
    "${STAGE}/AmazonRootCA1.pem" \
    /etc/vistra-security-monitor/certs/AmazonRootCA1.pem
  sudo install -m 0640 -o root -g vistra-monitor \
    "${STAGE}/certificate-arn" /etc/vistra-security-monitor/certificate-arn
  sudo install -m 0640 -o root -g vistra-monitor \
    "${STAGE}/certificate-id" /etc/vistra-security-monitor/certificate-id
fi
sudo install -m 0640 -o root -g vistra-monitor \
  "${STAGE}/environment" /etc/vistra-security-monitor/environment

env PYTHONPATH="${STAGE}/source/vps-monitor" \
  /opt/vistra-security-monitor/venv/bin/python -m unittest \
  discover -s "${STAGE}/source/vps-monitor/tests" -v
sudo -u vistra-monitor bash -c '
  set -a
  source /etc/vistra-security-monitor/environment
  set +a
  exec env PYTHONPATH=/opt/vistra-security-monitor \
    /opt/vistra-security-monitor/venv/bin/python -m security_monitor \
    --config /etc/vistra-security-monitor/config.json --check-config
'

sudo systemctl daemon-reload
sudo systemctl enable --now vistra-security-monitor.service
sudo systemctl enable --now vistra-vps-metrics.timer vistra-cache-cleanup.timer

metrics_ok=false
for delay in 0 2 5; do
  if (( delay > 0 )); then sleep "${delay}"; fi
  if sudo systemctl start vistra-vps-metrics.service; then
    metrics_ok=true
    break
  fi
done
if [[ ${metrics_ok} != true ]]; then
  sudo journalctl -u vistra-vps-metrics.service -n 30 --no-pager
  exit 1
fi

sudo -u vistra-monitor touch /var/cache/vistra-security-monitor/.provision-test
sudo systemctl start vistra-cache-cleanup.service
sudo test ! -e /var/cache/vistra-security-monitor/.provision-test

sudo systemctl is-active --quiet vistra-security-monitor.service
sudo systemctl is-active --quiet vistra-vps-metrics.timer
sudo systemctl is-active --quiet vistra-cache-cleanup.timer
sudo systemctl list-timers 'vistra-*' --no-pager
sudo journalctl -u vistra-vps-metrics.service -n 10 --no-pager
'@
    $remoteInstallerPath = Join-Path $tempRoot 'remote-install.sh'
    Write-Utf8NoBom -Path $remoteInstallerPath -Content (($remoteInstaller -replace "`r`n", "`n") + "`n")

    $null = Invoke-SshText -Command "umask 077; install -d -m 700 '$script:RemoteStage'" -Quiet
    $remoteStageCreated = $true
    $uploadPaths = @(
        $archivePath,
        $configPath,
        $environmentPath,
        $remoteInstallerPath
    )
    if ($certificateCreated) {
        $uploadPaths += @(
            (Join-Path $tempRoot 'device-certificate.pem'),
            (Join-Path $tempRoot 'private-key.pem'),
            (Join-Path $tempRoot 'AmazonRootCA1.pem'),
            (Join-Path $tempRoot 'certificate-arn'),
            (Join-Path $tempRoot 'certificate-id')
        )
    }
    Copy-ToVps -Paths $uploadPaths

    Write-Host 'Installing and validating the monitor on the new VPS...'
    $null = Invoke-SshText -Command "bash '$script:RemoteStage/remote-install.sh' 2>&1"
    $remoteStageCreated = $false

    $retained = Invoke-AwsJson -Arguments @(
        'iot-data', 'get-retained-message',
        '--profile', $AwsProfile,
        '--region', $AwsRegion,
        '--endpoint-url', "https://$iotEndpoint",
        '--topic', 'monitoring/vps/metrics'
    )
    $payloadBytes = [Convert]::FromBase64String([string]$retained.payload)
    $payload = [Text.Encoding]::UTF8.GetString($payloadBytes) | ConvertFrom-Json
    if ($payload.source_id -ne $MetricsSourceId) {
        throw 'AWS IoT did not retain the metric snapshot from the new VPS.'
    }

    Write-Host "Provisioning complete. AWS IoT retained source: $($payload.source_id)"
    Write-Host "Certificate: $certificateId"
    Write-Host "Policy: $PolicyName"
}
finally {
    if ($remoteStageCreated) {
        try {
            $null = Invoke-SshText -Quiet -Command "if test -d '$script:RemoteStage'; then find '$script:RemoteStage' -xdev -depth -delete; fi"
        }
        catch {
            Write-Warning "Could not remove remote staging directory: $($_.Exception.Message)"
        }
    }
    if ($certificateCreated -and -not [string]::IsNullOrWhiteSpace($certificateArn)) {
        $rollbackCertificate = $false
        try {
            $installedArn = (Invoke-SshText -Quiet -Command 'sudo cat /etc/vistra-security-monitor/certificate-arn 2>/dev/null || true').Trim()
            $rollbackCertificate = $installedArn -ne $certificateArn
        }
        catch {
            Write-Warning 'Could not verify whether the new certificate reached the VPS; leaving it active.'
        }
        if ($rollbackCertificate) {
            try {
                $null = Invoke-AwsText -Arguments @(
                    'iot', 'detach-policy',
                    '--profile', $AwsProfile,
                    '--region', $AwsRegion,
                    '--policy-name', $PolicyName,
                    '--target', $certificateArn
                )
                $null = Invoke-AwsText -Arguments @(
                    'iot', 'detach-thing-principal',
                    '--profile', $AwsProfile,
                    '--region', $AwsRegion,
                    '--thing-name', $ThingName,
                    '--principal', $certificateArn
                )
                $null = Invoke-AwsText -Arguments @(
                    'iot', 'update-certificate',
                    '--profile', $AwsProfile,
                    '--region', $AwsRegion,
                    '--certificate-id', $certificateId,
                    '--new-status', 'INACTIVE'
                )
                $null = Invoke-AwsText -Arguments @(
                    'iot', 'delete-certificate',
                    '--profile', $AwsProfile,
                    '--region', $AwsRegion,
                    '--certificate-id', $certificateId
                )
                Write-Warning "Rolled back unused AWS IoT certificate $certificateId."
            }
            catch {
                Write-Warning "Could not roll back unused AWS IoT certificate: $($_.Exception.Message)"
            }
        }
    }
    if (Test-Path -LiteralPath $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force
    }
}
