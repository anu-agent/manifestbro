# manifestbro

the bros save the day again


## prerequisites

setup [developer mode](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app) on your webos TV on version 11.2.0 and enable key server in devmode app and keep devmode opened on the TV in the foreground



## usage (windows)

find the green `code` button here on github -> press `download zip` + unzip the archive.

then run `manifestbro-windows.bat` and when asked, type your devmode passphrase you see displayed on the TV. That's all.

If you have python 3.7+ installed on the system, it will use your system python, else it will download portable python from the official python.org site. It will also open the incomming 50000/TCP firewall rule for you while the script runs and will clean it up afterwards (that is why the bat script will ask you for admin access).


## usage (termux)

install termux from f-droid and not from google play store, then

```bash
pkg install -y python git openssh
git clone https://github.com/slatinsky/manifestbro.git
cd manifestbro
python3 manifestbro.py
```

and type your devmode passphrase. That's all.

## usage (linux, mac)

install python3 and git using your system package manager, then

```bash
git clone https://github.com/slatinsky/manifestbro.git
cd manifestbro
python3 manifestbro.py
```

and type your devmode passphrase. That's all.


## how it works

the script automatically finds your TV on your local network via SSDP, asks you for a developer mode passphrase, elevates to root and installs homebrew channel.

if any autodetection fails, you can override it with cli params like in this example:
```bash
python3 manifestbro.py --local-ip 192.168.77.167 --local-port 50000 --tv-ip 192.168.77.113 --passphrase 5E91CB
```

