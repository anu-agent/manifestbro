#!/usr/bin/env python3

## Launch a website on your webos TV using tinybrowser, the easy way
##
## store your webpage in folder named "webroot" next to this script
##
## Needs Python 3.8+
##
## Usage: python3 manifestbro.py [--local-ip 192.168.77.167] [--local-port 50000] [--tv-ip 192.168.77.113]
##
## Help:
## python3 manifestbro.py --help
##
## made by Slada

import argparse, base64, http.client, http.server, json, os, re, socket, ssl, struct, sys, threading, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

local_port = 50000             # port which the TV will use to connect back (change using --port 50000 param)

## optional command line params. Nothing set = find the TV via SSDP
parser = argparse.ArgumentParser(description="Launch a website on your webos TV using tinybrowser, the easy way")
parser.add_argument("--local-ip", help="IP of this computer which the TV will use to connect back (default: autodetect)")
parser.add_argument("--local-port", type=int, default=local_port, help=f"port which the TV will use to connect back (default: {local_port})")
parser.add_argument("--tv-ip", help="IP of your TV (default: finds TVs via SSDP and lets you pick one)")
args = parser.parse_args()
if not 0 < args.local_port < 65536:
    parser.error(f"--local-port must be between 1 and 65535, not {args.local_port}")
local_port = args.local_port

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
sys.stdout.reconfigure(errors="replace")

def gray(text):
    return f"\033[90m{text}\033[0m"

def orange(text):
    return f"\033[38;5;208m{text}\033[0m"

def red(text):
    return f"\033[31m{text}\033[0m"


## configure static fileserver (serving from webroot folder next to this python file)
webroot = os.path.join(script_dir, "webroot")
os.chdir(webroot)
http.server.ThreadingHTTPServer.request_queue_size = 128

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
threading.Thread(target=http_server.serve_forever, daemon=True).start()




## ------------------------ start of ssap boilerplate ------------------------
## WebSocket client boilerplate to send and receive SSAP's JSON messages (so we don't need external websocket dependency)
## greatly inspired by slopbro project made by throwaway96 https://github.com/throwaway96/slopbro/blob/main/slopbro.py
class WebSocket:
    def __init__(self, host, port=3001, timeout=10):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname = False      ## the TV uses a self-signed certificate
        tls.verify_mode = ssl.CERT_NONE
        self.sock = tls.wrap_socket(socket.create_connection((host, port), timeout=timeout), server_hostname=host)
        self.reader = self.sock.makefile("rb")

        ## a websocket starts as a normal HTTP request, which the TV answers with "101 Switching Protocols"
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        status = self.reader.readline()
        if not status.startswith(b"HTTP/1.1 101"):
            raise OSError(f"the TV refused the websocket: {status!r}")
        while self.reader.readline() not in (b"\r\n", b""):
            pass  ## skip the rest of the response headers

    def send(self, message):
        self._send_frame(0x1, json.dumps(message).encode())

    def receive(self, timeout):
        """wait for the next JSON message from the TV"""
        self.sock.settimeout(timeout)
        while True:
            byte0, byte1 = self._read(2)
            opcode, length = byte0 & 0x0F, byte1 & 0x7F  ## the TV never masks its frames
            if length == 126:
                length = int.from_bytes(self._read(2), "big")
            elif length == 127:
                length = int.from_bytes(self._read(8), "big")
            payload = self._read(length)
            if opcode == 0x1:    ## text
                return json.loads(payload)
            if opcode == 0x8:    ## close (a 2 byte code, then the reason as text)
                raise OSError(f"the TV closed the connection: {payload[2:].decode(errors='replace') or 'no reason given'}")
            if opcode == 0x9:    ## ping -> answer with pong
                self._send_frame(0xA, payload)

    def _read(self, size):
        data = self.reader.read(size)
        if len(data) < size:
            raise OSError("the TV closed the connection")
        return data

    def _send_frame(self, opcode, payload):
        if len(payload) < 126:
            header = bytes([0x80 | opcode, 0x80 | len(payload)])
        else:  ## our messages are always shorter than 64 KB
            header = bytes([0x80 | opcode, 0x80 | 126]) + len(payload).to_bytes(2, "big")
        mask = os.urandom(4)  ## clients must XOR what they send with 4 random bytes
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def close(self):
        self.reader.close()
        self.sock.close()

    def __enter__(self):  ## so we can use "with WebSocket(...) as ws:" and it closes itself
        return self

    def __exit__(self, *error):
        self.close()


