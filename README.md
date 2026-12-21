# Multi-Tier Backup Health Triage System (`backup-analyst`)

An automated Windows backup and monitoring pipeline combining **AOMEI Backupper** (hot SSD storage), **Robocopy + DiskPart** (offline cold-storage mirroring), **PowerShell health/alert scripts**, a **WPF/HTML status dashboard**, and **local LLM log triage via LM Studio**.

## Architecture

1. **Hot Storage (Primary SSD):** AOMEI Backupper creates scheduled system images (`.adi`) on `D:\AOMEI_Backups\System Backup(2)`.
2. **Cold Storage (Offline HDD):** `WDGreen_MonthlyBackup.bat` brings Disk 2 online via DiskPart (`WDGreen_online.txt`), mirrors the AOMEI folder to `E:\My Backups\System Backup` via Robocopy, and takes Disk 2 back offline (`WDGreen_offline.txt`).
3. **AI Triage (`backup_analyst.py`):** Parses the latest Robocopy summary log and checks Hot/Warm/Cold storage age and size, sending combined telemetry to a local LM Studio endpoint (`http://localhost:1234/v1`) and writing structured JSON to `wd_status.js`.
4. **Dashboards & Alerts:**
   * `WDGreen_Backup_Dashboard.html` — Dark-mode web dashboard that auto-loads `wd_status.js`.
   * `WDGreen_HealthGUI_WPF.ps1` — Native Windows WPF health monitor.
   * `WDGreen_AlertCheck.ps1` — Sends Gmail SMTP alerts on `WARN` or `FAIL`.
   * `WDGreen_LogMaintenance.ps1` — Compresses logs older than 30 days and prunes archives older than 365 days.

## Setup

1. Install Python dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Copy `wd_status.example.js` to `wd_status.js` (this file is gitignored and overwritten on each run).
3. To enable email alerts in `WDGreen_AlertCheck.ps1`, generate your own encrypted Gmail credential locally (never commit `gmail_cred.xml`):
   ```powershell
   Get-Credential | Export-Clixml -Path "C:\Scripts\WDGreen_Backup_Scripts\gmail_cred.xml"
   ```
4. Update drive letters, DiskPart disk number (`select disk 2`), and folder paths in the scripts to match your machine.
5. Start your local LM Studio server on port `1234` before running `WDGreen_MonthlyBackup.bat` or `backup_analyst.py`.

## Repository Contents

* `backup_analyst.py` — Multi-tier telemetry collector & LM Studio JSON triage agent
* `WDGreen_MonthlyBackup.bat` — Main DiskPart + Robocopy + AI triage runner
* `WDGreen_online.txt` / `WDGreen_offline.txt` — DiskPart scripts for mounting/unmounting cold storage
* `WDGreen_AlertCheck.ps1` — PowerShell health check & Gmail SMTP alerter
* `WDGreen_HealthGUI_WPF.ps1` — WPF desktop status dashboard
* `WDGreen_LogMaintenance.ps1` — Log compression and retention script
* `WDGreen_Backup_Dashboard.html` — Local web dashboard
* `wd_status.example.js` — Sample status payload for the web dashboard
* `requirements.txt` — Python dependencies
