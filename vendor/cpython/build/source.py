"""Finds the source of CPython, or downloads it from python.org.

It lies in vendor/cpython/source/Python-<version> of this expansion, outside git:
  CPYTHON_SOURCE_VERSION=3.13.17   this version, downloaded if it is not there
  not set                          the newest version that is there; if there is none,
                                   the newest 3.13 release is downloaded
Only 3.13: the SDOS modules, the library folder and the python3.13 of the build
machine belong to this version.
"""
import hashlib
import os
import re
import shutil
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SERIES = '3.13'
SITE = 'https://www.python.org/ftp/python/'
# Checked releases. Others are trusted as python.org sends them (HTTPS).
SHA256 = {'3.13.18': 'abb0102e6d4ae027509bcb82327d9dd85515b44a3ba8ad538cfc5e9847029f68'}
# Not needed for SDOS: documentation, tests, other systems, and what SDOS cannot run.
LEAVE_OUT = ('Android', 'Doc', 'InternalDocs', 'Mac', 'PC', 'PCbuild', 'iOS',
             'Lib/ensurepip', 'Lib/idlelib', 'Lib/test', 'Lib/tkinter', 'Lib/turtledemo',
             'Tools/c-analyzer', 'Tools/msi', 'Tools/nuget', 'Tools/unicode', 'Tools/wasm')


def open_url(url):
    return urllib.request.urlopen(url, timeout=60)


def number(version):
    return tuple(map(int, version.split('.')))


def present(folder):
    """{version: folder} of the complete sources in this folder."""
    found = {}
    for path in folder.glob('Python-*'):
        version = path.name[len('Python-'):]
        if re.fullmatch(re.escape(SERIES) + r'\.\d+', version) and (path / 'Include/patchlevel.h').is_file():
            found[version] = path
    return found


def newest():
    """The newest release first; a folder can also exist for a release that is not out yet."""
    with open_url(SITE) as page:
        names = set(re.findall(r'href="(%s\.\d+)/"' % re.escape(SERIES), page.read().decode('utf-8', 'replace')))
    if not names:
        raise ValueError('CPython: no %s release found at %s' % (SERIES, SITE))
    return sorted(names, key=number, reverse=True)


def download(version, folder):
    """Returns the new folder, or None if python.org does not have this version."""
    url = '%s%s/Python-%s.tar.xz' % (SITE, version, version)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.new-', dir=folder) as work:
        archive, digest = Path(work, 'source.tar.xz'), hashlib.sha256()
        try:
            with open_url(url) as answer, open(archive, 'wb') as out:
                print('Downloading CPython %s from python.org...' % version, flush=True)
                while data := answer.read(1 << 20):
                    out.write(data)
                    digest.update(data)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
        if SHA256.get(version, digest.hexdigest()) != digest.hexdigest():
            raise ValueError('CPython: %s has another checksum than expected' % url)
        print('SHA-256 %s%s' % (digest.hexdigest(), '' if version in SHA256 else ' (not a checked release)'), flush=True)
        top = 'Python-' + version
        left_out = tuple('%s/%s' % (top, name) for name in LEAVE_OUT)
        with tarfile.open(archive) as source:
            for member in source:
                if not any(member.name == name or member.name.startswith(name + '/') for name in left_out):
                    source.extract(member, work, filter='data')
        if not Path(work, top, 'Include/patchlevel.h').is_file():
            raise ValueError('CPython: %s is not a source release' % url)
        target = folder / top
        if target.exists():     # incomplete, or present() would have found it
            raise ValueError('CPython: %s is incomplete; delete it and build again' % target)
        for attempt in range(10):   # on a Windows disk a virus scanner can hold new files for a moment
            try:
                os.rename(Path(work, top), target)
                break
            except PermissionError:
                time.sleep(1)
        else:
            shutil.copytree(Path(work, top), target)
    return target


def find(folder):
    """The source folder to build from."""
    folder, wanted = Path(folder), os.environ.get('CPYTHON_SOURCE_VERSION', '').strip()
    if wanted and not re.fullmatch(re.escape(SERIES) + r'\.\d+', wanted):
        raise ValueError('CPYTHON_SOURCE_VERSION=%s: SDOS needs a release of Python %s, for example %s'
                         % (wanted, SERIES, max(SHA256, key=number)))
    there = present(folder)
    if wanted in there:
        return there[wanted]
    if there and not wanted:
        return there[max(there, key=number)]
    try:
        for version in [wanted] if wanted else newest():
            source = download(version, folder)
            if source:
                return source
    except OSError as error:
        raise ValueError('CPython: cannot download the source (%s). Unpack Python-%s.x.tar.xz from python.org into %s yourself.'
                         % (error, SERIES, folder)) from error
    raise ValueError('CPython: python.org has no release ' + (wanted or SERIES))
