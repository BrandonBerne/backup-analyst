Add-Type -AssemblyName PresentationCore,PresentationFramework

# --- Config ---
$LogDir   = "C:\Scripts\WDGreen_Backup_Scripts\Logs"
$HotDir   = "D:\AOMEI_Backups\System Backup(2)"
$HotBase  = "System Backup(2).adi"

function Get-WDGreenHealth {
    if (-not (Test-Path $LogDir)) {
        return [pscustomobject]@{
            Status  = "ERROR"
            RunDate = $null
            AgeDays = $null
            Message = "Log directory not found:`r`n$LogDir"
        }
    }

    $logs = Get-ChildItem -Path $LogDir -Filter "backup_*.log" -File |
            Sort-Object LastWriteTime -Descending

    if (-not $logs) {
        return [pscustomobject]@{
            Status  = "ERROR"
            RunDate = $null
            AgeDays = $null
            Message = "No backup_*.log files found in:`r`n$LogDir"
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

    $msgLines = @()
    $msgLines += "Latest log: $logPath"
    $msgLines += "Run date : $runDate"
    $msgLines += "Age      : $ageDays day(s) ago"
    $msgLines += $statusLine
    $msgLines += ""

    if ($ageDays -gt 8) {
        $msgLines += "WARNING: Last backup is older than 8 days."
    } else {
        $msgLines += "OK: Backup recency is within expected weekly schedule."
    }

    if ($status -eq "OK") {
        $msgLines += "OK: Last backup completed successfully."
    } elseif ($status -eq "FAIL") {
        $msgLines += "WARNING: Last backup reported a failure. Review log."
    } else {
        $msgLines += "WARNING: Backup status is unknown. Review log."
    }

    [pscustomobject]@{
        Status  = $status
        RunDate = $runDate
        AgeDays = $ageDays
        Message = ($msgLines -join "`r`n")
    }
}

function Get-HotStorageHealth {
    if (-not (Test-Path $HotDir)) {
        return [pscustomobject]@{
            Status     = "ERROR"
            AgeDays    = $null
            LatestName = $null
            Message    = "AOMEI backup folder not found:`r`n$HotDir"
        }
    }

    $adiFiles = Get-ChildItem -Path $HotDir -Filter "*.adi" -File |
                Sort-Object LastWriteTime

    if (-not $adiFiles) {
        return [pscustomobject]@{
            Status     = "ERROR"
            AgeDays    = $null
            LatestName = $null
            Message    = "No .adi backup files found in:`r`n$HotDir"
        }
    }

    $full         = $adiFiles | Where-Object { $_.Name -eq $HotBase } | Select-Object -First 1
    $incrementals = $adiFiles | Where-Object { $_.Name -like "System Backup(2)*.adi" -and $_.Name -ne $HotBase }

    $latestFile = $adiFiles[-1]
    $age        = (Get-Date) - $latestFile.LastWriteTime
    $ageDays    = [int][math]::Floor($age.TotalDays)

    $msgLines = @()
    $msgLines += "Folder : $HotDir"
    $msgLines += "Total .adi files: $($adiFiles.Count)"
    $msgLines += ""

    if ($full) {
        $msgLines += "Full image : $($full.Name)"
        $msgLines += "  Size      : {0:N1} GB" -f ($full.Length / 1GB)
        $msgLines += "  Date      : $($full.LastWriteTime)"
    } else {
        $msgLines += "Full image : MISSING (expected: $HotBase)"
    }

    if ($incrementals) {
        $msgLines += ""
        $msgLines += "Incrementals ($($incrementals.Count)):"
        foreach ($inc in $incrementals) {
            $msgLines += "  $($inc.Name)  | {0:N1} GB | $($inc.LastWriteTime)" -f ($inc.Length / 1GB)
        }
    } else {
        $msgLines += ""
        $msgLines += "Incrementals : none found (only full image present)"
    }

    $msgLines += ""
    $msgLines += "Newest file: $($latestFile.Name)"
    $msgLines += "  Date     : $($latestFile.LastWriteTime)"
    $msgLines += "  Age      : $ageDays day(s) ago"

    $status = "OK"

    if (-not $full) {
        $status = "FAIL"
        $msgLines += ""
        $msgLines += "STATUS: FAILURE – Full backup image missing."
    }
    elseif ($ageDays -gt 8) {
        $status = "WARN"
        $msgLines += ""
        $msgLines += "STATUS: WARNING – Last AOMEI backup is older than 8 days."
    }
    else {
        $msgLines += ""
        $msgLines += "STATUS: SUCCESS – AOMEI backup chain looks healthy."
    }

    [pscustomobject]@{
        Status     = $status
        AgeDays    = $ageDays
        LatestName = $latestFile.Name
        Message    = ($msgLines -join "`r`n")
    }
}

$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="WD Green Backup Health" Height="320" Width="620"
        WindowStartupLocation="CenterScreen"
        Background="#121212"
        FontFamily="Segoe UI">
    <Grid Margin="12">
        <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="*"/>
            <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>

        <TextBlock Grid.Row="0" Text="WD Green &amp; AOMEI Backup Health"
                   FontSize="18" FontWeight="Bold"
                   Foreground="#FFFFFF" Margin="0,0,0,8"/>

        <TextBlock x:Name="StatusText"
                   Grid.Row="1"
                   FontSize="14"
                   FontWeight="Bold"
                   Margin="0,0,0,8"
                   Foreground="#FFD080">
            Status: UNKNOWN
        </TextBlock>

        <Border Grid.Row="2" BorderBrush="#333333" BorderThickness="1" CornerRadius="4">
            <ScrollViewer VerticalScrollBarVisibility="Auto">
                <TextBox x:Name="DetailsText"
                         Background="#1E1E1E"
                         Foreground="#DDDDDD"
                         BorderThickness="0"
                         FontFamily="Consolas"
                         FontSize="12"
                         IsReadOnly="True"
                         TextWrapping="Wrap"
                         Padding="6"/>
            </ScrollViewer>
        </Border>

        <StackPanel Grid.Row="3" Orientation="Horizontal"
                    HorizontalAlignment="Right" Margin="0,10,0,0">
            <Button x:Name="OpenLogsBtn" Content="Open Logs Folder"
                    Width="130" Margin="0,0,8,0"/>
            <Button x:Name="RefreshBtn" Content="Refresh"
                    Width="80" Margin="0,0,8,0"/>
            <Button x:Name="CloseBtn" Content="Close"
                    Width="80"/>
        </StackPanel>
    </Grid>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader ([xml]$xaml)
$window = [Windows.Markup.XamlReader]::Load($reader)

$statusText = $window.FindName("StatusText")
$detailsBox = $window.FindName("DetailsText")
$btnOpen    = $window.FindName("OpenLogsBtn")
$btnRefresh = $window.FindName("RefreshBtn")
$btnClose   = $window.FindName("CloseBtn")

function Get-CombinedStatus {
    param(
        [string]$wdStatus,
        [string]$hotStatus
    )

    $wd  = $wdStatus.ToUpperInvariant()
    $hot = $hotStatus.ToUpperInvariant()

    if ($wd -in @("FAIL","ERROR") -or $hot -in @("FAIL","ERROR")) { return "FAIL" }
    if ($wd -eq "OK" -and $hot -eq "OK") { return "OK" }
    return "WARN"
}

function Update-WDGUI {
    $wd  = Get-WDGreenHealth
    $hot = Get-HotStorageHealth

    $combined = Get-CombinedStatus -wdStatus $wd.Status -hotStatus $hot.Status

    switch ($combined) {
        "OK"   { $brush = [Windows.Media.Brushes]::LimeGreen }
        "FAIL" { $brush = [Windows.Media.Brushes]::Tomato }
        "ERROR"{ $brush = [Windows.Media.Brushes]::OrangeRed }
        default{ $brush = [Windows.Media.Brushes]::Gold }
    }

    $statusText.Text       = "Status: $combined  (Cold: $($wd.Status) · Hot: $($hot.Status))"
    $statusText.Foreground = $brush

    $details  = "=== Cold Storage (WD Green – Offline Mirror) ===`r`r"
    $details += $wd.Message
    $details += "`r`r============================================`r`r"
    $details += "=== Hot Storage (970 EVO – AOMEI Source) ===`r`r"
    $details += $hot.Message

    $detailsBox.Text = $details
}

$btnOpen.Add_Click({
    if (Test-Path $LogDir) { Start-Process explorer.exe $LogDir }
    else { [System.Windows.MessageBox]::Show("Log directory not found:`r`n$LogDir","Logs") }
})

$btnRefresh.Add_Click({ Update-WDGUI })
$btnClose.Add_Click({ $window.Close() })

Update-WDGUI
$window.ShowDialog() | Out-Null
