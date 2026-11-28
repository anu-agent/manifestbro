#!/usr/bin/env python3

## Launch a website on your webos TV using tinybrowser, the easy way
##
## store your webpage in folder named "webroot" next to this script
##
## Needs Python 3 + SSH OS command. (SSH command should be already included in Windows 10/11, macOS and Linux)
## On termux first run "pkg install python openssh"
##
## Usage: python3 manifestbro.py [--passphrase 5E91CB] [--local-ip 192.168.77.167] [--local-port 50000] [--tv-ip 192.168.77.113]
##
## Help
## python3 manifestbro.py --help
##
## Usage examples (all parameters are optional)
## python3 manifestbro.py
## python3 manifestbro.py --passphrase 5E91CB
## python3 manifestbro.py --tv-ip 192.168.77.113
## python3 manifestbro.py --tv-ip 192.168.77.113 --passphrase 5E91CB
## python3 manifestbro.py --local-ip 192.168.77.167 --local-port 50000 --tv-ip 192.168.77.113 --passphrase 5E91CB
##
## made by Slada

import argparse, atexit, http.client, http.server, json, os, shutil, socket, struct, subprocess, sys, tempfile, threading, urllib.parse, urllib.request

local_port = 50000             # port which the TV will use to connect back (change using --port 50000 param)

## optional command line params. Nothing set = find the TV via SSDP and ask for the passphrase
parser = argparse.ArgumentParser(description="Launch a website on your webos TV using tinybrowser, the easy way")
parser.add_argument("--local-ip", help="IP of this computer which the TV will use to connect back (default: autodetect)")
parser.add_argument("--local-port", type=int, default=local_port, help=f"port which the TV will use to connect back (default: {local_port})")
parser.add_argument("--tv-ip", help="IP of your TV (default: finds it via SSDP)")
parser.add_argument("--passphrase", help="passphrase from the devmode app")
args = parser.parse_args()
if not 0 < args.local_port < 65536:
    parser.error(f"--local-port must be between 1 and 65535, not {args.local_port}")
local_port = args.local_port

## we need the OS ssh + ssh-keygen commands, so check for them first (better than to find out that we don't have ssh available in the middle of the program)
missing_commands = [command for command in ("ssh", "ssh-keygen") if not shutil.which(command)]
if missing_commands:
    if "com.termux" in sys.prefix:
        how_to_install = 'run "pkg install openssh -y"'
    elif os.name == "nt":
        how_to_install = 'add "OpenSSH Client" in Settings -> Optional features, then open a new terminal'
    else:
        how_to_install = 'install the OpenSSH client using your package manager (for example "sudo apt install openssh-client")'
    what_is_missing = "ssh and ssh-keygen commands are" if len(missing_commands) == 2 else f"{missing_commands[0]} command is"
    sys.exit(f"the {what_is_missing} missing (this program needs them to talk to the TV).\nTo fix it, {how_to_install} and run this again.")


## dependencies we fetch from the webosbrew org github repo if we don't have them yet
downloads = {
    "webroot/assets/telnetd": "https://raw.githubusercontent.com/webosbrew/webos-homebrew-channel/main/services/bin/telnetd",
    "webroot/assets/hbc.ipk": "https://github.com/webosbrew/webos-homebrew-channel/releases/download/v0.8.0/org.webosbrew.hbchannel_0.8.0_all.ipk",
}

## check that we have all these required files
required_files = [
    "webroot/index.html",
    "webroot/assets/autoroot.sh",
    "webroot/assets/hbc.ipk",
    "webroot/assets/install-hbchannel.sh",
    "webroot/assets/install.manifest.json",
    "webroot/assets/install.service",
    "webroot/assets/telnetd",
]

## download hbc.ipk and telnetd dependencies
## a bit of boilerplate, becase we would like to keep this code without external dependencies (requests)
script_dir = os.path.dirname(os.path.abspath(__file__))
for rel_path, url in downloads.items():
    full_path = os.path.join(script_dir, *rel_path.split("/"))
    if os.path.isfile(full_path):
        continue  ## already downloaded
    print(f"downloading {rel_path} from {url}")
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    tmp_path = full_path + ".part"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
        with open(tmp_path, "wb") as f:
            f.write(data)
        os.replace(tmp_path, full_path)  ## name the file without .part only after the download
    except (OSError, http.client.HTTPException) as error:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)  ## delete partial .part file on error
        sys.exit(f"could not download {rel_path} from {url}: {error}\ndownload it yourself and put it at {full_path}")

