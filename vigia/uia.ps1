# Lee el texto de una ventana con UI Automation, lo que ya trae Windows. Se salta los campos de contraseña.
#   powershell -File uia.ps1 -Hwnd 123456 [-Max 6000]   escribe el texto de esa ventana
# -Pegar recibe el texto por stdin y solo acepta un Edit vacio de la ventana indicada.
param([long]$Hwnd = 0, [int]$Max = 6000, [switch]$Pegar, [int]$Proceso = 0,
      [switch]$Inspeccionar, [switch]$Punto, [int]$X, [int]$Y, [switch]$Vivo)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
# En Windows PowerShell los Edit nativos pueden aparecer como paneles sin proveedor.
Add-Type -AssemblyName UIAutomationClientsideProviders
$proveedor = [AppDomain]::CurrentDomain.GetAssemblies() | Where-Object { $_.GetName().Name -eq 'UIAutomationClientsideProviders' } | Select-Object -First 1
$null = [System.Windows.Automation.AutomationElement]::RootElement
[System.Windows.Automation.ClientSettings]::RegisterClientSideProviderAssembly($proveedor.GetName())
$A = [System.Windows.Automation.AutomationElement]
$TP = [System.Windows.Automation.TextPattern]::Pattern
$VP = [System.Windows.Automation.ValuePattern]::Pattern
$Doc = [System.Windows.Automation.ControlType]::Document
$Edit = [System.Windows.Automation.ControlType]::Edit

function Test-Protegido($control) {
  if ($control.Current.IsPassword) { return $true }
  if ($Vivo) { return $false }
  if ($control.Current.ControlType -in @($Edit,$Doc)) {
    $clave = $control.GetCurrentPropertyValue($A::IsPasswordProperty,$true)
    return ($clave -isnot [bool] -or $clave)
  }
  return $false
}

function Test-Escritura($e) {
  if (Test-Protegido $e) { return $false }
  if ($e.Current.ControlType -notin @($Edit,$Doc) -or -not $e.Current.HasKeyboardFocus) { return $false }
  $p = $null
  if ($e.TryGetCurrentPattern($VP,[ref]$p)) { return ($p.Current.IsReadOnly -eq $false) }
  if ($e.TryGetCurrentPattern($TP,[ref]$p)) {
    $ro = $p.DocumentRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
    return ($ro -is [bool] -and -not $ro)
  }
  return $false
}

$andar = [System.Windows.Automation.TreeWalker]::ControlViewWalker

function Buscar-Accion($e) {
  for ($i=0; $i -lt 5 -and $e; $i++) {
    $c = $e.Current
    if (-not $c.IsEnabled -or $c.IsOffscreen -or (Test-Protegido $e)) { return }
    if ($c.ControlType.ProgrammaticName -match '\.(Button|Hyperlink|CheckBox|MenuItem|RadioButton|ListItem|TabItem|ComboBox|TreeItem|SplitButton)$') {
      $r = $c.BoundingRectangle
      $dx = [Math]::Max([double]0,[Math]::Max($r.Left-$X,$X-$r.Right))
      $dy = [Math]::Max([double]0,[Math]::Max($r.Top-$Y,$Y-$r.Bottom))
      if ($r.Width -gt 0 -and $r.Height -gt 0 -and ($Nombre -or ($dx*$dx+$dy*$dy -lt 144))) {
        return @{centro=@([int]($r.Left+$r.Width/2),[int]($r.Top+$r.Height/2)); accion=$e.Current.Name; uid=($e.GetRuntimeId() -join '.')}
      }
      return
    }
    if ($e.Equals($raiz)) { return }
    $e = $andar.GetParent($e)
  }
}

