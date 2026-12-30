/* SDOS services for CPython, built into the interpreter:
     _sdos      system information, console, programs (used by Lib/sdos.py)
     _sdserial  USB serial ports through /SDOS/LIBS/USB/SERIAL.LIB
     native     the example module of SDPython (native.double_value) */
#define PY_SSIZE_T_CLEAN
#include "Python.h"
#include "user_api.h"
#include "serial.h"

const struct KernelApi* __sdos_kernel(void);
#define API (__sdos_kernel())

/* ---- _sdos ------------------------------------------------------------- */
static PyObject* uptime_ms(PyObject* self, PyObject* none) { return PyLong_FromUnsignedLong(API->uptime_ms()); }

static PyObject* memory(PyObject* self, PyObject* none) {
    struct SystemUsage u;
    if (API->system_usage(&u, sizeof(u))) { PyErr_SetString(PyExc_OSError, "system usage is not available"); return NULL; }
    return Py_BuildValue("{s:k,s:k,s:k,s:k}", "total", u.heap_total, "used", u.heap_used, "free", u.heap_free, "largest_free", u.heap_largest_free);
}

static PyObject* processes(PyObject* self, PyObject* none) {
    PyObject* list = PyList_New(0); struct ProcessInfo* p = PyMem_Malloc(sizeof(*p));
    if (!list || !p) { Py_XDECREF(list); PyMem_Free(p); return PyErr_NoMemory(); }
    for (usize i = 0; API->proc_list(i, p) > 0; i++) {
        PyObject* item = Py_BuildValue("{s:i,s:i,s:s,s:s}", "pid", p->pid, "parent", p->ppid, "path", p->path, "args", p->args);
        if (!item || PyList_Append(list, item)) { Py_XDECREF(item); Py_DECREF(list); PyMem_Free(p); return NULL; }
        Py_DECREF(item);
    }
    PyMem_Free(p); return list;
}

static PyObject* network(PyObject* self, PyObject* none) {
    struct NetDebugInfo d; memset(&d, 0, sizeof(d));
    if (API->net_get_debug(&d) || !d.available) Py_RETURN_NONE;
    char text[4][16]; const u8* from[4] = {d.ip, d.subnet, d.gateway, d.dns};
    for (int i = 0; i < 4; i++) PyOS_snprintf(text[i], 16, "%d.%d.%d.%d", from[i][0], from[i][1], from[i][2], from[i][3]);
    d.driver[sizeof(d.driver) - 1] = 0;
    return Py_BuildValue("{s:s,s:s,s:s,s:s,s:s}", "driver", d.driver, "address", text[0], "netmask", text[1], "gateway", text[2], "dns", text[3]);
}

static PyObject* clear(PyObject* self, PyObject* none) { API->clear(); Py_RETURN_NONE; }

static PyObject* color(PyObject* self, PyObject* args) {
    int value = -1, old = API->get_color(); if (!PyArg_ParseTuple(args, "|i", &value)) return NULL;
    if (value > 255) { PyErr_SetString(PyExc_ValueError, "color must be 0..255"); return NULL; }
    if (value >= 0) API->set_color((u8)value);
    return PyLong_FromLong(old);
}

static PyObject* get_key(PyObject* self, PyObject* none) {
    unsigned char c = (unsigned char)API->read_char_nonblock(); return PyLong_FromLong(c);
}

static PyMethodDef sdos_methods[] = {
    {"uptime_ms", uptime_ms, METH_NOARGS, "Milliseconds since SDOS started."},
    {"memory", memory, METH_NOARGS, "Heap totals in bytes."},
    {"processes", processes, METH_NOARGS, "Running programs."},
    {"network", network, METH_NOARGS, "Addresses of the active network adapter, or None."},
    {"clear", clear, METH_NOARGS, "Clear the console."},
    {"color", color, METH_VARARGS, "color([value]) -> previous console color."},
    {"get_key", get_key, METH_NOARGS, "Next waiting key as a number, 0 if there is none."},
    {NULL, NULL, 0, NULL}};
static struct PyModuleDef sdos_module = {PyModuleDef_HEAD_INIT, "_sdos", "SDOS system services.", 0, sdos_methods};
PyMODINIT_FUNC PyInit__sdos(void) { return PyModuleDef_Init(&sdos_module); }

/* ---- _sdserial ---------------------------------------------------------- */
static struct SdosSerial port;
static int port_state;      /* 0 not tried, 1 ready, -1 unavailable */