## make sure no required file is now missing
missing = [rel_path for rel_path in required_files if not os.path.isfile(os.path.join(script_dir, *rel_path.split("/")))]
if missing:
    sys.exit("these required files are missing:\n  " + "\n  ".join(missing) +
             "\nput your webpage at webroot/index.html, and keep the webroot/assets files next to it.")


## handle windows weirdness with ANSI colors
if os.name == "nt":
    os.system("")  ## turns on ANSI colors in cmd.exe
sys.stdout.reconfigure(errors="replace")  ## just in case - ignore cp1252 enc errors (on windows) if stdout is redirected istead of crashing (but we are not sending emojis, so this should not be needed)

def gray(text):
    return f"\033[90m{text}\033[0m"

def red(text):
    return f"\033[91m{text}\033[0m"

def orange(text):
    return f"\033[38;5;208m{text}\033[0m"



## configure static fileserver (serving from webroot folder next to this python file)
webroot = os.path.join(script_dir, "webroot")
os.chdir(webroot)
http.server.ThreadingHTTPServer.request_queue_size = 128  ## keep 128 requests in the queue just in case the default 5 wound not be enough

page_is_done = threading.Event()  ## the page asked us to quit (see /exit below), so the main thread can stop waiting

class RequestHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)

        ## after rooting is completed, we will auto close the server, so the user does't have to CTRL+C
        if url.path == "/exit":
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            print("bye", flush=True)
            page_is_done.set()
            return

        if url.path != "/log":
            return super().do_GET()

        ## print messages from the page's /log?m=... nicely (decoded and in gray)
        for message in urllib.parse.parse_qs(url.query, keep_blank_values=True).get("m", []):
            print(gray(f"[page] {message}"), flush=True)
        self.send_response(204)                        ## make the requester happy with nice 204 status code
        self.send_header("Cache-Control", "no-store")  ## no cache, if the sender page would want to send the same msg twice
        self.end_headers()

    def log_request(self, code="-", size="-"):
        if urllib.parse.urlsplit(self.path).path != "/log":  ## we already printed log msg nicely, so don't print it again
            super().log_request(code, size)

http.server.ThreadingHTTPServer.allow_reuse_address = os.name != "nt"  ## handle windows weirdness
try:
    http_server = http.server.ThreadingHTTPServer(("", local_port), RequestHandler)
except OSError as error:
    ## tell the user nicely that the port is already taken in this castle
    sys.exit(f"port {local_port} is already used by another program: {error}\n"
             f"pick another one with --local-port and allow it in the firewall if you use one. Or close the program that listens on {local_port} ")

## answer the TV in the background from now on, so we never have to think about it again
## (the TV connects back to us while we are still busy with ssh - the curl firewall check and the page load itself)
## daemon = this thread will not keep the program alive once the main thread is done. (we are sleeping at the end of this file)
threading.Thread(target=http_server.serve_forever, daemon=True).start()

## search for tvs with SSDP (if --tv-ip is not set)
found_ips = []
if args.tv_ip:
    print(f"using TV IP {args.tv_ip} from the command line, skipping SSDP discovery")
    found_ips.append(args.tv_ip)
else:
    print("discovering TVs via SSDP")
    finder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    finder.settimeout(1)  ## one second for the replies shall be enough for MX: 1

    ## broadcast to all the adapters, not only to the default one
    ## this it a messy logic, because we want to support all the platforms
    ## 0.0.0.0 = the default adapter, works everywhere. Finding the others differs from platform to platform
    adapters = [("default", socket.inet_aton("0.0.0.0"))]  ## (name for the messages, value for IP_MULTICAST_IF)
    if sys.platform in ("linux", "android", "darwin"):
        ## linux+mac - pick the adapters by index (struct ip_mreqn)
        try:
            adapters += [(name, struct.pack("=8xi", index)) for index, name in socket.if_nameindex()]
        except OSError as error:
            ## android 11+ (termux) doesn't allow apps to list the adapters - PermissionError: [Errno 13]
            print(gray(f"can't list the adapters ({error}), sending SSDP discovery message only via the default adapter"))
    else:
        ## for windows (and only windows) the hostname resolves to the IPs of all the adapters
        ## (it could work on non-debian linux distros too, but the method above is more reliable on them)
        ## (for linux the hostname often resolves only to loopback (127.0.1.1 on debian/ubuntu))
        ## (on mac it may not resolve at all)
        try:
            adapters += [(ip, socket.inet_aton(ip)) for ip in socket.gethostbyname_ex(socket.gethostname())[2]]
        except OSError:
            pass  ## the hostname doesn't resolve, 0.0.0.0 fallback should "save" us
    for name, adapter in adapters:
        try:
            print(gray(f"sending SSDP discovery message via adapter {name}"))
            finder.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, adapter)
            finder.sendto(b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\n'
                          b'ST: urn:lge-com:service:webos-second-screen:1\r\n\r\n', ("239.255.255.250", 1900))
        except OSError as error:  ## this adapter can't send multicast, never mind
            print(gray(f"skipping SSDP discovery via adapter {name} because of error {error}"))
    while True:
        try:
            ip = finder.recvfrom(1024)[1][0]
        except socket.timeout:
            break  ## no more answers
        if ip not in found_ips:    ## TVs reply multiple times (dedupe them)
            found_ips.append(ip)
        # else:
        #     print(f"TV {ip} replied again")

    ## SSDP found nothing (router blocks multicast?, VPN?, mystery issue?), so ask the user for the IP, like we ask them for the passphrase
    if not found_ips:
        print("No LG TVs found via SSDP. Is the TV on? Is it connected to the same network as your computer? VPN turned off?")
    while not found_ips:
        try:
            typed_ip = input("type TV IP here (from settings->system->network) and press enter: ").strip()
        except (KeyboardInterrupt, EOFError):  ## nicer msg on ctrl+c / ctrl+d / ctrl+z+enter on win
            sys.exit("\nno TV IP entered, bye")
        if typed_ip:  ## just enter = ask again
            found_ips.append(typed_ip)

