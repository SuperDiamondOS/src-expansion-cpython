# serial.tools.list_ports for SDOS: lists USB serial adapters on xHCI root
# ports, the same ones USBMNGR shows with a SERIAL chip.
#
#   from serial.tools import list_ports
#   for p in list_ports.comports():
#       print(p.device, p.description, p.hwid)
import _sdserial

def _hex4(value):
    digits = "0123456789ABCDEF"
    return digits[value // 4096 % 16] + digits[value // 256 % 16] + digits[value // 16 % 16] + digits[value % 16]

class ListPortInfo:
    def __init__(self, entry):
        self.device = entry[0]
        self.name = entry[0]
        self.vid = entry[3]
        self.pid = entry[4]
        self.manufacturer = entry[5]
        self.product = entry[5] + " USB serial"
        self.description = entry[5] + " USB serial (port " + entry[0] + ")"
        self.hwid = "USB VID:PID=" + _hex4(entry[3]) + ":" + _hex4(entry[4]) + " LOCATION=" + entry[0]
        self.location = entry[0]
        self.serial_number = None
        self.interface = None

    def usb_description(self):
        return self.description

    def usb_info(self):
        return self.hwid

    def __str__(self):
        return self.device + " - " + self.description

    def __repr__(self):
        return "ListPortInfo(" + self.device + ")"

def comports(include_links=False):
    found = []
    for entry in _sdserial.list_ports():
        if entry[6]:
            found.append(ListPortInfo(entry))
    return found

def grep(text, include_links=False):
    # pyserial takes a regular expression; this subset matches plain text.
    found = []
    for port in comports():
        if port.device.find(text) >= 0 or port.description.find(text) >= 0 or port.hwid.find(text) >= 0:
            found.append(port)
    return found

def main():
    ports = comports()
    for port in ports:
        print(port)
    print(str(len(ports)) + " ports found")
