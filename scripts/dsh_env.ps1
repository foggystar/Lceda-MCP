# Dot-source with -Prepare once, then without it in new PowerShell processes.
# Keep optional Python and Node dependencies outside the installed plugin.
param([switch]$Prepare)

& {
    $ErrorActionPreference = 'Stop'
    $root = Split-Path -Parent $PSScriptRoot
    $homeDir = if ($env:DSH_HOME) { $env:DSH_HOME } else { Join-Path $HOME '.dsh' }
    $cache = Join-Path $homeDir 'cache/dsh-lceda'
    $sdk = Join-Path $root 'runtime/mcp-1.30.0'
    $lockHash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $sdk 'package-lock.json')).Hash
    $requirements = Join-Path $root 'requirements.txt'
    $pythonHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $requirements).Hash
    $nodeDir = Join-Path $cache ("sdk-" + $lockHash.Substring(0, 16))
    $venv = Join-Path $cache ("venv-" + $pythonHash.Substring(0, 16))
    $python = Join-Path $venv 'Scripts/python.exe'
    $sdkFile = Join-Path $nodeDir 'package.json'
    if ($Prepare) {
        [void][System.IO.Directory]::CreateDirectory($cache)
        if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
            if (Get-Command uv -ErrorAction SilentlyContinue) {
                uv venv --python 3.13 $venv
            } else {
                python -m venv $venv
            }
            if ($LASTEXITCODE) { throw 'Could not create the Python environment' }
        }
        if (Get-Command uv -ErrorAction SilentlyContinue) {
            uv pip install --python $python -r $requirements
        } else {
            & $python -m pip install -r $requirements
        }
        if ($LASTEXITCODE) { throw 'Could not install Python dependencies' }
        if (-not (Test-Path -LiteralPath (Join-Path $nodeDir 'node_modules/@modelcontextprotocol/sdk/package.json'))) {
            [void][System.IO.Directory]::CreateDirectory($nodeDir)
            foreach ($name in 'package.json','package-lock.json') {
                Copy-Item -LiteralPath (Join-Path $sdk $name) -Destination $nodeDir
            }
            npm.cmd ci --prefix $nodeDir --ignore-scripts --no-fund --no-audit
            if ($LASTEXITCODE) { throw 'Could not install the MCP SDK' }
        }
    }
    if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
        -not (Test-Path -LiteralPath $sdkFile -PathType Leaf)) {
        throw 'Run scripts/dsh_env.ps1 -Prepare before using local scripts.'
    }
    & $python -B -c "import sys,numpy,shapely; assert sys.version_info >= (3,11)"
    if ($LASTEXITCODE) { throw 'Python 3.11+, NumPy and Shapely are required' }
    node -e "const r = require('node:module').createRequire(process.argv[1]); r('@modelcontextprotocol/sdk/client/index.js'); r('@modelcontextprotocol/sdk/client/stdio.js')" $sdkFile
    if ($LASTEXITCODE) { throw 'Missing SDK, rerun with -Prepare' }
    $env:LCEDA_PYTHON = $python
    $env:LCEDA_MCP_PACKAGE = $sdkFile
    $env:LCEDA_LIBRARY_HOME = Join-Path $cache 'libraries'
    Write-Output 'DSH local script environment is ready in this PowerShell session.'
}
