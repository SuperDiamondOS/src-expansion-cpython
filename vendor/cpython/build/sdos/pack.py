#!/usr/bin/env python3
"""pack.py BUILD.tar OUTPUT.zip LIB: the standard library for SDOS as one file.

Taken from LIB (Lib of the CPython source), with the SDOS modules in build/sdos/Lib added (a
file of the same name replaces the original). Stored without compression, each
module as source and as bytecode. Runs in the repository root, Python 3.13.
"""
import io
import py_compile
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

SDOS = Path('vendor/cpython/build/sdos/Lib')
PLACE = '/SDOS/PROGRAMS/CPYTHON/lib/python313.zip/'
# Needs what SDOS does not have yet: processes that share memory, Tk, installers.
SKIP = {'test', 'tests', 'idlelib', 'turtledemo', 'ensurepip', 'tkinter', 'msilib', '__pycache__', 'site-packages'}
# threading.py also has the flag of the SDPython module, for scripts made for both.
APPEND = {'threading.py': b'\n# SDOS: scripts for SDPython ask for this first.\navailable = True\n'}


def main():
    if sys.version_info[:2] != (3, 13):
        sys.exit('Packing the CPython library needs Python 3.13')
    files = {}
    for root in (Path(sys.argv[3]), SDOS):
        for path in sorted(root.rglob('*')):
            name = path.relative_to(root)
            if path.is_file() and path.suffix in ('.py', '.txt') and not SKIP & set(name.parts):
                files[name.as_posix()] = path.read_bytes()
    with tarfile.open(sys.argv[1]) as built:
        for member in built:
            if '_sysconfigdata' in member.name:
                files[Path(member.name).name] = built.extractfile(member).read()
    for name, extra in APPEND.items():
        files[name] += extra
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as z, tempfile.TemporaryDirectory() as work:
        def add(name, data):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data)
        source, target = Path(work, 'x.py'), Path(work, 'x.pyc')
        for name in sorted(files):
            add(name, files[name])
            if name.endswith('.py'):
                source.write_bytes(files[name])
                py_compile.compile(str(source), str(target), PLACE + name, doraise=True,
                                   invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                add(name + 'c', target.read_bytes())
    Path(sys.argv[2]).write_bytes(out.getvalue())


if __name__ == '__main__':
    main()
