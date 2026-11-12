<#
Restaura en Docker las bases de SIGMA desde los respaldos de la Release de GitHub:
  - odoo_proyectoDB.dump     -> base de Odoo (contenedor db_odoo)
  - odoo_filestore.tar.gz    -> archivos adjuntos e imágenes de Odoo (contenedor odoo)
  - django_warehouse.dump    -> base analítica de Django (contenedor db_django)

Uso (PowerShell, desde la raíz del proyecto, con Docker Desktop abierto y el archivo .env creado):
    powershell -ExecutionPolicy Bypass -File scripts\restaurar_bases.ps1
    powershell -ExecutionPolicy Bypass -File scripts\restaurar_bases.ps1 -Carpeta D:\respaldos

Si las bases ya tienen datos, el script se detiene sin tocar nada.
Con -Forzar BORRA las bases existentes y las reemplaza por los respaldos.
#>
param(
    [string]$Carpeta = "bases",
    [switch]$Forzar,
    [string]$Proyecto = ""   # solo para pruebas: otro nombre de proyecto de Docker
)

$ErrorActionPreference = "Continue"   # los errores de docker se revisan con $LASTEXITCODE
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz

function Paso($texto) { Write-Host ""; Write-Host "=== $texto" -ForegroundColor Cyan }
function Fallar($texto) { Write-Host ""; Write-Host "ERROR: $texto" -ForegroundColor Red; exit 1 }

# Ejecuta docker con los argumentos dados y se detiene si falla.
function Compose([string[]]$argumentos, [switch]$PermitirFallo) {
    $base = @("compose")
    if ($Proyecto) { $base += @("-p", $Proyecto) }
    & docker @($base + $argumentos) | Out-Host
    if ($LASTEXITCODE -ne 0 -and -not $PermitirFallo) { Fallar "falló: docker $($argumentos -join ' ')" }
    return $LASTEXITCODE
}
function Consulta([string]$servicio, [string]$usuario, [string]$base, [string]$sql) {
    $base_args = @("compose")
    if ($Proyecto) { $base_args += @("-p", $Proyecto) }
    $salida = & docker @($base_args + @("exec", "-T", $servicio, "psql", "-U", $usuario, "-d", $base, "-Atc", $sql))
    return "$salida".Trim()
}

# --- 1. Revisiones previas ---------------------------------------------------
Paso "Revisando archivos"
if (-not (Test-Path ".env")) { Fallar "no existe el archivo .env. Cópialo desde .env.ejemplo y complétalo." }
$archivos = @("odoo_proyectoDB.dump", "odoo_filestore.tar.gz", "django_warehouse.dump")
foreach ($a in $archivos) {
    if (-not (Test-Path (Join-Path $Carpeta $a))) {
        Fallar "falta $Carpeta\$a. Descárgalo con:  gh release download v3-rediseno --repo EstebanCapdebilla/sigma-pos -D $Carpeta"
    }
}
$sumas = Join-Path $Carpeta "SHA256SUMS.txt"
if (Test-Path $sumas) {
    foreach ($linea in Get-Content $sumas) {
        if (-not $linea.Trim()) { continue }
        $partes = $linea -split '\s+\*?', 2
        $esperado = $partes[0].ToLower(); $nombre = $partes[1].TrimStart('*')
        $real = (Get-FileHash (Join-Path $Carpeta $nombre) -Algorithm SHA256).Hash.ToLower()
        if ($real -ne $esperado) { Fallar "$nombre está dañado (la suma SHA256 no coincide). Descárgalo de nuevo." }
    }
    Write-Host "Respaldos completos y sin daños."
}

# Lee .env (NOMBRE=valor por línea)
$envVars = @{}
foreach ($linea in Get-Content ".env" -Encoding UTF8) {
    $l = $linea.Trim()
    if (-not $l -or $l.StartsWith("#") -or -not $l.Contains("=")) { continue }
    $n, $v = $l.Split("=", 2); $envVars[$n.Trim()] = $v.Trim().Trim('"').Trim("'")
}
$odooUser = $envVars["ODOO_DB_USER"]; $whUser = $envVars["WAREHOUSE_USER"]
$whDb = $envVars["WAREHOUSE_DB"]; if (-not $whDb) { $whDb = "django_warehouse" }
$odooDb = $envVars["ODOO_DB"]; if (-not $odooDb) { $odooDb = "proyectoDB" }
if (-not $odooUser -or -not $whUser) { Fallar "faltan ODOO_DB_USER o WAREHOUSE_USER en .env." }

