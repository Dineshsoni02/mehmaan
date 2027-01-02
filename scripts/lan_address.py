"""Print this computer's address on the local network, or nothing."""

import ipaddress
import socket

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    try:
        # Sends nothing: it only asks the system which address it would use.
        s.connect(("192.0.2.1", 9))
        address = ipaddress.ip_address(s.getsockname()[0])
    except OSError:
        address = None
if address and address.is_private and not address.is_loopback:
    print(address)