function Leer-Destino($Hwnd,$Punto,$X,$Y,$Nombre,$Ajustar) {
  if (-not $Hwnd) { throw 'Falta -Hwnd' }
  $raiz = $A::FromHandle([IntPtr]$Hwnd)
  if ($Nombre) {
    $cond = [System.Windows.Automation.PropertyCondition]::new($A::NameProperty,$Nombre,[System.Windows.Automation.PropertyConditionFlags]::IgnoreCase)
    $lista = $raiz.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond)
    if ($lista.Count -ne 1) { return '{}' }
    $resultado = Buscar-Accion $lista[0]
    if (-not $resultado) { return '{}' }
    return ($resultado | ConvertTo-Json -Compress)
  }
  # Solo metadatos y atributos. Nunca leer el contenido del campo.
  if ($Punto) {
    $e = $A::FromPoint([System.Windows.Point]::new($X,$Y))
  } else {
    $e = $A::FocusedElement
  }
  if (-not $e) { if ($Vivo) { return '{}' }; throw 'Destino no visible' }
  if ($Vivo -and $e.Current.IsPassword) { return '{"protegido":true}' }
  if (-not $e.Current.IsEnabled -or $e.Current.IsOffscreen) {
    if ($Vivo) { return '{"invisible":true}' }
    throw 'Destino no visible'
  }
  $resultado = $null
  if ($Ajustar) { $resultado = Buscar-Accion $e }
  $dialogo = ''
  $campo = ''
  if ($Vivo -and $e.Current.ControlType -eq $Edit) { $campo = $e.Current.Name }
  $n = $e
  $nombres = @()
  $ids = @()
  $clases = @()
  $boton = ''
  $accion = ''
  for ($i = 0; $n -and $i -lt 80; $i++) {
    $c = $n.Current
    if (Test-Protegido $n) {
      if ($Vivo) { return '{"protegido":true}' }
      throw 'Campo protegido o proteccion desconocida'
    }
    if ($Vivo -and -not $dialogo -and ($c.ClassName -eq '#32770' -or
        $c.ClassName -match 'dialog|popup|infobar' -or $c.LocalizedControlType -match 'dialog|diálogo')) {
      $dialogo = $c.Name
      $cond = [System.Windows.Automation.PropertyCondition]::new($A::ControlTypeProperty,[System.Windows.Automation.ControlType]::Text)
      foreach ($t in $n.FindAll([System.Windows.Automation.TreeScope]::Children,$cond)) {
        if (-not $t.Current.IsPassword -and $dialogo.Length -lt 500) { $dialogo += ' ' + $t.Current.Name }
      }
    }
    if ($Vivo) { $ids += ($n.GetRuntimeId() -join '.') }
    $clases += "$($c.ClassName) $($c.AutomationId) $($c.ControlType.ProgrammaticName)"
    if ($c.ControlType -notin @($Edit,$Doc) -and $c.Name) {
      $nombres += $c.Name
      if ($Vivo -and -not $accion -and $c.ControlType.ProgrammaticName -match '\.(Hyperlink|Button|MenuItem|SplitButton|ListItem)$') {
        $accion = $c.Name
      }
      if (-not $boton -and $c.ControlType -eq [System.Windows.Automation.ControlType]::Button) { $boton = $c.Name }
    }
    if ($n.Equals($raiz)) { break }
    $n = $andar.GetParent($n)
  }
  if (-not $n -or -not $n.Equals($raiz)) { throw 'Ventana distinta' }
  $editable = -not $Punto -and -not $Vivo -and (Test-Escritura $e)
  if (-not $Punto -and (-not $e.Current.HasKeyboardFocus -or -not $e.Equals($A::FocusedElement))) { throw 'Cambio el foco' }
  $etiqueta = if ($boton) { $boton } elseif ($e.Current.ControlType -notin @($Edit,$Doc)) { $e.Current.Name } else { '' }
  $datos = [ordered]@{nombre="$etiqueta"; nombres=($nombres -join ' '); clases=($clases -join ' ');
    editable=$editable; protegido=$false; id=($e.GetRuntimeId() -join '.')}
  if ($Vivo) {
    $datos.campo = "$campo"
    $datos.tipo = $e.Current.ControlType.ProgrammaticName
    $datos.dialogo = "$dialogo"
    if ($resultado) {
      $datos.centro = $resultado.centro
      $datos.uid = $resultado.uid
    }
    $datos.ancestros = $ids
    $datos.accion = $accion
  }
  $datos | ConvertTo-Json -Compress
  return
}
function Leer-Lista([long]$handle) {
  $reloj = [Diagnostics.Stopwatch]::StartNew()
  $raiz = $A::FromHandle([IntPtr]$handle)
  if (!$raiz -or $raiz.Current.IsPassword) { return '{}' }
  $tipos = @{Button='boton';SplitButton='boton';Hyperlink='enlace';CheckBox='casilla';
    RadioButton='opcion';MenuItem='menu';TabItem='pestana';ListItem='lista';
    TreeItem='lista';Edit='campo';ComboBox='combo'}
  $prop = [System.Windows.Automation.PropertyCondition]
  $ct = [System.Windows.Automation.ControlType]
  $filtros = foreach ($tipo in $tipos.Keys) {
    $prop::new($A::ControlTypeProperty,$ct::$tipo)
  }
  $cond = [System.Windows.Automation.AndCondition]::new([System.Windows.Automation.Condition[]]@(
    [System.Windows.Automation.OrCondition]::new([System.Windows.Automation.Condition[]]$filtros)
    $prop::new($A::IsOffscreenProperty,$false)
    $prop::new($A::IsEnabledProperty,$true)
    $prop::new($A::IsPasswordProperty,$false)
  ))
  $emergente = [System.Windows.Automation.OrCondition]::new([System.Windows.Automation.Condition[]]@(
    $prop::new($A::ControlTypeProperty,$ct::Menu)
    $prop::new($A::ControlTypeProperty,$ct::Window)
    $prop::new($A::ClassNameProperty,'#32770')
    $prop::new($A::LocalizedControlTypeProperty,'dialog')
    $prop::new($A::LocalizedControlTypeProperty,("di"+[char]225+"logo"))
  ))
  $scope = [System.Windows.Automation.TreeScope]::Descendants
  $cache = [System.Windows.Automation.CacheRequest]::new()
  foreach ($p in @($A::RuntimeIdProperty,$A::BoundingRectangleProperty,$A::ControlTypeProperty,$A::NameProperty)) {
    $cache.Add($p)
  }
  $vistos = @{}
  $salida = [Collections.Generic.List[object]]::new()
  $activo = $cache.Activate()
  try {
    $emergente = [System.Windows.Automation.AndCondition]::new([System.Windows.Automation.Condition[]]@(
      $emergente
      $prop::new($A::IsOffscreenProperty,$false)
      $prop::new($A::IsPasswordProperty,$false)
    ))
    $zonas = @($raiz.FindAll($scope,$emergente)) + @($raiz)
    foreach ($zona in $zonas) {
      if ($reloj.ElapsedMilliseconds -ge 300 -or $salida.Count -ge 80) { break }
      foreach ($e in $zona.FindAll($scope,$cond)) {
        if ($reloj.ElapsedMilliseconds -ge 300 -or $salida.Count -ge 80) { break }
        $info = $e.Cached
        $r = $info.BoundingRectangle
        $uid = $e.GetCachedPropertyValue($A::RuntimeIdProperty) -join '.'
        if (!$uid -or $vistos[$uid] -or $r.Width -lt 1 -or $r.Height -lt 1) { continue }
        $vistos[$uid] = $true
        $nombre = ($info.Name -replace '[\p{C}\s]+',' ').Trim()
        $salida.Add(@{tipo=$tipos[$info.ControlType.ProgrammaticName.Split('.')[-1]];
          nombre=$nombre.Substring(0,[Math]::Min(60,$nombre.Length));uid=$uid;
          rect=@([int]$r.Left,[int]$r.Top,[int]$r.Width,[int]$r.Height)})
      }
    }
  } finally { $activo.Dispose() }
  return (@{controles=$salida.ToArray()} | ConvertTo-Json -Compress -Depth 5)
}

