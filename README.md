# CPython for SDOS

An expansion for [SDOS](https://github.com/SuperDiamondOS/SDOS) that adds the real Python 3.13
(x86_64) next to the built-in SDPython.

It cannot be built alone: it uses the C library, the headers and the build scripts of SDOS.

## Build

Clone this repository into `src_expansions/cpython` of an SDOS checkout. The folder must have this name.

```sh
git clone https://github.com/SuperDiamondOS/SDOS.git
cd SDOS
git clone https://github.com/SuperDiamondOS/src-expansion-cpython.git src_expansions/cpython
```

Build SDOS as its `BUILD.MD` describes, with the expansion selected:

```sh
EXPANSIONS='cpython' ARCH=x86_64 ./build.sh
ARCH=x86_64 ./package.sh --mbr-img
```

The build machine (Linux or WSL) also needs `python3.13`. `./build.sh` in this folder builds only this
expansion, into `dist/x86_64/expansions/cpython/filesystem` of SDOS; both ways share one cache.

In SDOS: `PYTHON3 /SDOS/EXAMPLES/PYTHON/THREADS.PY`

## The source of CPython

It is not in this repository. The first build downloads the newest 3.13 release from
[python.org](https://www.python.org/downloads/source/) into `vendor/cpython/source/Python-<version>`,
without its tests, documentation and the parts for other systems. Later builds use what is there and
need no internet.

| What you want | How |
|---|---|
| A certain version | `CPYTHON_SOURCE_VERSION=3.13.17 EXPANSIONS='cpython' ARCH=x86_64 ./build.sh` |
| The newest version again | Delete `vendor/cpython/source` and build |
| Your own copy | Unpack `Python-3.13.x.tar.xz` into `vendor/cpython/source` |

Without `CPYTHON_SOURCE_VERSION`, the newest version in that folder is built. Only 3.13 works: the SDOS
modules and the installed library belong to it. Tested with 3.13.18, whose checksum the build verifies.
Other versions are used as python.org sends them.

## What is here

| Folder | Content |
|---|---|
| `vendor/cpython/build` | How it is built: `source.py`, `recipe.py`, `sdos/build.sh`, `sdos/pack.py` |
| `vendor/cpython/build/sdos` | The SDOS modules `sdos`, `serial`, `native`, `ssl`, and a README with what works and what does not |
| `vendor/zlib` | zlib 1.3.1, unmodified |
| `static_files` | The example |

## Security

Please report security problems privately: [security policy](.github/SECURITY.md).

## Licence

The SDOS parts are under the GNU GPL version 3, see `LICENSE`. CPython (PSF licence) and zlib have their
own licences, in `vendor/*/licenses`; the build puts them into the image.
