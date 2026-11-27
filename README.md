# manifestbro

the bros save the day again


## prerequisites

- installed python3 (at least python3.7) on your computer (works on windows 10/11, linux, mac, or android (fdroid termux))
- webos 26 tv, developer mode enabled, key server turned on in devmode app and devmode opened in the foreground
- computer connected to the same local network as your TV, incoming 50000/TCP unblocked in pc firewall settings


## usage

```bash
git clone https://github.com/slatinsky/manifestbro.git  ## or code -> download zip + unzip it
cd manifestbro
python3 manifestbro.py
```

the script automatically finds your TV on your local network via SSDP, asks you for a developer mode passphrase, elevates to root and installs homebrew channel.

if any autodetection logic fails, you can manually specify everything needed via CLI params, but in almost all the cases this should not be needed (example):
```bash
python3 manifestbro.py --local-ip 192.168.77.167 --local-port 50000 --tv-ip 192.168.77.113 --passphrase 5E91CB
```

