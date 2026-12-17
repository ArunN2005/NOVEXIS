# Minimal static file server for the NOVEXIS project (no install needed).
# Serves this folder at http://localhost:8080/  - close the window to stop it.
param([int]$Port = 8080)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$types = @{ '.html'='text/html; charset=utf-8'; '.js'='text/javascript; charset=utf-8'; '.mjs'='text/javascript; charset=utf-8';
  '.css'='text/css; charset=utf-8'; '.json'='application/json'; '.svg'='image/svg+xml'; '.png'='image/png'; '.jpg'='image/jpeg';
  '.jpeg'='image/jpeg'; '.webp'='image/webp'; '.glb'='model/gltf-binary'; '.gltf'='model/gltf+json'; '.bin'='application/octet-stream';
  '.wasm'='application/wasm'; '.ico'='image/x-icon' }
$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add("http://localhost:$Port/")
$listener.Start()
Write-Host "NOVEXIS server running:  http://localhost:$Port/" -ForegroundColor Cyan
Write-Host "Serving: $root"
Write-Host "Close this window to stop."
while ($listener.IsListening) {
  $ctx = $listener.GetContext(); $req = $ctx.Request; $res = $ctx.Response
  try {
    $rel = [Uri]::UnescapeDataString($req.Url.AbsolutePath.TrimStart('/'))
    if ($rel -eq '') { $rel = 'index.html' }
    $path = [IO.Path]::GetFullPath((Join-Path $root $rel))
    if (-not $path.StartsWith($root, [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path $path -PathType Leaf)) {
      $res.StatusCode = 404; $b = [Text.Encoding]::UTF8.GetBytes('Not found'); $res.OutputStream.Write($b, 0, $b.Length)
    } else {
      $ext = [IO.Path]::GetExtension($path).ToLower()
      $res.ContentType = if ($types.ContainsKey($ext)) { $types[$ext] } else { 'application/octet-stream' }
      $res.Headers.Add('Cache-Control', 'no-cache')
      $fs = [IO.File]::OpenRead($path); $res.ContentLength64 = $fs.Length
      try { $fs.CopyTo($res.OutputStream, 1048576) } finally { $fs.Close() }
      Write-Host ("{0}  {1}" -f $req.HttpMethod, $req.Url.AbsolutePath)
    }
  } catch { Write-Host "Error: $_" -ForegroundColor Yellow }
  finally { try { $res.OutputStream.Close() } catch {} }
}