if ($Vivo) {
  [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
  while ($null -ne ($linea = [Console]::ReadLine())) {
    try {
      $q = ConvertFrom-Json -InputObject $linea
      if ($q.calentar) {
        # Cargar los proveedores sobre controles ocultos, sin consultar el escritorio.
        try {
          Add-Type -AssemblyName System.Windows.Forms
          $prueba = New-Object System.Windows.Forms.Panel
          $hPrueba = $prueba.Handle.ToInt64()
          $null = Leer-Destino $hPrueba $false 0 0 'Inexistente' $false
        } catch {} finally {
          if ($prueba) { $prueba.Dispose() }
        }
        [Console]::WriteLine('caliente')
        continue
      }
      if ($q.lista -eq $true -and $q.h) {
        $json = Leer-Lista ([long]$q.h)
      } elseif ($q.inicio) {
        if (-not $apps) { $apps = @(Get-StartApps) }
        $fila = @($apps | Where-Object { $_.Name -eq $q.inicio })
        if (-not $fila.Count) {
          $fila = @($apps | Where-Object { $_.Name.IndexOf($q.inicio,[StringComparison]::OrdinalIgnoreCase) -ge 0 })
          if ($fila.Count -gt 1) {
            $fila = @($fila | Where-Object { $_.Name.StartsWith($q.inicio,[StringComparison]::OrdinalIgnoreCase) } |
                      Sort-Object -Property @{Expression={$_.Name.Length}}, Name | Select-Object -First 1)
          }
        }
        if ($fila.Count -ne 1) { throw 'Ambigua' }
        $json = @{app=$fila[0].AppID} | ConvertTo-Json -Compress
      } else {
        $json = Leer-Destino ([long]$q.h) $q.p $q.x $q.y $q.nombre $q.ajustar
      }
      [Console]::WriteLine([string]$json)
    } catch { [Console]::WriteLine('{}') }
  }
  return
}
if ($Inspeccionar) {
  Leer-Destino $Hwnd $Punto $X $Y '' $false
  return
}
if (-not $Hwnd) { throw 'Falta -Hwnd' }
$raiz = $A::FromHandle([IntPtr]$Hwnd)
function Obtener-CampoEditable($e, $raiz, $Proceso) {
  if (-not $e -or $raiz.Current.ProcessId -ne $Proceso) { return }
  if ($e.Current.ControlType -ne $Edit -or -not $e.Current.IsEnabled) { return }
  # No aceptar el valor predeterminado de IsPassword si el proveedor no lo soporta.
  if ($e.GetCurrentPropertyValue($A::IsPasswordProperty, $true) -isnot [bool] -or $e.Current.IsPassword) { return }
  $n = $e
  for ($i = 0; $i -lt 100 -and $n -and -not $n.Equals($raiz); $i++) {
    if ($n.Current.IsPassword) { return }
    $n = $andar.GetParent($n)
  }
  if (-not $n -or -not $n.Equals($raiz)) { return }
  $p = $null
  if (-not $e.TryGetCurrentPattern($VP, [ref]$p) -or $p.Current.IsReadOnly) { return }
  if ($p.Current.Value.Length -ne 0) { return }
  return $p
}

if ($Pegar) {
  [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
  $texto = [Console]::In.ReadToEnd()
  $e = $A::FocusedElement
  $p = Obtener-CampoEditable $e $raiz $Proceso
  if (-not $p) { return }
  if (-not $e.Equals($A::FocusedElement) -or -not $e.Current.HasKeyboardFocus -or $e.Current.IsPassword) { return }
  $p.SetValue($texto)
  'OK'
  return
}

$reloj = [Diagnostics.Stopwatch]::StartNew()
$sb = New-Object System.Text.StringBuilder
$vistos = New-Object 'System.Collections.Generic.HashSet[string]'
$pila = New-Object 'System.Collections.Generic.Stack[object]'
$pila.Push($raiz)
$nodos = 0
while ($pila.Count -and $sb.Length -lt $Max -and $nodos -lt 3000 -and $reloj.ElapsedMilliseconds -lt 5000) {
  $e = $pila.Pop()
  $nodos++
  try {
    $c = $e.Current
    if ($c.IsPassword) { continue }   # Nunca se lee un campo de contraseña.
    $tipo = $c.ControlType
    if ($tipo -eq $Edit -and $e.GetCurrentPropertyValue($A::IsPasswordProperty, $true) -isnot [bool]) { continue }
    # Un documento con hijos puede agregar el contenido de controles protegidos.
    if (($tipo -eq $Doc -or $tipo -eq $Edit) -and -not $andar.GetFirstChild($e)) {
      $p = $null
      if ($e.TryGetCurrentPattern($TP, [ref]$p)) {
        $t = $p.DocumentRange.GetText($Max - $sb.Length)
        if ($t.Trim()) { [void]$sb.AppendLine($t.Trim()) }
        continue   # Sus hijos repetirían el mismo texto.
      }
      if ($tipo -eq $Edit -and $e.TryGetCurrentPattern($VP, [ref]$p)) {
        $v = "$($p.Current.Value)".Trim()
        if ($v -and $vistos.Add($v)) { [void]$sb.AppendLine($v) }
        continue
      }
    }
    $n = "$($c.Name)".Trim()
    if ($n.Length -gt 1 -and $vistos.Add($n)) { [void]$sb.AppendLine($n) }
    $hijos = New-Object System.Collections.Generic.List[object]
    $h = $andar.GetFirstChild($e)
    while ($h -and $hijos.Count -lt 400) { $hijos.Add($h); $h = $andar.GetNextSibling($h) }
    for ($i = $hijos.Count - 1; $i -ge 0; $i--) { $pila.Push($hijos[$i]) }
  } catch { continue }   # Un elemento que desaparece a mitad de camino no corta la lectura.
}
$s = $sb.ToString()
if ($s.Length -gt $Max) { $s = $s.Substring(0, $Max) }
$s
