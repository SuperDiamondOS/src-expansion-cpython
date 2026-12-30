#!/bin/sh
# build.sh SYSROOT.tar OUTPUT.tar SOURCE: CPython for SDOS (PYTHON3.BIN and the generated
# _sysconfigdata module). Runs in the repository root. Needs Python 3.13 on the
# build machine: it freezes the start-up modules.
set -e
root=$PWD; sysroot=$1; output=$2; source=$3; tools=$root/vendor/musl/build/sdos; here=$root/vendor/cpython/build/sdos
host=$(command -v python3.13) || { echo "Building CPython for SDOS needs python3.13 on this machine" >&2; exit 1; }
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT INT TERM
mkdir "$work/src" "$work/sys" "$work/obj" "$work/out"
tar -xf "$sysroot" -C "$work/sys"
(cd "$source"; tar -cf - .) | tar -xmf - -C "$work/src"
# One time for all files: make must not regenerate what the release contains.
find "$work/src" -exec touch -d @1767225600 {} +
export SDOS_SYSROOT=$work/sys
printf '#!/bin/sh\nexec sh "%s" "$@"\n' "$tools/sdos-gcc" > "$work/cc"; chmod +x "$work/cc"
# SDOS-specific modules become part of the interpreter.
cp "$here/_sdosmodule.c" "$here/_sdtls.c" "$work/src/Modules/"; mkdir "$work/obj/Modules"
printf '*static*\n_sdos _sdserial native _sdosmodule.c -DSDOS_X86_64 -I%s -I%s\n' \
  "$root/src/files/SDOS/LIBS/KERNEL.LIB" "$root/src/files/SDOS/LIBS/USB/SERIAL.LIB" > "$work/obj/Modules/Setup.local"
# zlib (vendor/zlib) and TLS (vendor/bearssl, Lib/ssl.py): two libraries, linked in too.
printf '_sdtls _sdtls.c -I%s %s\nzlib zlibmodule.c -I%s %s\n' "$root/vendor/bearssl/inc" "$work/libbearssl.a" "$root/vendor/zlib" "$work/libz.a" >> "$work/obj/Modules/Setup.local"
library() { # NAME FILES FLAGS...
  name=$1 files=$2; shift 2; mkdir "$work/$name"
  (cd "$work/$name"; echo "$files" | xargs -P "$(nproc)" -n 8 "$work/cc" -O2 -c "$@") && ar rcs "$work/$name.a" "$work/$name"/*.o
}
library libz "$(ls "$root"/vendor/zlib/*.c)" -DHAVE_UNISTD_H
library libbearssl "$(find "$root/vendor/bearssl/src" -name '*.c')" "-I$root/vendor/bearssl/inc" "-I$root/vendor/bearssl/src" -DBR_USE_URANDOM=0 -DBR_USE_UNIX_TIME=0 -DBR_RDRAND=0
# File names in SDOS have no case (helper.py can be listed as HELPER.PY).
external=$work/src/Lib/importlib/_bootstrap_external.py
sed -i -e "s/^_CASE_INSENSITIVE_PLATFORMS_STR_KEY = .*/_CASE_INSENSITIVE_PLATFORMS_STR_KEY = 'win', 'linux'/" \
  -e 's/return not sys.flags.ignore_environment and key in _os.environ/return True/' "$external"
[ "$(grep -c "'win', 'linux'\|return True\$" "$external")" -ge 2 ] || { echo "importlib has changed: adapt build.sh" >&2; exit 1; }
cd "$work/obj"
off() { for m in "$@"; do printf 'py_cv_module_%s=n/a ' "$m"; done; }
{ env PKG_CONFIG=false MODULE_BUILDTYPE=static OPT="-DNDEBUG -O2 -fwrapv" \
    $(off _ctypes _ctypes_test _curses _curses_panel _dbm _gdbm _sqlite3 _ssl _hashlib _lzma _bz2 zlib _uuid _tkinter readline \
      _posixshmem _multiprocessing resource syslog grp _testcapi _testinternalcapi _testlimitedcapi _testclinic _testclinic_limited _testbuffer \
      _testimportmultiple _testmultiphase _testsinglephase _testexternalinspection _xxtestfuzz xxsubtype xxlimited xxlimited_35) \
    ac_cv_file__dev_ptmx=no ac_cv_file__dev_ptc=no ac_cv_buggy_getaddrinfo=no ac_cv_func_epoll_create=no ac_cv_func_epoll_create1=no \
    ac_cv_func_eventfd=no ac_cv_func_timerfd_create=no ac_cv_func_sendfile=no ac_cv_func_copy_file_range=no ac_cv_func_splice=no \
    ac_cv_func_memfd_create=no ac_cv_func_posix_spawn=no ac_cv_func_posix_spawnp=no ac_cv_func_getentropy=no ac_cv_func_sigaltstack=no \
    ac_cv_func_dlopen=no ac_cv_lib_dl_dlopen=no \
    sh ../src/configure --host=x86_64-linux-musl --build=x86_64-pc-linux-gnu --with-build-python="$host" \
    CC="$work/cc" CXX=false AR=ar RANLIB=ranlib READELF=readelf CFLAGS="-w" --prefix=/SDOS/PROGRAMS/CPYTHON \
    --disable-shared --without-ensurepip --disable-ipv6 --disable-test-modules --with-pymalloc --without-mimalloc --with-hash-algorithm=siphash13 &&
  make -j"$(nproc)" python &&
  make -s sharedmods "_PYTHON_HOST_PLATFORM=sdos-x86_64" || true; } > "$work/log" 2>&1
[ -s python ] || { grep -E 'error:|undefined reference|\*\*\*|ld: ' "$work/log" >&2; exit 1; }
objcopy --strip-debug python "$work/python"
python3 "$tools/postlink.py" "$work/python" "$work/out/PYTHON3.BIN"
find . -name '_sysconfigdata*.py' -exec cp {} "$work/out/" \;
# Paths of the temporary build folder mean nothing in SDOS.
sed -i -e "s#$work/cc#cc#g" -e "s#$work#/build#g" "$work"/out/_sysconfigdata*.py
cd "$root"; tar -C "$work/out" --sort=name --mtime=@0 --owner=0 --group=0 -cf "$output" .
