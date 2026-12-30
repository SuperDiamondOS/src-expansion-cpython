"""TLS for SDOS: the part of CPython's ssl module that clients with blocking sockets use.

Replaces the ssl.py that needs OpenSSL; the protocol is BearSSL (module _sdtls), TLS 1.2
at most. Enough for http.client, urllib.request, ftplib, imaplib, poplib and smtplib.
Certificates are always checked, against /SDOS/CONFIG/CA/TLS/BUNDLE.BIN and what
load_verify_locations() adds. There is no way to switch the check off, no server
side, no client certificate, no wrap_bio() (asyncio) and no non-blocking socket.
"""
import enum as _enum
import os as _os
import socket as _socket
import threading as _threading
import time as _time
from base64 import b64decode as _b64decode
from collections import namedtuple as _namedtuple

import _sdtls

OPENSSL_VERSION = "BearSSL 0.6 (SDOS)"
OPENSSL_VERSION_INFO = (0, 6, 0, 0, 0)
OPENSSL_VERSION_NUMBER = 0
HAS_SNI = HAS_ECDH = HAS_TLSv1_2 = True
HAS_ALPN = HAS_NPN = HAS_SSLv2 = HAS_SSLv3 = HAS_TLSv1 = HAS_TLSv1_1 = HAS_TLSv1_3 = HAS_PSK = False
CHANNEL_BINDING_TYPES = []
SOCK_STREAM = _socket.SOCK_STREAM
BUNDLE = "/SDOS/CONFIG/CA/TLS/BUNDLE.BIN"


class _SSLMethod(_enum.IntEnum):
    PROTOCOL_TLS = PROTOCOL_SSLv23 = 2
    PROTOCOL_TLS_CLIENT = 16
    PROTOCOL_TLS_SERVER = 17


class VerifyMode(_enum.IntEnum):
    CERT_NONE, CERT_OPTIONAL, CERT_REQUIRED = 0, 1, 2


class TLSVersion(_enum.IntEnum):
    MINIMUM_SUPPORTED, TLSv1_2, TLSv1_3, MAXIMUM_SUPPORTED = -2, 0x303, 0x304, -1


class Options(_enum.IntFlag):
    OP_ALL, OP_NO_SSLv2, OP_NO_SSLv3, OP_NO_COMPRESSION = 0x80000050, 0, 0x02000000, 0x20000
    OP_NO_TLSv1, OP_NO_TLSv1_1, OP_NO_TLSv1_2, OP_NO_TLSv1_3 = 0x04000000, 0x10000000, 0x08000000, 0x20000000


class VerifyFlags(_enum.IntFlag):
    VERIFY_DEFAULT, VERIFY_X509_STRICT, VERIFY_X509_PARTIAL_CHAIN = 0, 0x20, 0x80000


for _group in (_SSLMethod, VerifyMode, Options, VerifyFlags):
    globals().update(_group.__members__)

_ASN1Object = _namedtuple("_ASN1Object", "nid shortname longname oid")


class Purpose(_ASN1Object, _enum.Enum):
    SERVER_AUTH = (129, "serverAuth", "TLS Web Server Authentication", "1.3.6.1.5.5.7.3.1")
    CLIENT_AUTH = (130, "clientAuth", "TLS Web Client Authentication", "1.3.6.1.5.5.7.3.2")


class SSLError(OSError):
    library = reason = None

    def __str__(self):
        return str(self.strerror or (self.args and self.args[-1]) or "TLS error")


class SSLZeroReturnError(SSLError): pass
class SSLWantReadError(SSLError): pass
class SSLWantWriteError(SSLError): pass
class SSLSyscallError(SSLError): pass
class SSLEOFError(SSLError): pass
class SSLCertVerificationError(SSLError, ValueError): pass


CertificateError = SSLCertVerificationError
_WHY = {_sdtls.ERR_X509_EXPIRED: "the certificate is not valid at this date (is the clock of SDOS right?)",
        _sdtls.ERR_X509_BAD_SERVER_NAME: "the certificate is for another host name",
        _sdtls.ERR_X509_NOT_TRUSTED: "the certificate does not come from a known authority"}


def _failure(code, host):
    if _sdtls.ERR_X509_OK < code < 64:
        e = SSLCertVerificationError(code, "%s: %s" % (host, _WHY.get(code, "bad certificate (BearSSL error %d)" % code)))
        e.verify_code, e.verify_message = code, _WHY.get(code, "bad certificate")
        return e
    if code >= 256:
        return SSLError(code, "%s: alert %d %s" % (host, code & 255, "sent" if code >= 512 else "received"))
    return SSLError(code, "%s: TLS failed (BearSSL error %d)" % (host, code))


