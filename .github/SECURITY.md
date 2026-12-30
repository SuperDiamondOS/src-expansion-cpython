# Security policy

Please **do not open a public issue, discussion or pull request** for a security problem, here or in the projects below.

## Where to report

| The problem is | Report it to |
|---|---|
| in this expansion: the SDOS modules (`sdos`, `serial`, `native`, `ssl`), the build scripts, the example | us, privately |
| in Python, but **only on SDOS** | us, privately |
| in CPython on other systems too | the Python maintainers, as their [security policy](https://devguide.python.org/security/policy/) says |
| in another project, such as zlib (`vendor/zlib`), without SDOS too | the maintainers of that project ([zlib](https://github.com/madler/zlib/security)) |
| in SDOS itself, without Python | [SDOS](https://github.com/SuperDiamondOS/SDOS/security) |

If you are not sure whether it is only on SDOS, report it to us. The Python maintainers do not accept reports about
problems that only a changed or redistributed Python has.

If CPython or zlib already has a fix and this expansion needs a newer version for it, please tell us too.

## Reporting to us

Use GitHub's Private Vulnerability Reporting:

1. Open the [Security tab](https://github.com/SuperDiamondOS/src-expansion-cpython/security) of this repository.
2. Choose **Report a vulnerability**, or go straight to the
   [form](https://github.com/SuperDiamondOS/src-expansion-cpython/security/advisories/new).

Only the maintainers and you can see the report. You need a GitHub account.

It helps to include:

- what an attacker can do, and what they need for it (a script, a file, a USB device, the network);
- the steps or a small script that shows it, and whether the same Python version does it on another system;
- the Python version (`PYTHON3 --version`), the commits of this repository and of SDOS, and whether it was QEMU or a
  real computer;
- the error or a log, if there is one. Remove passwords and other private data first.

This is a hobby project, so there is no promised response time and no reward for reports. Please give us time to fix
the problem before you publish it.

## Supported versions

Only the newest state of the `master` branch gets fixes, built with the newest release of Python 3.13.
