$root = "C:\Users\ANUBHAV\OneDrive\Desktop\fproject\forward-fact"

# 1. Start AI Service (Port 8000) in a new PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\ai-service'; `$env:PYDANTIC_DISABLE_PLUGINS='1'; .\start_aiservice.ps1"

# 2. Start Spring Boot Backend (Port 8080) in a new PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend-service'; Get-Content '$root\.env' | ForEach-Object { if (`$_ -match '^([^#=]+)=(.*)$') { [System.Environment]::SetEnvironmentVariable(`$matches[1].Trim(), `$matches[2].Trim(), 'Process') } }; `$env:AI_SERVICE_URL='http://localhost:8000'; mvn spring-boot:run"

# 3. Start Frontend Server (Port 3000) in a new PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; python -m http.server 3000"

Write-Host "Launched all 3 Forward Fact services. Open http://localhost:3000 once they finish booting." -ForegroundColor Green