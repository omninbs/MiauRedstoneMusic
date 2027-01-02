"""Replay exported acceptance inputs on fresh isolated Paper worlds."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from paper_dense_full import driver, replay


def check(path, folder, origin):
    meta = json.loads(path.with_suffix('.json').read_text(encoding='utf8'))
    digest = hashlib.sha256(Path(meta['song']).read_bytes()).hexdigest()
    if digest != meta['source_sha256']:
        raise ValueError('input changed after compilation')
    source = driver.SERVER
    driver.ensure_plugin()
    for i, mode in enumerate(('silent','worldedit')):
        target = folder/path.stem/mode
        with tempfile.TemporaryDirectory(dir=driver.CACHE, prefix='full-') as tmp:
            root = Path(tmp)
            for name in ('paper.jar','eula.txt'):
                shutil.copyfile(source/name,root/name)
            for name in ('libraries','versions','cache'):
                shutil.copytree(source/name,root/name)
            (root/'plugins').mkdir()
            jar = root/'plugins'/'PaperVerify.jar'
            shutil.copy2(driver.PLUGIN_JAR,jar)
            with patch.multiple(driver, SERVER=root, PLUGIN_DIR=root/'plugins'/'PaperVerify',
                                PLUGIN_JAR=jar, SERVER_PROPERTIES=driver.SERVER_PROPERTIES,
                                print_sound_report=driver.print_sound_report):
                try:
                    replay(path,meta,[origin+i*2307,64,2048+i*7],mode,target)
                finally:
                    if (root/'last_run.log').is_file() and target.is_dir():
                        shutil.copyfile(root/'last_run.log',target/'server.log')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    files = sorted(args.source.glob('*_denseLR.schem'))
    if not files:
        parser.error('no schematics')
    for i, path in enumerate(files):
        check(path, args.out, 16000+5000*i)
