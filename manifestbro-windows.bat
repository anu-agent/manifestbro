@echo off
rem a wrapper for windows users to easily run the python script just by double clicking this bat file

rem it first tries to run manifestbro.py with system installed python 3.7+.
rem if python 3.7+ is not installed on the system, it downloads and uses a portable version from the official python.org site.
rem elevates to admin to temporarily open 50000/TCP in the Windows firewall (it adds incomming firewall rule named "manifestbro")
rem the firewall rule is removed when this script exits, even if you close the window or press ctrl+c (a hidden watchdog process takes care of that)


rem fltmc command refuses to run without admin, so it is a perfect way to detect if we have admin or not
rem the space after %* is needed because powerShell refuses to run with an empty argument list.
fltmc >nul 2>&1 || (
    
    powershell -NoProfile -Command "Start-Process -Verb RunAs '%~f0' '%* '" || pause
    exit /b
)

cd /d "%~dp0"

rem allow incoming TCP port 50000
netsh advfirewall firewall delete rule name=manifestbro >nul
netsh advfirewall firewall add rule name=manifestbro dir=in action=allow protocol=TCP localport=50000 >nul


rem this part is ugly, but necessary if we don't want to leave opened port 50000 in the firewall if the user closes the batch window before it finishes cleanly
rem a batch file cannot react to its window being closed, so we will start a hidden watchdog in its own console (closing this window does not kill it)
rem it will wait until this cmd.exe exits (which handles all the cases such as ctrl+c, closed window, crash or a clean exit) and then it removes the firewall rule
rem the parent of this powershell process is the cmd.exe running this script
powershell -NoProfile -Command "$cmd = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $PID)).ParentProcessId; Start-Process powershell -WindowStyle Hidden -ArgumentList ('-NoProfile -Command Wait-Process -Id ' + $cmd + '; netsh advfirewall firewall delete rule name=manifestbro')"

rem do we have python3.7+ on the system? If yes, let's use that one
for %%P in (python py) do (
    %%P -c "import sys; sys.exit(sys.version_info < (3, 7))" 2>nul && (
        %%P manifestbro.py %*
        goto end
    )
)

rem otherwise download a portable python to the "python" folder next to the script, which the user can delete after the use by deleting the entire manifestbro folder. Becaue we don't want to install additional stuff to the users computer if we don't need to.
if not exist python\python.exe (
    echo Python 3.7+ not found. Downloading portable Python from python.org...
    curl -fL -o python.zip https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip || goto failed
    powershell -NoProfile -Command "Expand-Archive -Force python.zip python" || goto failed
    del python.zip

    rem this should not be needed (because we should trust the official python.org site), but we can check that the python.exe is signed by the Python Software Foundation to prevent supply chain attacks (and it is just a single line of code to check this)
    powershell -NoProfile -Command "$sig = Get-AuthenticodeSignature python\python.exe; if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike '*Python Software Foundation*') { exit 1 }" || (
        rmdir /s /q python
        goto failed
    )
)
python\python.exe manifestbro.py %*
goto end

:failed
echo Failed to download or verify portable Python.

:end
rem watchdog would remove the firewall rule after the user sends presses any key to continue. But what if the user never closes the window and his PC crashes? (yeah, very unlikely, but it is just a single line of code to handle this case). So remove the firewall rule right away, not after exiting the cmd.exe window
netsh advfirewall firewall delete rule name=manifestbro >nul
pause
