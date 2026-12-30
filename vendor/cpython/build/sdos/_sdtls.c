/* TLS for CPython in SDOS, on BearSSL (vendor/bearssl): the records of one client
   connection, without the socket. Lib/ssl.py is the user of this module. */
#define PY_SSIZE_T_CLEAN
#include "Python.h"
#include "bearssl.h"

/* ---- certificate authorities: one list for all connections --------------- */
static br_x509_trust_anchor* anchors;
static Py_ssize_t anchor_count;

struct Name { unsigned char data[1024]; size_t length; int bad; };
static void name_part(void* to, const void* data, size_t n) {
    struct Name* d = to;
    if (n > sizeof(d->data) - d->length) { d->bad = 1; return; }
    memcpy(d->data + d->length, data, n); d->length += n;
}
static unsigned char* copy(const void* data, size_t n) {
    unsigned char* p = PyMem_Malloc(n ? n : 1); if (p) memcpy(p, data, n);
    return p;
}

/* 1 added, 0 not a usable certificate, -1 no memory */
static int add_anchor(const unsigned char* cert, size_t n) {
    br_x509_decoder_context d; struct Name name; name.length = 0; name.bad = 0;
    br_x509_decoder_init(&d, name_part, &name); br_x509_decoder_push(&d, cert, n);
    br_x509_pkey* key = br_x509_decoder_get_pkey(&d);
    if (!key || name.bad || !name.length) return 0;
    br_x509_trust_anchor a; memset(&a, 0, sizeof(a));
    a.flags = BR_X509_TA_CA; a.pkey = *key; a.dn.len = name.length;
    int ok = (a.dn.data = copy(name.data, name.length)) != NULL;
    if (key->key_type == BR_KEYTYPE_RSA)
        ok = ok && (a.pkey.key.rsa.n = copy(key->key.rsa.n, key->key.rsa.nlen)) && (a.pkey.key.rsa.e = copy(key->key.rsa.e, key->key.rsa.elen));
    else ok = ok && (a.pkey.key.ec.q = copy(key->key.ec.q, key->key.ec.qlen));
    br_x509_trust_anchor* more = ok ? PyMem_Realloc(anchors, (size_t)(anchor_count + 1) * sizeof(a)) : NULL;
    if (!more) return -1;          /* what was copied stays allocated: the program is out of memory */
    anchors = more; anchors[anchor_count++] = a; return 1;
}

static PyObject* add_ca(PyObject* self, PyObject* args) {
    Py_buffer b; if (!PyArg_ParseTuple(args, "y*", &b)) return NULL;
    int rc = add_anchor(b.buf, (size_t)b.len); PyBuffer_Release(&b);
    return rc < 0 ? PyErr_NoMemory() : PyBool_FromLong(rc);
}
static PyObject* ca_count(PyObject* self, PyObject* none) { return PyLong_FromSsize_t(anchor_count); }

/* ---- Engine ---------------------------------------------------------------- */
typedef struct {
    PyObject_HEAD
    br_ssl_client_context client; br_x509_minimal_context x509;
    br_x509_trust_anchor* trusted;   /* own array: add_ca() may move the global one */
    unsigned char* buffer;
} Engine;
#define ENGINE(e) (&(e)->client.eng)

static PyObject* engine_new(PyTypeObject* type, PyObject* args, PyObject* kw) {
    const char* host; Py_buffer entropy; double now;
    if (!PyArg_ParseTuple(args, "sdy*", &host, &now, &entropy)) return NULL;
    if (!*host || entropy.len < 32 || now < 0 || !anchor_count) {
        PyBuffer_Release(&entropy); PyErr_SetString(PyExc_ValueError, "needs a host name, the time, 32 random bytes and certificate authorities"); return NULL;
    }
    Engine* e = (Engine*)type->tp_alloc(type, 0); if (!e) { PyBuffer_Release(&entropy); return NULL; }
    e->buffer = PyMem_Malloc(BR_SSL_BUFSIZE_BIDI);
    e->trusted = (br_x509_trust_anchor*)copy(anchors, (size_t)anchor_count * sizeof(*anchors));
    if (!e->buffer || !e->trusted) { PyBuffer_Release(&entropy); Py_DECREF(e); return PyErr_NoMemory(); }
    br_ssl_client_init_full(&e->client, &e->x509, e->trusted, (size_t)anchor_count);
    br_ssl_engine_set_buffer(ENGINE(e), e->buffer, BR_SSL_BUFSIZE_BIDI, 1);
    unsigned long long t = (unsigned long long)now;
    br_x509_minimal_set_time(&e->x509, (uint32_t)(t / 86400 + 719528), (uint32_t)(t % 86400));   /* days since year 0 */
    br_ssl_engine_inject_entropy(ENGINE(e), entropy.buf, (size_t)entropy.len); PyBuffer_Release(&entropy);
    if (!br_ssl_client_reset(&e->client, host, 0)) { Py_DECREF(e); PyErr_SetString(PyExc_ValueError, "bad host name"); return NULL; }
    return (PyObject*)e;
}
static void engine_free(PyObject* self) {
    Engine* e = (Engine*)self;
    if (e->buffer) { memset(e->buffer, 0, BR_SSL_BUFSIZE_BIDI); PyMem_Free(e->buffer); }
    PyMem_Free(e->trusted); memset(&e->client, 0, sizeof(e->client)); Py_TYPE(self)->tp_free(self);
}

