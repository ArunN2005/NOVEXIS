@echo off
cd /d "%~dp0"
echo NOVEXIS Dump Rush
echo Keep this computer awake. Use its Wi-Fi address on the tablet.
echo Local game at http://localhost:3177
node -e "fetch('http://127.0.0.1:3177/scores').then(r=>r.json()).then(r=>process.exit(Array.isArray(r)?0:1)).catch(()=>process.exit(1))"
if not errorlevel 1 (
 echo The server is already running.
 node -e "for(const n of Object.values(require('os').networkInterfaces()).flat())if(n.family==='IPv4')console.log('http://'+n.address+':3177')"
 pause
 exit /b 0
)
echo Leave this window open during the event. Press Ctrl+C to stop.
node server.js
pause
