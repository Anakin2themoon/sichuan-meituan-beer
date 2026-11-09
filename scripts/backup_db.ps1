$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force 'data\backups' | Out-Null
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss'
# Use SQLite backup API rather than blindly copying a database file in WAL mode.
& .\.venv\Scripts\python.exe -c "import sqlite3; s=sqlite3.connect('data/beer.db');d=sqlite3.connect('data/backups/beer_$stamp.db');s.backup(d);d.close();s.close()"
Write-Host "Backed up data/backups/beer_$stamp.db"