static PyObject* engine_state(PyObject* self, PyObject* none) { return PyLong_FromLong((long)br_ssl_engine_current_state(ENGINE((Engine*)self))); }
static PyObject* engine_error(PyObject* self, PyObject* none) { return PyLong_FromLong(br_ssl_engine_last_error(ENGINE((Engine*)self))); }
static PyObject* engine_version(PyObject* self, PyObject* none) { return PyLong_FromLong((long)br_ssl_engine_get_version(ENGINE((Engine*)self))); }
static PyObject* engine_flush(PyObject* self, PyObject* none) { br_ssl_engine_flush(ENGINE((Engine*)self), 0); Py_RETURN_NONE; }
static PyObject* engine_close(PyObject* self, PyObject* none) { br_ssl_engine_close(ENGINE((Engine*)self)); Py_RETURN_NONE; }

/* Both take what fits and return how much that was. */
static PyObject* put(PyObject* args, br_ssl_engine_context* c, unsigned char* (*place)(const br_ssl_engine_context*, size_t*), void (*done)(br_ssl_engine_context*, size_t)) {
    Py_buffer b; if (!PyArg_ParseTuple(args, "y*", &b)) return NULL;
    size_t room = 0, used = 0; unsigned char* p;
    while (used < (size_t)b.len && (p = place(c, &room)) && room) {
        size_t n = (size_t)b.len - used; if (n > room) n = room;
        memcpy(p, (const char*)b.buf + used, n); done(c, n); used += n;
    }
    PyBuffer_Release(&b); return PyLong_FromSize_t(used);
}
static PyObject* engine_feed(PyObject* self, PyObject* args) { return put(args, ENGINE((Engine*)self), br_ssl_engine_recvrec_buf, br_ssl_engine_recvrec_ack); }
static PyObject* engine_write(PyObject* self, PyObject* args) { return put(args, ENGINE((Engine*)self), br_ssl_engine_sendapp_buf, br_ssl_engine_sendapp_ack); }

static PyObject* engine_take(PyObject* self, PyObject* none) {
    br_ssl_engine_context* c = ENGINE((Engine*)self); size_t n = 0; unsigned char* p = br_ssl_engine_sendrec_buf(c, &n);
    PyObject* data = PyBytes_FromStringAndSize((char*)p, p ? (Py_ssize_t)n : 0);
    if (data && p && n) br_ssl_engine_sendrec_ack(c, n);
    return data;
}
static PyObject* engine_read_into(PyObject* self, PyObject* args) {
    Py_buffer b; if (!PyArg_ParseTuple(args, "w*", &b)) return NULL;
    br_ssl_engine_context* c = ENGINE((Engine*)self); size_t n = 0; unsigned char* p = b.len ? br_ssl_engine_recvapp_buf(c, &n) : NULL;
    if (!p) n = 0;
    if (n > (size_t)b.len) n = (size_t)b.len;
    if (n) { memcpy(b.buf, p, n); br_ssl_engine_recvapp_ack(c, n); }
    PyBuffer_Release(&b); return PyLong_FromSize_t(n);
}
static PyObject* engine_pending(PyObject* self, PyObject* none) {
    size_t n = 0; return PyLong_FromSize_t(br_ssl_engine_recvapp_buf(ENGINE((Engine*)self), &n) ? n : 0);
}

static PyMethodDef engine_methods[] = {
    {"state", engine_state, METH_NOARGS, "CLOSED, SENDREC, RECVREC, SENDAPP, RECVAPP bits."},
    {"error", engine_error, METH_NOARGS, "Last BearSSL error, 0 for none."},
    {"version", engine_version, METH_NOARGS, "Protocol version, 0x0303 for TLS 1.2."},
    {"feed", engine_feed, METH_VARARGS, "feed(data) -> bytes taken from data received from the network"},
    {"take", engine_take, METH_NOARGS, "Bytes to send to the network."},
    {"write", engine_write, METH_VARARGS, "write(data) -> bytes taken for encryption"},
    {"read_into", engine_read_into, METH_VARARGS, "read_into(buffer) -> decrypted bytes"},
    {"pending", engine_pending, METH_NOARGS, "Decrypted bytes that wait."},
    {"flush", engine_flush, METH_NOARGS, "Make a record of what was written."},
    {"close", engine_close, METH_NOARGS, "Start the closing messages."},
    {NULL, NULL, 0, NULL}};
static PyTypeObject engine_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "_sdtls.Engine", .tp_basicsize = sizeof(Engine), .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = engine_new, .tp_dealloc = engine_free,
    .tp_methods = engine_methods, .tp_doc = "Engine(host, unix_time, entropy): one TLS client connection."};

static PyMethodDef methods[] = {
    {"add_ca", add_ca, METH_VARARGS, "add_ca(der) -> was it a usable certificate"},
    {"ca_count", ca_count, METH_NOARGS, "Number of certificate authorities."},
    {NULL, NULL, 0, NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_sdtls", "TLS client records (BearSSL).", -1, methods};

PyMODINIT_FUNC PyInit__sdtls(void) {
    if (PyType_Ready(&engine_type) < 0) return NULL;
    PyObject* m = PyModule_Create(&module); if (!m) return NULL;
#define NUMBER(name) if (PyModule_AddIntConstant(m, #name, BR_##name) < 0) return NULL
    NUMBER(SSL_CLOSED); NUMBER(SSL_SENDREC); NUMBER(SSL_RECVREC); NUMBER(SSL_SENDAPP); NUMBER(SSL_RECVAPP);
    NUMBER(ERR_X509_OK); NUMBER(ERR_X509_EXPIRED); NUMBER(ERR_X509_BAD_SERVER_NAME); NUMBER(ERR_X509_NOT_TRUSTED);
    if (PyModule_AddObjectRef(m, "Engine", (PyObject*)&engine_type) < 0) return NULL;
    return m;
}