# --- 2. Levantar las bases ---------------------------------------------------
Paso "Levantando las bases de datos en Docker"
Compose @("up", "-d", "db_odoo", "db_django") | Out-Null
foreach ($par in @(@("db_odoo", $odooUser), @("db_django", $whUser))) {
    $listo = $false
    for ($i = 0; $i -lt 60; $i++) {
        $base_args = @("compose"); if ($Proyecto) { $base_args += @("-p", $Proyecto) }
        & docker @($base_args + @("exec", "-T", $par[0], "pg_isready", "-U", $par[1], "-d", "postgres")) | Out-Null
        if ($LASTEXITCODE -eq 0) { $listo = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $listo) { Fallar "la base $($par[0]) no respondió a tiempo." }
}
# La primera vez, PostgreSQL arranca, crea la base y se reinicia: se espera a que la base analítica exista.
for ($i = 0; $i -lt 30; $i++) {
    if ((Consulta "db_django" $whUser "postgres" "select count(*) from pg_database where datname='$whDb'") -eq "1") { break }
    Start-Sleep -Seconds 2
}
Start-Sleep -Seconds 3

# --- 3. Revisar si ya hay datos ----------------------------------------------
$existeOdoo = Consulta "db_odoo" $odooUser "postgres" "select count(*) from pg_database where datname='$odooDb'"
$existeWh = Consulta "db_django" $whUser "postgres" "select count(*) from pg_database where datname='$whDb'"
$tablasWh = "0"
if ($existeWh -eq "1") { $tablasWh = Consulta "db_django" $whUser $whDb "select count(*) from information_schema.tables where table_schema='public'" }

if (($existeOdoo -eq "1" -or $tablasWh -ne "0") -and -not $Forzar) {
    Fallar "ya hay datos (Odoo: $odooDb existe=$existeOdoo; analítica: $tablasWh tablas). No se tocó nada. Usa -Forzar para BORRARLOS y reemplazarlos."
}

# --- 4. Base de Odoo ---------------------------------------------------------
Paso "Restaurando la base de Odoo ($odooDb)"
Compose @("stop", "odoo") -PermitirFallo | Out-Null
Compose @("cp", (Join-Path $Carpeta "odoo_proyectoDB.dump"), "db_odoo:/tmp/odoo.dump") | Out-Null
Compose @("exec", "-T", "db_odoo", "dropdb", "-U", $odooUser, "--if-exists", "--force", $odooDb) | Out-Null
Compose @("exec", "-T", "db_odoo", "createdb", "-U", $odooUser, "-O", $odooUser, $odooDb) | Out-Null
$r = Compose @("exec", "-T", "db_odoo", "pg_restore", "-U", $odooUser, "-d", $odooDb, "--no-owner", "--role=$odooUser", "/tmp/odoo.dump") -PermitirFallo
if ($r -ne 0) { Write-Host "Aviso: pg_restore informó advertencias en Odoo (revisa arriba)." -ForegroundColor Yellow }
Compose @("exec", "-T", "db_odoo", "rm", "-f", "/tmp/odoo.dump") | Out-Null

# --- 5. Archivos de Odoo (filestore) -----------------------------------------
Paso "Restaurando los archivos de Odoo"
Compose @("up", "-d", "odoo") | Out-Null
Compose @("cp", (Join-Path $Carpeta "odoo_filestore.tar.gz"), "odoo:/tmp/filestore.tar.gz") | Out-Null
Compose @("exec", "-T", "odoo", "sh", "-c", "mkdir -p /var/lib/odoo/filestore && rm -rf /var/lib/odoo/filestore/$odooDb && tar -xzf /tmp/filestore.tar.gz -C /var/lib/odoo/filestore") | Out-Null
Compose @("exec", "-T", "-u", "root", "odoo", "sh", "-c", "chown -R odoo:odoo /var/lib/odoo/filestore && rm -f /tmp/filestore.tar.gz") | Out-Null
Compose @("restart", "odoo") | Out-Null

# --- 6. Base analítica -------------------------------------------------------
Paso "Restaurando la base analítica ($whDb)"
Compose @("cp", (Join-Path $Carpeta "django_warehouse.dump"), "db_django:/tmp/warehouse.dump") | Out-Null
Compose @("exec", "-T", "db_django", "dropdb", "-U", $whUser, "--if-exists", "--force", $whDb) | Out-Null
Compose @("exec", "-T", "db_django", "createdb", "-U", $whUser, "-O", $whUser, $whDb) | Out-Null
$r = Compose @("exec", "-T", "db_django", "pg_restore", "-U", $whUser, "-d", $whDb, "--no-owner", "--role=$whUser", "/tmp/warehouse.dump") -PermitirFallo
if ($r -ne 0) { Write-Host "Aviso: pg_restore informó advertencias en la base analítica (revisa arriba)." -ForegroundColor Yellow }
Compose @("exec", "-T", "db_django", "rm", "-f", "/tmp/warehouse.dump") | Out-Null

# --- 7. Resumen --------------------------------------------------------------
Paso "Listo"
$ventas = Consulta "db_django" $whUser $whDb "select count(*) from fact_venta"
$pedidos = Consulta "db_odoo" $odooUser $odooDb "select count(*) from pos_order"
Write-Host "Base analítica: $ventas ventas.  Odoo: $pedidos pedidos del POS."
Write-Host "Odoo:   http://localhost:8019"
Write-Host "Django: venv\Scripts\python.exe manage.py migrate  y luego  venv\Scripts\python.exe manage.py runserver"
