"""Build the Windows measurement extension with the package interpreter's headers."""
from pathlib import Path
import shutil
import subprocess
import sys


root = Path(__file__).resolve().parents[1]
cmake = Path(sys.executable).parent / 'cmake.exe'
target = root / 'build' / 'measurement-arenas'
source = root / 'native' / 'measurement-arenas'
subprocess.run([cmake, '-S', source, '-B', target, '-G', 'Visual Studio 17 2022', '-A', 'x64',
                f'-DPython_EXECUTABLE={sys.executable}'], check=True)
subprocess.run([cmake, '--build', target, '--config', 'Release'], check=True)
shutil.copy2(target / 'Release' / '_measurement_arenas.pyd', root / 'app' / '_measurement_arenas.pyd')
