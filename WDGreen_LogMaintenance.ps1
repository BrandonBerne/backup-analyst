# WDGreen_LogMaintenance.ps1
# - Compresses logs older than 30 days
# - Deletes compressed logs older than 365 days

$LogDir = "C:\Scripts\WDGreen_Backup_Scripts\Logs"
if (-not (Test-Path $LogDir)) { return }

$now = Get-Date
$compressThreshold = $now.AddDays(-30)   # older than 30 days -> compress
$deleteThreshold   = $now.AddDays(-365)  # older than 365 days -> delete .zip

# Compress old .log files
Get-ChildItem -Path $LogDir -Filter "backup_*.log" -File |
    Where-Object { $_.LastWriteTime -lt $compressThreshold } |
    ForEach-Object {
        $zipPath = "$($_.FullName).zip"
        if (-not (Test-Path $zipPath)) {
            Compress-Archive -LiteralPath $_.FullName -DestinationPath $zipPath -Force
        }
        Remove-Item $_.FullName -Force
    }

# Delete very old .zip archives
Get-ChildItem -Path $LogDir -Filter "backup_*.log.zip" -File |
    Where-Object { $_.LastWriteTime -lt $deleteThreshold } |
    Remove-Item -Force