## SSAP manifest (this is not THAT manifest, just SSAP one)
MANIFEST = {
    "manifestVersion": 1,
    "appVersion": "1.0",
    "appId": "com.manifestbro",
    "vendorId": "slada",
    "localizedAppNames": {"": "manifestbro"},
    "localizedVendorNames": {"": "slada"},
    "permissions": [
        "LAUNCH",
        "CLOSE",
        "READ_APP_STATUS",
        "READ_INSTALLED_APPS",
        "READ_RUNNING_APPS",
        "READ_SETTINGS",
    ],
}

## ask the TV for its webOS version
def ssap_hello(ws, timeout=10):
    ws.send({"type": "hello", "payload": {}})
    while True:
        msg = ws.receive(timeout=timeout)
        if msg.get("type") == "hello":
            # print(gray(f"hello response: {json.dumps(msg, indent=2)}"))
            return (msg.get("payload") or {}).get("deviceOSReleaseVersion", None)

## pair with the TV and get the client key
def ssap_register(ws):
    ws.send({"id": "register", "type": "register",
             "payload": {"forcePairing": False, "pairingType": "PROMPT", "manifest": MANIFEST}})
    while True:
        msg = ws.receive(timeout=60)
        payload = msg.get("payload") or {}
        if msg.get("type") == "registered":
            return
        if msg.get("type") == "error":
            raise OSError(msg.get("error") or "registration rejected")
        if payload.get("pairingType"):
            print("accept the pairing prompt on the TV ...", flush=True)

## ask the TV for its firmware version (which is NOT the same thing as the webOS version)
def ssap_firmware_version(ws):
    ws.send({"id": "firmware", "type": "request", "uri": "ssap://config/getConfigs",
             "payload": {"configNames": ["tv.nyx.firmwareVersion"]}})
    while True:
        msg = ws.receive(timeout=15)
        if msg.get("id") != "firmware":
            continue
        payload = msg.get("payload") or {}
        version = (payload.get("configs") or {}).get("tv.nyx.firmwareVersion")
        if not version:
            print(orange(f"could not read the firmware version: {msg.get('error') or json.dumps(payload)}"))
        return version

def ssap_launch(ws, app_id, params):
    ws.send({"id": "launch", "type": "request", "uri": "ssap://system.launcher/launch",
             "payload": {"id": app_id, "params": params}})
    while True:
        msg = ws.receive(timeout=15)
        if msg.get("id") == "launch":
            if msg.get("type") == "error":
                print(red(f"the TV refused to launch {app_id}: {msg.get('error') or 'no reason given'}"))
                sys.exit(json.dumps(msg))
            return

## ------------------------ end of ssap boilerplate ------------------------



## tell the user a friendly name of the TVs to tell which is which (from UPnP description)
def tv_name(description_url):
    try:
        with urllib.request.urlopen(description_url, timeout=3) as response:
            return ET.fromstring(response.read()).findtext(".//{*}friendlyName") or "unknown TV"
    except Exception:
        return "unknown TV"  ## only for display, never mind

## fetch webos version using SSAP hello (which doesn't require pairing prompt)
## works even on webOS 1.4.0
def tv_version(ip):
    try:
        with WebSocket(ip, timeout=4) as ws:
            return ssap_hello(ws, timeout=4)
    except Exception:
        return None  ## it will fail if the TV is in "Active Standby"

def describe_tv(ip, description_url, descriptions):
    name, version = tv_name(description_url), tv_version(ip)
    descriptions[ip] = f"{name} ({ip}, webOS {version})" if version else f"{name} ({ip})"

