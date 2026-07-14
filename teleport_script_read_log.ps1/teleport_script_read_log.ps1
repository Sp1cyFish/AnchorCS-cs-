# ==================== CS2 Clean Output ====================

$logFile = "E:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\csgo\console.log"
$outFile = "E:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\csgo\cfg\teleport_script_setpos.cfg"

$lastLines = Get-Content $logFile -Tail 50

# 提取简洁地图名 (只保留 mirage, dust2 等)
$mapLine = $lastLines | Select-String "de_" | Select-Object -Last 1
$mapName = if ($mapLine) { 
    ($mapLine.Line -split "de_")[1] -split "[/|\s]" | Select-Object -First 1 
} else { "unknown" }

# 提取位置
$posLine = $lastLines | Select-String "setpos" | Select-Object -Last 1
$pos = if ($posLine) { 
    ($posLine.Line -split "setpos ")[1] -split ";setang" | Select-Object -First 1 
} else { "0 0 0" }

# 提取视角
$angLine = $lastLines | Select-String "setang" | Select-Object -Last 1
$ang = if ($angLine) { 
    ($angLine.Line -split "setang ")[1] 
} else { "0 0 0" }

# 最终格式
$result = "map: $mapName pos: $pos ang: $ang"
$result | Set-Content $outFile -Encoding ASCII

Write-Host "Saved: $result"