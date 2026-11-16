# Build HalfDoom3-Setup.exe from this tree. Needs VS2019, CMake, Python with pyinstaller, numpy, pillow, imageio-ffmpeg
# and the dhewm3 Windows libraries (https://github.com/dhewm/dhewm3-libs).
# Usage: build_setup.ps1 -Libs <dhewm3-libs\x86_64-w64-mingw32> [-Build <dir>]
param(
    [Parameter(Mandatory = $true)][string]$Libs,
    [string]$Build = (Join-Path $env:TEMP 'd3inhl2_build'),
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$l = $Libs -replace '\\', '/'
cmake -S "$root\engine\neo" -B "$Build\engine" -G "Visual Studio 16 2019" -A x64 "-DDHEWM3LIBS=$l" -DTOOLS=OFF -DDEDICATED=OFF -DBASE=OFF -DD3XP=OFF "-DCURL_INCLUDE_DIR=$l/include" "-DCURL_LIBRARY_RELEASE=$l/lib/libcurl.lib" "-DOPENAL_INCLUDE_DIR=$l/include/AL" "-DOPENAL_LIBRARY=$l/lib/OpenAL32.lib" "-DSDL2_INCLUDE_DIR=$l/include/SDL2" "-DSDL2_LIBRARY=$l/lib/SDL2.lib"
cmake --build "$Build\engine" --config Release -- /m /v:minimal
cmake -S "$root\mod" -B "$Build\mod" -G "Visual Studio 16 2019" -A x64 -DBASE_NAME=d3hl2 -DD3XP=OFF
cmake --build "$Build\mod" --config Release -- /m /v:minimal

$payload = "$Build\payload"
Remove-Item -Recurse -Force $payload -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$payload\game" | Out-Null
Copy-Item "$Build\engine\Release\dhewm3.exe" "$payload\game\HalfDoom3.exe"
Copy-Item "$Build\mod\Release\d3hl2.dll" "$payload\game"
foreach ($d in 'SDL2.dll', 'OpenAL32.dll', 'libcurl-4.dll') {
    Copy-Item (Get-ChildItem $Libs -Recurse -Filter $d | Select-Object -First 1).FullName "$payload\game"
}
# the launcher goes into the install next to the game
Push-Location $PSScriptRoot
& $Python -m PyInstaller --noconfirm --onefile --windowed --name HalfDoom3Launcher --icon "$PSScriptRoot\art\icon.ico" --distpath "$payload\game" --workpath "$Build\pyl" --specpath "$Build\pyl" `
    --add-data "$PSScriptRoot\art;art" launcher.py
Pop-Location
$ffmpeg = & $Python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
Copy-Item $ffmpeg "$payload\ffmpeg.exe"

Push-Location $PSScriptRoot
& $Python -m PyInstaller --noconfirm --onefile --windowed --name HalfDoom3-Setup --icon "$PSScriptRoot\art\icon.ico" --distpath "$root\dist" --workpath "$Build\pyi" --specpath "$Build\pyi" `
    --add-data "$payload;payload" --add-data "$PSScriptRoot\art;art" --add-data "$root\data;data" --add-data "$root\thirdparty;thirdparty" --add-data "$root\tools;tools" --paths "$root\tools" `
    --hidden-import numpy --hidden-import PIL.ImageFont --hidden-import PIL.ImageFilter --hidden-import PIL.ImageDraw `
    install.py
Pop-Location
Get-Item "$root\dist\HalfDoom3-Setup.exe" | Select-Object Name, Length
