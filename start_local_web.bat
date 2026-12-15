@echo off
cd /d "%~dp0"
echo Khoi dong HOSE Wyckoff Quant Terminal (Web Local)...
echo Tu dong canh gio 14:30 ICT (Quet phien ATC loc mua) va 15:30 ICT (Chot sua EOD).
start "" "http://127.0.0.1:8000/"
python web_app.py
pause