_load = _threading.Lock()


def _load_bundle():
    """SDCA, count, then each certificate with its length."""
    with _load:
        if _sdtls.ca_count():
            return
        with open(BUNDLE, "rb") as f:
            data = f.read()
        if data[:4] != b"SDCA":
            raise SSLError(0, "bad file " + BUNDLE)
        at = 8
        for _ in range(int.from_bytes(data[4:8], "little")):
            size = int.from_bytes(data[at:at + 4], "little")
            _sdtls.add_ca(data[at + 4:at + 4 + size])
            at += 4 + size


def PEM_cert_to_DER_cert(text):
    begin, end = "-----BEGIN CERTIFICATE-----", "-----END CERTIFICATE-----"
    text = text.strip()
    if not text.startswith(begin) or not text.endswith(end):
        raise ValueError("Invalid PEM encoding")
    return _b64decode(text[len(begin):-len(end)])


class SSLContext:
    sslsocket_class = None      # set below
    verify_flags = VerifyFlags.VERIFY_DEFAULT
    minimum_version, maximum_version = TLSVersion.TLSv1_2, TLSVersion.TLSv1_2
    post_handshake_auth = False
    keylog_filename = None

    def __init__(self, protocol=_SSLMethod.PROTOCOL_TLS_CLIENT):
        if protocol == _SSLMethod.PROTOCOL_TLS_SERVER:
            raise NotImplementedError("SDOS has no TLS servers in Python")
        self.protocol, self.options = protocol, Options.OP_ALL

    @property
    def check_hostname(self): return True

    @check_hostname.setter
    def check_hostname(self, value):
        if not value:
            raise NotImplementedError("certificates are always checked in SDOS")

    @property
    def verify_mode(self): return VerifyMode.CERT_REQUIRED

    @verify_mode.setter
    def verify_mode(self, value):
        if value != VerifyMode.CERT_REQUIRED:
            raise NotImplementedError("certificates are always checked in SDOS")

    def load_default_certs(self, purpose=Purpose.SERVER_AUTH): _load_bundle()
    set_default_verify_paths = load_default_certs

    def load_verify_locations(self, cafile=None, capath=None, cadata=None):
        """These authorities count for all connections of the program."""
        _load_bundle()
        if capath:
            raise NotImplementedError("capath")
        if cafile:
            with open(cafile, "rb") as f:
                cadata = f.read()
        if isinstance(cadata, (bytes, bytearray)) and b"-----BEGIN" in cadata:
            cadata = cadata.decode("ascii", "replace")
        if isinstance(cadata, str):
            certs = [PEM_cert_to_DER_cert("-----BEGIN CERTIFICATE-----" + p.split("-----END")[0] + "-----END CERTIFICATE-----")
                     for p in cadata.split("-----BEGIN CERTIFICATE-----")[1:]]
        else:
            certs = [cadata] if cadata else []
        if not sum(_sdtls.add_ca(c) for c in certs):
            raise SSLError(0, "no certificate found")

    def cert_store_stats(self): return {"x509": _sdtls.ca_count(), "crl": 0, "x509_ca": _sdtls.ca_count()}
    def set_ciphers(self, ciphers): pass
    def set_alpn_protocols(self, protocols): pass       # HTTP/1.1 is what servers use without it
    def load_cert_chain(self, *a, **k): raise NotImplementedError("client certificates")
    def wrap_bio(self, *a, **k): raise NotImplementedError("wrap_bio (asyncio with TLS)")

    def wrap_socket(self, sock, server_side=False, do_handshake_on_connect=True, suppress_ragged_eofs=True, server_hostname=None, session=None):
        if server_side:
            raise NotImplementedError("SDOS has no TLS servers in Python")
        if not server_hostname:
            raise ValueError("check_hostname requires server_hostname")
        return self.sslsocket_class(sock, self, server_hostname, do_handshake_on_connect, suppress_ragged_eofs)


