# manifestbro

the bros save the day again


## prerequisites

- webos 5.3.0 to webos 11.2.0. Doesn't work with webos 7.6.0-1902 (firmware 04.60.92).
- windows, linux, mac or android computer
- TV connected to the same local network as your computer. 


## usage (windows)

find the green `code` button here on github -> press `download zip` + unzip the archive.

then run `manifestbro-windows.bat` and then accept a pairing prompt on your TV. That's all.

If you have python 3.8+ installed on the system, it will use your system python, else it will download portable python from the official python.org site. It will also open the incoming 50000/TCP firewall rule for you while the script runs and will clean it up afterwards (that is why the bat script will ask you for admin access).


## usage (android)

install termux from f-droid and not from google play store, then

```bash
pkg install -y python git
git clone https://github.com/slatinsky/manifestbro.git
cd manifestbro
python3 manifestbro.py
```

then accept a pairing prompt on your TV. That's all.

## usage (linux, mac)

install python3 and git using your system package manager, then

```bash
git clone https://github.com/slatinsky/manifestbro.git
cd manifestbro
python3 manifestbro.py
```

then accept a pairing prompt on your TV. That's all.


## how it works

the script automatically finds your TV on your local network via SSDP, connects to it via SSAP, elevates to root and installs homebrew channel.

if any autodetection fails, you can override it with cli params like in this example:
```bash
python3 manifestbro.py --local-ip 192.168.77.167 --local-port 50000 --tv-ip 192.168.77.113
```

