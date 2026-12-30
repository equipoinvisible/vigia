# Crea el icono y el acceso directo de este usuario.   powershell -File crear_acceso.ps1 [-Config RUTA] [-Python RUTA\pythonw.exe]
# Con -Python conviene el entorno que ya trae el motor de voz: cada frase se crea en 0,1 s en vez de 1 s.
param([string]$Config = '', [string]$Python = '')
$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if ($Config) { $Config = (Resolve-Path -LiteralPath $Config).Path }  # Antes de cambiar de carpeta.
Push-Location -LiteralPath $raiz
try {
  $pythonw = $Python
  if (-not $pythonw) {
    $normal = (Get-Command python.exe).Source
    $pythonw = & $normal -c "import sys,pathlib; print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"
  }
  if (-not (Test-Path -LiteralPath $pythonw)) { throw 'Falta pythonw.exe' }
  $consola = Join-Path (Split-Path $pythonw) 'python.exe'
  $ico = Join-Path $raiz 'vigia\vivo\Vigia.ico'
  & $consola -B -c "import sys; from vigia.vivo.orbe import icono; icono(sys.argv[1])" $ico
  if ($LASTEXITCODE) { throw 'No se pudo dibujar el icono' }
  $argumentos = '-B -m vigia.vivo'
  if ($Config) { $argumentos += ' --config "' + $Config + '"' }
  $shell = New-Object -ComObject WScript.Shell
  $lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Vigia.lnk'))
  $lnk.TargetPath = $pythonw
  $lnk.WorkingDirectory = $raiz
  $lnk.Arguments = $argumentos
  $lnk.IconLocation = "$ico,0"
  $lnk.Description = 'Vigía: el orbe que mira tu pantalla, habla y actua'
  $lnk.Save()
} finally {
  Pop-Location
}
