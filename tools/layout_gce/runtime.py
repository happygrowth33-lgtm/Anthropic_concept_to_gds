"""Read-only subset of one verified linux/amd64 ORFS image. No Docker daemon needed."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / 'runtime'
TOKEN_URL = ('https://auth.docker.io/token?service=registry.docker.io'
             '&scope=repository:openroad/orfs:pull')


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as data:
        for chunk in iter(lambda: data.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fetch(digest, expected_size, output):
    with urlopen(TOKEN_URL, timeout=40) as response:
        token = json.load(response)['token']
    require(not any(c in token for c in '"\r\n\\'), 'Unexpected registry token')
    # Keep the anonymous public registry token out of the process list.
    subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '480',
                    '--proto', '=https', '--config', '-', '--output', str(output),
                    'https://registry-1.docker.io/v2/openroad/orfs/blobs/' + digest],
                   input=('header = "Authorization: Bearer ' + token + '"\n').encode(), check=True)
    require(output.stat().st_size == expected_size and 'sha256:' + sha(output) == digest,
            'ORFS blob verification failed')


def prepare():
    require(platform.system() == 'Linux' and platform.machine() == 'x86_64',
            'This OpenROAD worker needs x86-64 Linux')
    data = json.loads((ROOT / 'runtime.json').read_text())
    print('ORFS', data['image'], flush=True)
    checks = data['sha256']
    for digest, layer in data['layers'].items():
        missing = {}
        for source, dest in layer['files'].items():
            path = RUNTIME / dest
            require(not Path(dest).is_absolute() and '..' not in Path(dest).parts,
                    'Invalid runtime path')
            if not path.is_file() or sha(path) != checks[dest]:
                missing[source] = dest
        if not missing:
            continue
        print('Fetching verified image layer', digest[:19], layer['bytes'], 'bytes', flush=True)
        with tempfile.TemporaryDirectory(dir=str(ROOT)) as tmp:
            archive = Path(tmp) / 'layer'
            fetch(digest, layer['bytes'], archive)
            with tarfile.open(str(archive), 'r|gz', bufsize=1024*1024) as stream:
                for member in stream:
                    name = member.name[2:] if member.name.startswith('./') else member.name
                    if name not in missing or not member.isfile():
                        continue
                    dest = missing[name]
                    target = RUNTIME / dest
                    target.parent.mkdir(parents=True, exist_ok=True)
                    partial = Path(tmp) / 'file'
                    with stream.extractfile(member) as src, partial.open('wb') as sink:
                        shutil.copyfileobj(src, sink, 1024*1024)
                    require(sha(partial) == checks[dest], 'Unexpected content ' + name)
                    partial.chmod(0o700 if dest in ('lib/ld-linux-x86-64.so.2',
                                                  'bin/openroad') else 0o600)
                    partial.replace(target)
                    del missing[name]
                    if not missing:
                        break
        require(not missing, 'ORFS layer missing required runtime files')
    require(all(sha(RUNTIME / f) == value for f, value in checks.items()),
            'Runtime verification failed')
    print('Verified', len(checks), 'runtime files', flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    prepare()