static int port_ready(void) {
    if (!port_state) port_state = sdos_serial_bind(API, &port) ? -1 : 1;
    if (port_state > 0) return 1;
    PyErr_SetString(PyExc_OSError, "USB serial is unavailable (cannot load " SDOS_SERIAL_PATH ")"); return 0;
}
static PyObject* port_result(int rc) {
    if (rc < 0) { PyErr_SetString(PyExc_OSError, port.error_text(rc)); return NULL; }
    return PyLong_FromLong(rc);
}

static PyObject* list_ports(PyObject* self, PyObject* none) {
    struct SerialPortInfo info[32]; if (!port_ready()) return NULL;
    int n = port.list(info, 32); PyObject* list = PyList_New(0);
    for (int i = 0; list && i < n; i++) {
        info[i].name[sizeof(info[i].name) - 1] = 0;
        PyObject* item = Py_BuildValue("(NIIHHsN)", PyUnicode_FromFormat("%u:%u", info[i].host, info[i].port), info[i].host, info[i].port,
                                       info[i].vendor, info[i].product, info[i].name, PyBool_FromLong(info[i].chip != SERIAL_CHIP_NONE));
        if (!item || PyList_Append(list, item)) Py_CLEAR(list);
        Py_XDECREF(item);
    }
    return list;
}
static PyObject* port_open(PyObject* self, PyObject* args) {
    unsigned host, number, baud;
    if (!PyArg_ParseTuple(args, "III", &host, &number, &baud) || !port_ready()) return NULL;
    return port_result(port.open(host, number, baud));
}
static PyObject* port_write(PyObject* self, PyObject* args) {
    int handle, rc; Py_buffer b; if (!PyArg_ParseTuple(args, "iy*", &handle, &b)) return NULL;
    if (!port_ready()) { PyBuffer_Release(&b); return NULL; }
    Py_BEGIN_ALLOW_THREADS rc = port.write(handle, b.buf, (u32)b.len); Py_END_ALLOW_THREADS
    PyBuffer_Release(&b); return port_result(rc);
}
static PyObject* port_read(PyObject* self, PyObject* args) {
    int handle, rc; unsigned size, timeout;
    if (!PyArg_ParseTuple(args, "iII", &handle, &size, &timeout) || !port_ready()) return NULL;
    if (size > 65536) { PyErr_SetString(PyExc_ValueError, "size must be 0..65536"); return NULL; }
    PyObject* data = PyBytes_FromStringAndSize(NULL, size); if (!data) return NULL;
    Py_BEGIN_ALLOW_THREADS rc = size ? port.read(handle, PyBytes_AS_STRING(data), size, timeout) : 0; Py_END_ALLOW_THREADS
    if (rc < 0) { Py_DECREF(data); return port_result(rc); }
    _PyBytes_Resize(&data, rc); return data;
}
static PyObject* port_baud(PyObject* self, PyObject* args) {
    int handle; unsigned baud; if (!PyArg_ParseTuple(args, "iI", &handle, &baud) || !port_ready()) return NULL;
    return port_result(port.set_baud(handle, baud));
}
static PyObject* port_close(PyObject* self, PyObject* args) {
    int handle; if (!PyArg_ParseTuple(args, "i", &handle) || !port_ready()) return NULL;
    return port_result(port.close(handle));
}
static PyMethodDef serial_methods[] = {
    {"list_ports", list_ports, METH_NOARGS, "[(name, host, port, vendor, product, chip, is_serial)]"},
    {"open", port_open, METH_VARARGS, "open(host, port, baud) -> handle"},
    {"write", port_write, METH_VARARGS, "write(handle, data) -> bytes written"},
    {"read", port_read, METH_VARARGS, "read(handle, size, timeout_ms) -> bytes"},
    {"set_baudrate", port_baud, METH_VARARGS, "set_baudrate(handle, baud)"},
    {"close", port_close, METH_VARARGS, "close(handle)"},
    {NULL, NULL, 0, NULL}};
static struct PyModuleDef serial_module = {PyModuleDef_HEAD_INIT, "_sdserial", "USB serial ports.", 0, serial_methods};
PyMODINIT_FUNC PyInit__sdserial(void) { return PyModuleDef_Init(&serial_module); }

/* ---- native ------------------------------------------------------------- */
static PyObject* double_value(PyObject* self, PyObject* value) { return PyNumber_Add(value, value); }
static PyMethodDef native_methods[] = {{"double_value", double_value, METH_O, "double_value(n) -> n + n"}, {NULL, NULL, 0, NULL}};
static struct PyModuleDef native_module = {PyModuleDef_HEAD_INIT, "native", "Example of a native module.", 0, native_methods};
PyMODINIT_FUNC PyInit_native(void) { return PyModuleDef_Init(&native_module); }
