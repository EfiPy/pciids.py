@echo off
pushd "%~dp0pciids" || exit /b 1
git pull || (popd & exit /b 1)
popd
python "%~dp0PciIdsParser.py"
