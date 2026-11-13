[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Target,

    [string]$IdentityFile = (Join-Path $HOME '.ssh\id_ed25519'),

    [ValidateRange(1, 20)]
    [int]$Attempts = 7,

    [string]$TestUser = "vistra-alert-test-$([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())"
)

$ErrorActionPreference = 'Stop'

if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
    throw 'OpenSSH Client (ssh) tidak ditemukan.'
}

if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) {
    throw "Kunci uji tidak ditemukan: $IdentityFile"
}

if ($TestUser -notmatch '^vistra-alert-test-[A-Za-z0-9-]+$') {
    throw 'Nama akun uji harus diawali vistra-alert-test-.'
}

Write-Warning 'Jalankan hanya pada VPS milik sendiri. Fail2ban yang aktif dapat memblokir IP penguji.'
Write-Host "Menjalankan $Attempts percobaan SSH gagal ke $Target sebagai $TestUser..."

$sshOptions = @(
    '-i', $IdentityFile,
    '-o', 'BatchMode=yes',
    '-o', 'IdentitiesOnly=yes',
    '-o', 'PreferredAuthentications=publickey',
    '-o', 'PasswordAuthentication=no',
    '-o', 'KbdInteractiveAuthentication=no',
    '-o', 'ConnectTimeout=8',
    '-o', 'ConnectionAttempts=1',
    '-o', 'LogLevel=ERROR'
)

$results = for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
    $output = & ssh @sshOptions "$TestUser@$Target" exit 2>&1
    $exitCode = $LASTEXITCODE

    if ($exitCode -eq 0) {
        throw "Percobaan $attempt berhasil secara tak terduga; pengujian dihentikan."
    }

    [pscustomobject]@{
        Attempt  = $attempt
        ExitCode = $exitCode
        Result   = ($output -join ' ')
    }
}

$results | Format-Table -AutoSize
Write-Host "Selesai: $Attempts percobaan ditolak. Periksa dashboard atau journal security monitor."
