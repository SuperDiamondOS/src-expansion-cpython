# pyserial-compatible subset for SDOS USB serial adapters.
# Talks to /SDOS/LIBS/USB/SERIAL.LIB through the builtin _sdserial module.
#
#   import serial
#   ser = serial.Serial("0:5", 115200, timeout=1)    # port from USBMNGR / list_ports
#   ser.write(b"hello\r\n")
#   line = ser.readline()
#   ser.close()
#
# Ports are named "host:port" as USBMNGR shows them ("0:5"). "5", "USB0",
# "COM1" and "/dev/ttyUSB0" also work: a bare number is a root port on host 0,
# USBn / ttyUSBn / COMn pick the n-th serial adapter found.
# Only 8 data bits, no parity, 1 stop bit (8N1) without flow control.
import _sdserial as _module

VERSION = "3.5-sdos"
PARITY_NONE = "N"
PARITY_EVEN = "E"
PARITY_ODD = "O"
PARITY_MARK = "M"
PARITY_SPACE = "S"
STOPBITS_ONE = 1
STOPBITS_TWO = 2
FIVEBITS = 5
SIXBITS = 6
SEVENBITS = 7
EIGHTBITS = 8
BAUDRATES = (300, 600, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)


class SerialException(OSError):
    """Any problem with a serial port."""


class SerialTimeoutException(SerialException):
    """Writing took too long."""


class PortNotOpenError(SerialException):
    """The port is not open."""


class _Driver:
    """The functions of _sdserial, with their errors as SerialException."""
    def __getattr__(self, name):
        function = getattr(_module, name)

        def call(*args):
            try:
                return function(*args)
            except SerialException:
                raise
            except OSError as error:
                raise SerialException(str(error)) from None
        return call


_sdserial = _Driver()


def _digits(text):
    if len(text) == 0:
        return -1
    value = 0
    for c in text:
        d = "0123456789".find(c)
        if d < 0:
            return -1
        value = value * 10 + d
    return value

def _locate(name):
    if type(name) != type(""):
        raise ValueError("port must be a string such as \"0:5\"")
    colon = name.find(":")
    if colon > 0:
        host = _digits(name[:colon])
        port = _digits(name[colon + 1:])
        if host >= 0 and port > 0:
            return (host, port)
    if _digits(name) > 0:
        return (0, _digits(name))
    index = -1
    for prefix in ("/dev/ttyUSB", "/dev/ttyACM", "ttyUSB", "ttyACM", "USB", "COM"):
        if name[:len(prefix)] == prefix:
            index = _digits(name[len(prefix):])
            if prefix == "COM":
                index = index - 1
    if index >= 0:
        found = []
        for entry in _sdserial.list_ports():
            if entry[6]:
                found.append(entry)
        if index < len(found):
            return (found[index][1], found[index][2])
        raise SerialException("could not open port " + name + ": no such serial adapter")
    raise SerialException("could not open port " + name + ": use host:port, e.g. \"0:5\"")

def _milliseconds(seconds):
    if seconds is None:
        return -1
    if seconds <= 0:
        return 0
    return int(seconds * 1000) + 1

