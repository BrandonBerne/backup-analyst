<#
 WDGreen_AlertCheck.ps1
 Uses gmail_cred.xml to send email alerts about:

   - Cold storage (WD Green mirror) from backup_*.log
   - Hot storage (970 EVO AOMEI images) from D:\AOMEI_Backups\System Backup(2)

 Sends email when combined status is WARN/FAIL by default.
 Also writes wd_status.js for the HTML dashboard's "Last Known Backup Status".
#>

# ---------- CONFIG ----------
$LogDir  = "C:\Scripts\WDGreen_Backup_Scripts\Logs"
$HotDir  = "D:\AOMEI_Backups\System Backup(2)"
$HotBase = "System Backup(2).adi"

$MaxAgeOK   = 8   # days; > this = WARN
$MaxAgeFail = 30  # days; > this = FAIL

# Encrypted Gmail credential (create locally with Get-Credential | Export-Clixml)
$CredFile = "C:\Scripts\WDGreen_Backup_Scripts\gmail_cred.xml"

# SMTP settings for Gmail
$SmtpServer = "smtp.gmail.com"
$SmtpPort   = 587
$UseSsl     = $true

# If true, email even when everything is OK
$AlwaysEmail = $false
# ---------------------------------

function Get-WDGreenHealth {
    param(
        [string]$LogPath,
        [int]$MaxAgeOKDays
    )

    if (-not (Test-Path $LogPath)) {
        return [pscustomobject]@{
            Status  = "ERROR"
            RunDate = $null
            AgeDays = $null
            Message = "Log directory not found:`r`n$LogPath"
        }
    }

    $logs = Get-ChildItem -Path $LogPath -Filter "backup_*.log" -File |
            Sort-Object LastWriteTime -Descending

    if (-not $logs) {
        return [pscustomobject]@{
            Status  = "ERROR"
            RunDate = $null
            AgeDays = $null
            Message = "No backup_*.log files found in:`r`n$LogPath"
        }
    }

    $latest   = $logs[0]
    $logPath  = $latest.FullName
    $content  = Get-Content $logPath

    $runLine = $content | Where-Object { $_ -like "  Run date:*" } | Select-Object -First 1
    if ($runLine) {
        $runDateStr = $runLine -replace "^\s*Run date:\s*", ""
        try { $runDate = [datetime]::Parse($runDateStr) }
        catch { $runDate = $latest.LastWriteTime }
    } else {
        $runDate = $latest.LastWriteTime
    }

    $statusLine = ($content | Where-Object { $_.TrimStart() -like "STATUS:*" } | Select-Object -First 1) ; if ($statusLine) { $statusLine = $statusLine.TrimStart() }
    if (-not $statusLine) {
        $statusLine = "STATUS: UNKNOWN (no STATUS line found)"
    }

    $age     = (Get-Date) - $runDate
    $ageDays = [int][math]::Floor($age.TotalDays)

    $status = "UNKNOWN"
    if     ($statusLine -like "STATUS: SUCCESS*") { $status = "OK" }
    elseif ($statusLine -like "STATUS: FAILURE*") { $status = "FAIL" }

    if ($status -eq "OK" -and $ageDays -gt $MaxAgeOKDays) {
        $status = "WARN"
    }

    $msg = @()
    $msg += "Latest log: $logPath"
    $msg += "Run date : $runDate"
    $msg += "Age      : $ageDays day(s) ago"
    $msg += $statusLine

    [pscustomobject]@{
        Status  = $status
        RunDate = $runDate
        AgeDays = $ageDays
        Message = ($msg -join "`r`n")
    }
}

