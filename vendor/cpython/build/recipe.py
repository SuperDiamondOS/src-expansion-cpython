"""CPython for SDOS (x86_64), built on vendor/musl; used by src_expansions/cpython.

The unit gets PYTHON3.BIN. The library goes to /SDOS/PROGRAMS/CPYTHON/lib.
source.py finds or downloads the source of CPython.
"""
import importlib.util
import shutil
from pathlib import Path

ROOT = Path('vendor/cpython')
SDOS = ROOT / 'build/sdos'
PLACE = 'SDOS/PROGRAMS/CPYTHON/lib/'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(b):
    library = load('sdos_musl', 'vendor/musl/build/recipe.py')
    sysroot = library.sysroot(b)
    source = load('sdos_cpython_source', ROOT / 'build/source.py').find(ROOT / 'source')
    work = Path('build/vendor/cpython/x86_64')
    built, program, modules = work / 'cpython.tar', work / 'PYTHON3.BIN', work / 'python313.zip'
    lib = library.files(source / 'Lib')
    used = [*library.files(Path('vendor/zlib'), skip=('licenses',)), *library.files(Path('vendor/bearssl/inc')), *library.files(Path('vendor/bearssl/src'))]
    api = [Path('src/files/SDOS/LIBS/USB/SERIAL.LIB/serial.h'), *sorted(Path('src/files/SDOS/LIBS/KERNEL.LIB').glob('*.h'))]
    b.cached_command(built, [*library.files(source), SDOS / 'build.sh', SDOS / '_sdosmodule.c', SDOS / '_sdtls.c', *used, *api, *library.tools(), sysroot],
                     ['sh', str(SDOS / 'build.sh'), str(sysroot), str(built), str(source)], 'Building vendor cpython')
    host = shutil.which('python3.13') or 'python3'
    b.cached_command(modules, [built, SDOS / 'pack.py', *lib, *library.files(SDOS / 'Lib')],
                     [host, '-I', str(SDOS / 'pack.py'), str(built), str(modules), str(source / 'Lib')], 'Packing the CPython library')
    b.cached_command(program, [built], ['sh', '-c', 'tar -xOf "$1" ./PYTHON3.BIN > "$2"', 'sh', str(built), str(program)], 'Unpacking PYTHON3.BIN')
    # os.py and lib-dynload are how the interpreter recognises its library folder.
    b.installed[PLACE + 'python313.zip'] = modules
    b.installed[PLACE + 'python3.13/os.py'] = source / 'Lib/os.py'
    b.installed[PLACE + 'python3.13/lib-dynload/README.TXT'] = SDOS / 'README.TXT'
    b.installed[PLACE + 'python3.13/site-packages/README.TXT'] = SDOS / 'README.TXT'
    return [], [str(program)]
