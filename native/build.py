"""Build the three helper libraries into the teresa folder, with MinGW-w64: python native/build.py [beam] [pulse] [search]

Without a name it builds all three. Kinoko is not needed. The search library only fits the Python version that builds it."""
from pathlib import Path
import subprocess
import sys
import sysconfig

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / 'teresa'


def build(name):
    source, target, extra = f'{name}_native.cpp', f'{name}_native.dll', []
    if name == 'search':                                      # a Python extension, the other two are plain DLLs
        target = '_search_native' + sysconfig.get_config_var('EXT_SUFFIX')
        extra = ['-I' + sysconfig.get_path('include'), str(Path(sys.base_prefix) / f'python{sys.version_info.major}{sys.version_info.minor}.dll')]
    made = OUT / ('new-' + target + '.tmp')
    # The relative name keeps this folder's path out of the file.
    subprocess.run(['g++', '-std=c++20', '-O3', '-ffp-contract=off', '-Wall', '-Wextra', '-shared', '-static', source, *extra, '-o', str(made)],
                   check=True, cwd=HERE)
    made.replace(OUT / target)
    print('built', OUT / target)


if __name__ == '__main__':
    names = sys.argv[1:] or ['beam', 'pulse', 'search']
    if set(names) - {'beam', 'pulse', 'search'}:
        sys.exit(__doc__)
    for n in names:
        build(n)
