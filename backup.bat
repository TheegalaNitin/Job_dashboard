@echo off
REM Weekly backup of DB + CVs from the HDD to the SSD (or adjust the target).
REM Schedule with: schtasks /Create /F /TN "JobAutomation Backup" /TR "\"%~dp0backup.bat\"" /SC WEEKLY /D SUN /ST 03:30
robocopy "E:\JobData" "C:\JobDataBackup" /MIR /R:2 /W:5 /LOG+:"E:\JobData\logs\backup.log"