class SSLSocket(_socket.socket):
    def __init__(self, sock, context, host, handshake, ragged):
        timeout = sock.gettimeout()
        if timeout == 0:
            raise ValueError("non-blocking sockets are not supported")
        super().__init__(sock.family, sock.type, sock.proto, fileno=sock.detach())
        self.settimeout(timeout)
        self.context, self.server_hostname, self.server_side, self.session = context, host, False, None
        self._ragged, self._raw, self._ready = ragged, b"", False
        self._in, self._out = _threading.RLock(), _threading.RLock()
        try:
            _load_bundle()
            self._tls = _sdtls.Engine(host.encode("idna").decode("ascii"), _time.time(), _os.urandom(64))
            if handshake:
                self.do_handshake()
        except BaseException:
            super().close()
            raise

    # ---- records
    def _push(self):
        with self._out:
            while data := self._tls.take():
                super().sendall(data)

    def _pull(self):
        """One piece from the network. False at its end."""
        if not self._raw:
            self._raw = super().recv(32768)
            if not self._raw:
                return False
        used = self._tls.feed(self._raw)
        self._raw = self._raw[used:]
        return True

    def _check(self):
        code = self._tls.error()
        if code:
            raise _failure(code, self.server_hostname)

    def do_handshake(self, block=False):
        with self._in:
            while not self._tls.state() & (_sdtls.SSL_SENDAPP | _sdtls.SSL_RECVAPP):
                self._push()
                if self._tls.state() & _sdtls.SSL_CLOSED:
                    self._check()
                    raise SSLEOFError(8, "%s closed the connection" % self.server_hostname)
                if self._tls.state() & _sdtls.SSL_RECVREC and not self._pull():
                    raise SSLEOFError(8, "%s closed the connection during the handshake" % self.server_hostname)
            self._ready = True

    # ---- data
    def recv_into(self, buffer, nbytes=None, flags=0):
        view = memoryview(buffer).cast("B")
        if nbytes:
            view = view[:nbytes]
        if not len(view):
            return 0
        with self._in:
            if not self._ready:
                self.do_handshake()
            while True:
                n = self._tls.read_into(view)
                if n:
                    return n
                if self._tls.state() & _sdtls.SSL_CLOSED:
                    self._check()
                    return 0
                self._push()
                if self._tls.pending() or self._tls.state() & _sdtls.SSL_CLOSED:
                    continue
                if not self._pull():
                    if self._ragged:
                        return 0
                    raise SSLEOFError(8, "the connection ended without a TLS message")

    def recv(self, buflen=1024, flags=0):
        data = bytearray(buflen)
        return bytes(data[:self.recv_into(data)])

    def send(self, data, flags=0):
        self.sendall(data)
        return len(data)

    def sendall(self, data, flags=0):
        if not self._ready:
            self.do_handshake()
        with memoryview(data) as view, view.cast("B") as data, self._out:
            at = 0
            while at < len(data):
                n = self._tls.write(data[at:at + 16384])
                at += n
                self._tls.flush()
                self._push()
                if not n:
                    self._check()
                    raise SSLZeroReturnError(6, "the TLS connection is closed")

    def read(self, len=1024, buffer=None):
        return self.recv(len) if buffer is None else self.recv_into(buffer, len)

    write = send
    def pending(self): return self._tls.pending()
    def version(self): return "TLSv1.2" if self._tls.version() == 0x303 else "TLS %#x" % self._tls.version()
    def cipher(self): return None
    def compression(self): return None
    def selected_alpn_protocol(self): return None
    def getpeercert(self, binary_form=False): return None if binary_form else {}
    def verify_client_post_handshake(self): raise NotImplementedError
    def sendto(self, *a): raise ValueError("sendto not allowed on SSLSocket")
    def recvfrom(self, *a): raise ValueError("recvfrom not allowed on SSLSocket")
    recvfrom_into = recvmsg = recvmsg_into = recvfrom
    sendmsg = sendto
    def dup(self): raise NotImplementedError("Can't dup() SSLSocket instances")

    def unwrap(self):
        raise NotImplementedError("unwrap")

    def shutdown(self, how):
        if how != _socket.SHUT_RD:
            self._goodbye()
        super().shutdown(how)

    def _goodbye(self):
        try:
            self._tls.close()
            self._push()
        except (OSError, AttributeError):
            pass

    def _real_close(self):
        self._goodbye()
        super()._real_close()


SSLContext.sslsocket_class = SSLSocket


class SSLObject:
    def __init__(self, *a, **k): raise NotImplementedError("wrap_bio (asyncio with TLS)")


MemoryBIO = SSLObject


def create_default_context(purpose=Purpose.SERVER_AUTH, *, cafile=None, capath=None, cadata=None):
    context = SSLContext(_SSLMethod.PROTOCOL_TLS_CLIENT if purpose == Purpose.SERVER_AUTH else _SSLMethod.PROTOCOL_TLS_SERVER)
    if cafile or capath or cadata:
        context.load_verify_locations(cafile, capath, cadata)
    return context


def _create_unverified_context(*a, **k):
    raise NotImplementedError("certificates are always checked in SDOS")


_create_default_https_context = create_default_context
_create_stdlib_context = create_default_context


def get_default_verify_paths():
    return _namedtuple("DefaultVerifyPaths", "cafile capath openssl_cafile_env openssl_cafile openssl_capath_env openssl_capath")(
        BUNDLE, None, "", BUNDLE, "", "")
