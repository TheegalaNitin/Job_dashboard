@echo off
REM Allow phone/laptop on your home network to reach the dashboard (run as Administrator)
netsh advfirewall firewall add rule name="Job Dashboard 8501" dir=in action=allow protocol=TCP localport=8501 profile=private
echo Rule added for PRIVATE networks only. Find this PC's IP with: ipconfig
echo Then open http://THIS-PC-IP:8501 from your phone.
pause
