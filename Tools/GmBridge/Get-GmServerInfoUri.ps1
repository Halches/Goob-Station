function Get-GmServerInfoUri {
    param([Parameter(Mandatory)] [uri] $Address)
    if ($Address.Scheme -notin @('ss14','ss14s')) { throw 'Use ss14:// or ss14s://.' }
    $secure = $Address.Scheme -eq 'ss14s'
    $port = if ($Address.Port -gt 0) { $Address.Port } elseif ($secure) { 443 } else { 1212 }
    $scheme = if ($secure) { 'https' } else { 'http' }
    $path = $Address.AbsolutePath.TrimEnd('/') + '/info'
    return [uriBuilder]::new($scheme,$Address.Host,$port,$path).Uri
}
