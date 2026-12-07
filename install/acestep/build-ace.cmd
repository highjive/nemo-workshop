@echo off
rem Build the Composer's engine (acestep.cpp: ace-lm, ace-synth) on Windows,
rem for the CPU, pinned: the Windows counterpart of install/linux/build-ace.sh.
rem The author's Windows builds carry no published hash, so Nemo builds its own.
rem
rem   build-ace.cmd [PREFIX]     installs PREFIX\tools\acestep\bin (C:\Nemo)
rem
rem Needs git, cmake, ninja and the Visual C++ Build Tools ("Desktop development
rem with C++"); nothing is installed by this script. The commit and the ggml
rem submodule's are nemo/composer.py's ENGINE_COMMIT and GGML_COMMIT (a test
rem holds the three files together). threads.patch, beside this file, lets
rem Nemo set the thread count (ACE_THREADS): the engine's own choice is half
rem the logical CPUs, one thread on a two-core Pentium without SMT.
rem Every CPU generation's ggml-cpu-*.dll is built and the best is picked when
rem it runs (sse42 on a CPU without AVX).
setlocal
set COMMIT=973517be024ff8b6bbd50e0adc9e308ab2ed71b3
set GGML=ef4555b7aede4467a5de803b103615e0a5f30dd8
set PREFIX=%~1
if "%PREFIX%"=="" set PREFIX=C:\Nemo
set HERE=%~dp0
set SRC=%TEMP%\nemo-acestep
set VCVARS=
for %%V in (18 2022 2019) do for %%E in (BuildTools Community Professional Enterprise) do (
    if exist "C:\Program Files (x86)\Microsoft Visual Studio\%%V\%%E\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\%%V\%%E\VC\Auxiliary\Build\vcvars64.bat"
    if exist "C:\Program Files\Microsoft Visual Studio\%%V\%%E\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=C:\Program Files\Microsoft Visual Studio\%%V\%%E\VC\Auxiliary\Build\vcvars64.bat"
)
if "%VCVARS%"=="" (
    echo The Visual C++ Build Tools were not found: install "Desktop development with C++" first.
    exit /b 1
)
call "%VCVARS%" >nul
if exist "%SRC%" rd /s /q "%SRC%"
git clone --quiet https://github.com/ServeurpersoCom/acestep.cpp "%SRC%" || exit /b 1
git -C "%SRC%" checkout --quiet %COMMIT% || exit /b 1
git -C "%SRC%" submodule update --init --quiet ggml || exit /b 1
for /f %%H in ('git -C "%SRC%\ggml" rev-parse HEAD') do if not "%%H"=="%GGML%" (
    echo ggml is %%H, not the pinned %GGML%: not building it
    exit /b 1
)
git -C "%SRC%" apply "%HERE%threads.patch" || exit /b 1
cmake -S "%SRC%" -B "%SRC%\build" -G "Ninja Multi-Config" -DGGML_CPU_ALL_VARIANTS=ON -DGGML_BACKEND_DL=ON || exit /b 1
cmake --build "%SRC%\build" --config Release || exit /b 1
set OUT=%PREFIX%\tools\acestep\bin
if not exist "%OUT%" mkdir "%OUT%"
copy /y "%SRC%\build\Release\ace-lm.exe" "%OUT%" >nul || exit /b 1
copy /y "%SRC%\build\Release\ace-synth.exe" "%OUT%" >nul || exit /b 1
copy /y "%SRC%\build\Release\*.dll" "%OUT%" >nul || exit /b 1
echo %COMMIT%> "%OUT%\build.txt"
rem --help exits 1; a crash's code can be negative, so its words are looked for.
"%OUT%\ace-lm.exe" --help 2>&1 | findstr /c:"Usage" >nul || (
    echo ace-lm was built but does not start on this computer
    exit /b 1
)
echo acestep.cpp %COMMIT% installed in %OUT%
rd /s /q "%SRC%"