## collect the SSH key of every TV that has the devmode key server on (the keys are locked with each TV's passphrase)
## we will then ask the user for a passphrase and it should match one of the TV to which then we will connect to as a prisoner (it is very unlikely that two TVs with keyserver on and on the same LAN network will have the same passphrase)
tv_keys = {}  ## map TV IP -> locked SSH key
for ip in found_ips:
    try:
        tv_keys[ip] = urllib.request.urlopen(f"http://{ip}:9991/webos_rsa", timeout=2).read()
        print(f"{ip} is LG TV with devmode key server on")
    except (OSError, http.client.HTTPException):  ## HTTPException = typo in the IP, like a space in the middle
        print(f"for {ip} devmode key server is off or not reachable, skipping")

## early exit if nothing found
if not tv_keys:
    sys.exit("No LG TV is ready. Turn on Key Server in the Developer Mode app on the TV and run this again.")

## temp file for the key on the filesystem
key_file, key_path = tempfile.mkstemp()
os.close(key_file)

## cleanup the SSH key at program exit for security reasons
def remove_key():
    if os.path.exists(key_path):
        os.remove(key_path)
atexit.register(remove_key)

if os.name == "nt":  ## windows ssh refuses the key if anyone else has access to it (files in TEMP may inherit permissions of other users), so fix that
    subprocess.run(["icacls", key_path, "/inheritance:r", "/grant:r", f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}:F"],
                   stdout=subprocess.DEVNULL)