## list fount TVs and let the user pick one (if there is only one, the user just has to press enter)
def choose_tv(found_tvs):
    ips = sorted(found_tvs, key=socket.inet_aton)  ## sorted, so the numbers stay the same between runs
    print(f"found {len(ips)} TV{'s' if len(ips) > 1 else ''}:")
    
    ## save some miliseconds by asking all the TVs at the same time
    descriptions = {}
    askers = [threading.Thread(target=describe_tv, args=(ip, found_tvs[ip], descriptions)) for ip in ips]
    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()
    for number, ip in enumerate(ips, 1):
        print(f"  {number}) {descriptions.get(ip, ip)}")
    try:
        if len(ips) == 1:
            input("press enter to continue (CTRL+C to quit) ")
            return ips[0]
        while True:
            answer = input(f"which TV? type its number (1-{len(ips)}) and press enter: ").strip()
            if answer.isdigit() and 1 <= int(answer) <= len(ips):
                return ips[int(answer) - 1]
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nno TV selected, bye")


## search for tvs with SSDP (if --tv-ip is not set)
tv_ip = args.tv_ip
if tv_ip:
    print(f"using TV IP {tv_ip} from the command line, skipping SSDP discovery")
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
        except OSError as error:  ## this adapter can't send multicast
            print(gray(f"skipping SSDP discovery via adapter {name} because of error {error}"))
    found_tvs = {}  ## TV IP -> URL of its UPnP description (from "Location:" line of the resp)
    while True:
        try:
            answer, (ip, port) = finder.recvfrom(1024)
        except socket.timeout:
            break  ## no more answers
        location = re.search(rb"(?im)^location:\s*(\S+)", answer)
        found_tvs.setdefault(ip, location.group(1).decode() if location else None)

    if found_tvs:
        tv_ip = choose_tv(found_tvs)
    else:
        ## SSDP found nothing (router blocks multicast?, VPN?, mystery issue?), so ask the user for the IP, like we ask them for the passphrase
        print("No LG TVs found via SSDP. Is the TV on? Is it connected to the same network as your computer? VPN turned off?")
    while not tv_ip:
        try:
            tv_ip = input("type TV IP here (from settings->system->network) and press enter: ").strip()
        except (KeyboardInterrupt, EOFError):
            sys.exit("\nno TV IP entered, bye")


## where should the TV connect back to?
if args.local_ip:
    my_ip = args.local_ip
    print(f"using my IP {my_ip} from the command line, skipping autodetection")
else:
    ## let's be lazy and fake that we are about to send UDP to the TV (we won't actually send it), the OS will tell us the correct IP we would send it from
    udp_faker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_faker.connect((tv_ip, 80))
    my_ip = udp_faker.getsockname()[0]
    print(f"my IP to connect to {tv_ip} is {my_ip}")
page_url = f"http://{my_ip}:{local_port}/index.html"




## convert to comparable version
## so something like "if (11, 0) <= version_number(webos_version) < (11, 2):" works
def version_number(version):
    return tuple(int(part) for part in re.findall(r"\d+", version))


## this is the main part, where we will connect to the TV (TV will ask us if we want to allow the connection) and then we will launch our webapp in tinybrowser
## (no need to store the key, we expect the user to run this script only once)
print(f"connecting to the TV {tv_ip} over SSAP (wss://{tv_ip}:3001)")
try:
    with WebSocket(tv_ip) as ws:
        webos_version = ssap_hello(ws)
        print(f"the TV runs webOS {webos_version}")
        
        ssap_register(ws)
        print("registered")

        firmware_version = ssap_firmware_version(ws)
        if firmware_version:
            print(f"the TV runs firmware {firmware_version}")

        if webos_version is None:
            sys.exit("could not detect the webOS version")
        if webos_version == "7.6.0":
            if firmware_version is not None and version_number(firmware_version) >= (4, 60, 92):
                print(red(f"you are on webos 7.6.0 running firmware version {firmware_version}, this won't work for sure, but trying anyway"))

        if version_number(webos_version) < (11, 2):
            app_name, app_id, params = "voiceweb", "com.webos.app.voiceweb", {"source": "manifestbro", "URL": page_url}
        else:
            app_name, app_id, params = "tinybrowser", "com.webos.app.tinybrowser", {"contentTarget": page_url}

        print(f"launching {app_name} -> {page_url}")
        ssap_launch(ws, app_id, params)
        print(f"opened {page_url} on the TV via {app_name}. CTRL+C to exit")

except KeyboardInterrupt:
    sys.exit("\ncancelled, bye")

try:
    ## the background thread does all the work now, we are just waiting here until the page says it is done
    while not page_is_done.wait(0.5):
        pass
except KeyboardInterrupt:
    print("\nbye")
