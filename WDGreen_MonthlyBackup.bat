@echo off
set "TS=%date:~10,4%-%date:~4,2%-%date:~7,2%_%time:~0,2%%time:~3,2%%time:~6,2%"
set "TS=%TS: =0%"
set "LOG=C:\Scripts\WDGreen_Backup_Scripts\Logs\backup_%TS%.log"

echo =====================================================
echo   WD Green - Monthly AOMEI Image Sync
echo =====================================================
echo   SCRIPT : %~f0
echo   Run TS : %TS%
echo   SOURCE : [D:\AOMEI_Backups\System Backup(2)]
echo   DEST   : [E:\My Backups\System Backup]
echo   LOG    : [%LOG%]
echo =====================================================
echo.

echo Bringing WD Green online...
:: 1. Run the external text file and log the output so we can see if Disk 2 fails
diskpart /s "C:\Scripts\WDGreen_Backup_Scripts\WDGreen_online.txt" >> "%LOG%"

:: 2. Wait for the mechanical drive to spin up
echo Waiting 10 seconds for drive to mount...
timeout /t 10 /nobreak > nul

:: 3. Pre-flight check
if not exist "E:\" (
    echo STATUS: CRITICAL FAILURE - Drive E: failed to mount! >> "%LOG%"
    echo ERROR: Aborting backup. Drive E: is not accessible.

    :: Attempt to take it back offline just in case
    diskpart /s "C:\Scripts\WDGreen_Backup_Scripts\WDGreen_offline.txt" >> "%LOG%"

    :: Run AI Triage so the dashboard updates with the failure
    "C:\Scripts\WDGreen_Backup_Scripts\.venv\Scripts\python.exe" "C:\Scripts\WDGreen_Backup_Scripts\backup_analyst.py"

    pause
    exit /b 1
)

echo Running backup sync with robocopy...
echo.
echo  Log File : %LOG%

:: Run Robocopy
robocopy "D:\AOMEI_Backups\System Backup(2)" "E:\My Backups\System Backup" *.* /TEE /S /E /DCOPY:DA /COPY:DAT /PURGE /MIR /R:1 /W:1 /LOG+:"%LOG%"

:: CAPTURE EXIT CODE
set "RC_EXIT=%ERRORLEVEL%"

echo.
echo Taking WD Green offline...
diskpart /s "C:\Scripts\WDGreen_Backup_Scripts\WDGreen_offline.txt" >> "%LOG%"

:: IMPROVED ERROR HANDLING LOGIC
if %RC_EXIT% GEQ 8 (
    echo STATUS: CRITICAL FAILURE (Robocopy exit code %RC_EXIT%)
    echo ERROR: Backup failed due to fatal errors (e.g., Disk Full or Access Denied).
) else if %RC_EXIT% GEQ 1 (
    echo STATUS: SUCCESS (Robocopy exit code %RC_EXIT%)
    echo Done. WD Green now has a mirror of your latest AOMEI image.
) else (
    echo STATUS: SUCCESS (Exit code 0 - No changes needed, drives already match).
)

:: --- TRIGGER AI TRIAGE ---
echo Running AI Log Analysis...
"C:\Scripts\WDGreen_Backup_Scripts\.venv\Scripts\python.exe" "C:\Scripts\WDGreen_Backup_Scripts\backup_analyst.py"

pause