class Serial:
    def __init__(self, port=None, baudrate=9600, bytesize=8, parity="N", stopbits=1,
                 timeout=None, xonxoff=False, rtscts=False, write_timeout=None,
                 dsrdtr=False, inter_byte_timeout=None, exclusive=None):
        if bytesize != 8 or parity != "N" or stopbits != 1:
            raise ValueError("SDOS USB serial supports only 8N1 (bytesize=8, parity=N, stopbits=1)")
        if xonxoff or rtscts or dsrdtr:
            raise ValueError("SDOS USB serial has no flow control")
        self.port = port
        self.name = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.timeout = timeout
        self.write_timeout = write_timeout
        self.inter_byte_timeout = inter_byte_timeout
        self.xonxoff = False
        self.rtscts = False
        self.dsrdtr = False
        self.is_open = False
        self._handle = 0
        self._applied = 0
        self._buffer = b""
        if port is not None:
            self.open()

    def open(self):
        if self.is_open:
            raise SerialException("Port is already open.")
        if self.port is None:
            raise SerialException("Port must be configured before it can be used.")
        where = _locate(self.port)
        self._handle = _sdserial.open(where[0], where[1], self.baudrate)
        self._applied = self.baudrate
        self._buffer = b""
        self.is_open = True

    def close(self):
        if self.is_open:
            self.is_open = False
            _sdserial.close(self._handle)
            self._handle = 0

    def _ready(self):
        if not self.is_open:
            raise PortNotOpenError("Attempting to use a port that is not open")
        # Assigning ser.baudrate on an open port takes effect on the next call.
        if self.baudrate != self._applied:
            _sdserial.set_baudrate(self._handle, self.baudrate)
            self._applied = self.baudrate

    def _fill(self, wait_ms):
        data = _sdserial.read(self._handle, 4096, wait_ms)
        if len(data):
            self._buffer = self._buffer + data
        return len(data)

    def _take(self, size):
        data = self._buffer[:size]
        self._buffer = self._buffer[size:]
        return data

    def read(self, size=1):
        self._ready()
        left = _milliseconds(self.timeout)
        while len(self._buffer) < size:
            if left == 0:
                self._fill(0)
                break
            step = 100
            if left > 0 and left < step:
                step = left
            self._fill(step)
            if left > 0:
                left = left - step
        return self._take(size)

    def read_until(self, expected=b"\n", size=None):
        self._ready()
        left = _milliseconds(self.timeout)
        while True:
            at = self._buffer.find(expected)
            if at >= 0:
                end = at + len(expected)
                if size is not None and size < end:
                    end = size
                return self._take(end)
            if size is not None and len(self._buffer) >= size:
                return self._take(size)
            if left == 0:
                self._fill(0)
                at = self._buffer.find(expected)
                if at >= 0:
                    return self._take(at + len(expected))
                return self._take(len(self._buffer))
            step = 100
            if left > 0 and left < step:
                step = left
            self._fill(step)
            if left > 0:
                left = left - step

    def readline(self, size=-1):
        if size is None or size < 0:
            return self.read_until(b"\n")
        return self.read_until(b"\n", size)

    def readlines(self, hint=-1):
        lines = []
        while True:
            line = self.readline()
            if len(line) == 0:
                return lines
            lines.append(line)
            if line[len(line) - 1] != 10:
                return lines

    def read_all(self):
        self._ready()
        self._fill(0)
        return self._take(len(self._buffer))

    def write(self, data):
        self._ready()
        if type(data) == type(""):
            data = data.encode()
        return _sdserial.write(self._handle, data)

    def flush(self):
        self._ready()

    def reset_input_buffer(self):
        self._ready()
        while self._fill(0):
            pass
        self._buffer = b""

    def reset_output_buffer(self):
        self._ready()

    def send_break(self, duration=0.25):
        self._ready()

    def fileno(self):
        return self._handle

    def readable(self):
        return True

    def writable(self):
        return True

    def seekable(self):
        return False

    # Legacy pyserial 2.x names.
    def isOpen(self):
        return self.is_open

    def inWaiting(self):
        return self.__getattr__("in_waiting")

    def flushInput(self):
        self.reset_input_buffer()

    def flushOutput(self):
        self.reset_output_buffer()

    def __getattr__(self, name):
        if name == "in_waiting":
            self._ready()
            self._fill(0)
            return len(self._buffer)
        if name == "out_waiting":
            return 0
        if name in ("cts", "dsr", "ri", "cd"):
            return False
        if name in ("rts", "dtr"):
            return True
        raise AttributeError("'Serial' object has no attribute '" + name + "'")

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        self.close()
        return False

    def __repr__(self):
        state = "closed"
        if self.is_open:
            state = "open"
        return "Serial<port=" + str(self.port) + ", baudrate=" + str(self.baudrate) + ", " + state + ">"