## only now ask for the passphrase, and then connect to TV if we could unlock that key
tv_ip = None
passphrase = args.passphrase  ## use --passphrase from the command line (if set)
while not tv_ip:
    if not passphrase:
        try:
            passphrase = input("type passphrase here (from TV devmode app) and press enter: ").strip()
        except (KeyboardInterrupt, EOFError):  ## nicer msg on ctrl+c / ctrl+d / ctrl+z+enter on win
            sys.exit("\nno passphrase entered, bye")
    for ip, locked_key in tv_keys.items():
        for attempt in {passphrase, passphrase.upper()}:  ## as typed, and uppercased (in case it was typed in lowercase)
            with open(key_path, "wb") as f:
                f.write(locked_key)
            if subprocess.run(["ssh-keygen", "-q", "-p", "-P", attempt, "-N", "", "-f", key_path],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                print(f"passphrase {attempt} matches for {ip}")
                tv_ip = ip
                break
        if tv_ip:
            break
    if not tv_ip:
        print(f"passphrase {passphrase} does not match any TV, try again")
        passphrase = None  ## so we ask next time, even when the wrong one came from --passphrase

## we got here, so we found the TV and the passphrase matches. But where should the TV connect back to?
if args.local_ip:
    my_ip = args.local_ip
    print(f"using my IP {my_ip} from the command line, skipping autodetection")
else:
    ## let's be lazy and fake that we are about to send UDP to the TV (we won't actually send it), the OS will tell us the correct IP we would send it from
    ## we are assuming here that no NAT is between us and the TV, which will be the most common case for the users
    udp_faker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_faker.connect((tv_ip, 80))
    my_ip = udp_faker.getsockname()[0]
    print(f"my IP to connect to {tv_ip} is {my_ip}")
page_url = f"http://{my_ip}:{local_port}/index.html"

## this is just a small wrapper to run shell commands as prisoner on the TV
def run_on_tv(command, give_up_after=30):
    ssh = subprocess.Popen([
        "ssh", "-i", key_path, "-p", "9922", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",   ## /dev/null works on windows too, weird right?
        ## because the devmode on the TV runs very old OpenSSH 6.1p1 from 2012, we have to enable weak cyphers
        "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "PubkeyAcceptedKeyTypes=+ssh-rsa",
        ## timeout in case something fails:
        "-o", "ConnectTimeout=10",  ## the TV is off / wrong IP / firewalled (the connection never opens)
        "-o", "BatchMode=yes",      ## we don't like keyboard-interactive auth in scripts (especially when we keep stdin open)
        "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3",  ## the TV goes away mid-command (unplugged, sleep, wifi died)
        "prisoner@" + tv_ip, command,
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # stdin has to stay open, else that would cancel our luna-send-pub commands

    ## failsafe if the ssh hangs despite all those cli params we have passed above (this step should not be needed)
    ## we can simply block here, because the background thread keeps answering the TV while we wait
    try:
        ssh.wait(give_up_after)
    except subprocess.TimeoutExpired:
        ssh.kill()
        sys.exit(f"the TV {tv_ip} did not finish our command in {give_up_after} s, giving up: {command}")

    ## 255 = ssh itself gave up (not our command), print better error instead of returning an empty answer
    if ssh.returncode == 255:
        sys.exit(f"ssh could not talk to the TV {tv_ip}: {ssh.stderr.read().decode().strip()}")
    return ssh.stdout.read().decode()

## this will help us A LOT when someone tells us "it doesn't work"
info_request = json.dumps({"keys": ["modelName", "otaId", "firmwareVersion", "sdkVersion"]})
tv_info = json.loads(run_on_tv(f"/usr/bin/luna-send-pub -n 1 luna://com.webos.service.tv.systemproperty/getSystemInfo '{info_request}'") or "{}")
print(f"the TV {tv_ip} is {tv_info.get('modelName')} (otaId {tv_info.get('otaId')}, "
      f"firmware {tv_info.get('firmwareVersion')}, sdkVersion {tv_info.get('sdkVersion')})")


sdk_version_text = tv_info.get("sdkVersion")
try:
    sdk_version = tuple(int(part) for part in sdk_version_text.split("."))
except (AttributeError, ValueError):
    sdk_version = None  ## something is really wrong if we get here, but let's try to continue
if sdk_version is not None:
    if sdk_version < (11, 2, 0):  ## 11.0.0 and 11.1.0 are too old
        print(red(f"your TV is not on 11.2.0 (it is on {sdk_version_text}), this won't work for sure, but trying anyway"))
    elif sdk_version > (11, 2, 0):
        print(orange(f"this sdkVersion {sdk_version_text} was not tested (expect it to be patched), trying anyway"))
        


## let the TV download the page, to find out if a firewall would be a problem (and not tinybrowser)
print(f"checking that the TV can reach {page_url}")
http_status = run_on_tv("curl -s -m 5 -o /dev/null -w %{http_code} " + page_url)  # prints 000 if it can't connect
if http_status in ("000", ""):  ## 000 = curl could not connect, empty = curl didn't even run
    sys.exit(f"no, the TV {tv_ip} could not connect to http://{my_ip}:{local_port}. Check your firewall settings on this computer (allow incoming {local_port}/TCP)")
print(f"yes, the TV {tv_ip} can reach this computer on http://{my_ip}:{local_port}. Firewall allowed it")

## tell the TV to open our super special page in its tinybrowser
launch_request = json.dumps({"id": "com.webos.app.tinybrowser", "params": {"contentTarget": page_url}})
launch_reply = run_on_tv(f"/usr/bin/luna-send-pub -n 1 luna://com.webos.applicationManager/launch '{launch_request}'")

remove_key()  ## no more ssh, so no need to keep the key while we serve the page
if '"errorText":"not exist"' in launch_reply:
    sys.exit(f"ERROR: this TV doesn't have com.webos.app.tinybrowser :(. {launch_reply.strip()}")
if '"returnValue":true' not in launch_reply:
    sys.exit(f'I expected {{"returnValue":true}}. {launch_reply.strip()}')

print(f"opened {page_url} on the TV via tinybrowser. CTRL+C to exit")
try:
    ## the background thread does all the work now, we are just waiting here until the page says it is done
    ## we wait in short steps instead of one endless wait, because an endless one would not allow CTRL+C on windows
    while not page_is_done.wait(0.5):
        pass
except KeyboardInterrupt:
    print("\nbye")