function Get-HotStorageHealth {
    param(
        [string]$BackupDir,
        [string]$FullName,
        [int]$MaxAgeOKDays,
        [int]$MaxAgeFailDays
    )

    if (-not (Test-Path $BackupDir)) {
        return [pscustomobject]@{
            Status     = "ERROR"
            AgeDays    = $null
            LatestName = $null
            Message    = "AOMEI backup folder not found:`r`n$BackupDir"
        }
    }

    $adiFiles = Get-ChildItem -Path $BackupDir -Filter "*.adi" -File |
                Sort-Object LastWriteTime

    if (-not $adiFiles) {
        return [pscustomobject]@{
            Status     = "ERROR"
            AgeDays    = $null
            LatestName = $null
            Message    = "No .adi backup files found in:`r`n$BackupDir"
        }
    }

    $full         = $adiFiles | Where-Object { $_.Name -eq $FullName } | Select-Object -First 1
    $incrementals = $adiFiles | Where-Object { $_.Name -like "System Backup(2)*.adi" -and $_.Name -ne $FullName }

    $latestFile = $adiFiles[-1]
    $age        = (Get-Date) - $latestFile.LastWriteTime
    $ageDays    = [int][math]::Floor($age.TotalDays)

    $msg = @()
    $msg += "Folder : $BackupDir"
    $msg += "Total .adi files: $($adiFiles.Count)"
    $msg += ""

    if ($full) {
        $msg += "Full image : $($full.Name)"
        $msg += ("  Size      : {0:N1} GB" -f ($full.Length / 1GB))
        $msg += "  Date      : $($full.LastWriteTime)"
    } else {
        $msg += "Full image : MISSING (expected: $FullName)"
    }

    if ($incrementals) {
        $msg += ""
        $msg += "Incrementals ($($incrementals.Count)):"
        foreach ($inc in $incrementals) {
            $msg += ("  {0} | {1:N1} GB | {2}" -f $inc.Name, ($inc.Length / 1GB), $inc.LastWriteTime)
        }
    } else {
        $msg += ""
        $msg += "Incrementals : none found (only full image present)"
    }

    $msg += ""
    $msg += "Newest file: $($latestFile.Name)"
    $msg += "  Date     : $($latestFile.LastWriteTime)"
    $msg += "  Age      : $ageDays day(s) ago"

    $status = "OK"

    if (-not $full) {
        $status = "FAIL"
        $msg += ""
        $msg += "STATUS: FAILURE - Full backup image missing."
    }
    elseif ($ageDays -gt $MaxAgeFailDays) {
        $status = "FAIL"
        $msg += ""
        $msg += "STATUS: FAILURE - Last AOMEI backup is older than $MaxAgeFailDays days."
    }
    elseif ($ageDays -gt $MaxAgeOKDays) {
        $status = "WARN"
        $msg += ""
        $msg += "STATUS: WARNING - Last AOMEI backup is older than $MaxAgeOKDays days."
    }
    else {
        $msg += ""
        $msg += "STATUS: SUCCESS - AOMEI backup chain looks healthy."
    }

    [pscustomobject]@{
        Status     = $status
        AgeDays    = $ageDays
        LatestName = $latestFile.Name
        Message    = ($msg -join "`r`n")
    }
}

function Get-CombinedStatus {
    param(
        [string]$ColdStatus,
        [string]$HotStatus
    )

    $cold = $ColdStatus.ToUpperInvariant()
    $hot  = $HotStatus.ToUpperInvariant()

    if ($cold -in @("FAIL","ERROR") -or $hot -in @("FAIL","ERROR")) { return "FAIL" }
    if ($cold -eq "OK" -and $hot -eq "OK") { return "OK" }
    return "WARN"
}

function Send-AlertMail {
    param(
        [System.Management.Automation.PSCredential]$Credential,
        [string]$Subject,
        [string]$Body
    )

    $from = $Credential.UserName
    $to   = $Credential.UserName

    Send-MailMessage `
        -SmtpServer $SmtpServer `
        -Port $SmtpPort `
        -UseSsl:$UseSsl `
        -Credential $Credential `
        -From $from `
        -To $to `
        -Subject $Subject `
        -Body $Body `
        -BodyAsHtml:$false
}

# ---------- MAIN ----------
if (-not (Test-Path $CredFile)) {
    Write-Host "Credential file not found: $CredFile" -ForegroundColor Red
    exit 1
}

$cred = Import-Clixml $CredFile

$wd  = Get-WDGreenHealth -LogPath $LogDir -MaxAgeOKDays $MaxAgeOK
$hot = Get-HotStorageHealth -BackupDir $HotDir -FullName $HotBase -MaxAgeOKDays $MaxAgeOK -MaxAgeFailDays $MaxAgeFail

$combined = Get-CombinedStatus -ColdStatus $wd.Status -HotStatus $hot.Status

$bodyLines = @()
$bodyLines += "WD Green / AOMEI Backup Health Report"
$bodyLines += "Generated : $(Get-Date)"
$bodyLines += ""
$bodyLines += "Overall   : $combined"
$bodyLines += "Cold WD   : $($wd.Status)"
$bodyLines += "Hot 970E  : $($hot.Status)"
$bodyLines += ""
$bodyLines += "================ Cold Storage (WD Green) ================"
$bodyLines += $wd.Message
$bodyLines += ""
$bodyLines += "================ Hot Storage (970 EVO) ================="
$bodyLines += $hot.Message

$bodyText = $bodyLines -join "`r`n"
$subject  = "WD Backup Status: $combined (Cold=$($wd.Status), Hot=$($hot.Status))"

Write-Host $subject
Write-Host ""
Write-Host $bodyText

$dashStatus = [PSCustomObject]@{
    lastRun = (Get-Date).ToString("yyyy-MM-dd HH:mm")
    status  = $combined
    notes   = "Cold=$($wd.Status) (Age=$($wd.AgeDays) d); Hot=$($hot.Status) (Age=$($hot.AgeDays) d)"
}

$jsPath = "C:\Scripts\WDGreen_Backup_Scripts\wd_status.js"
$jsData = "window.WDBackupStatus = " + ($dashStatus | ConvertTo-Json -Compress) + ";"
Set-Content -Path $jsPath -Value $jsData -Encoding UTF8

if ($combined -eq "OK" -and -not $AlwaysEmail) {
    Write-Host ""
    Write-Host "Status is OK and AlwaysEmail is false - no email sent." -ForegroundColor Green
    exit 0
}

try {
    Send-AlertMail -Credential $cred -Subject $subject -Body $bodyText
    Write-Host "Alert email sent." -ForegroundColor Green
    exit 0
}
catch {
    Write-Host "Failed to send alert email: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
