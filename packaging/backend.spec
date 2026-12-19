from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / 'run.py')],
    pathex=[str(root)],
    hiddenimports=['papermaster.bridge', 'papermaster.updates'],
    datas=copy_metadata('pymupdf'),
    excludes=['PySide6', 'PyQt6', 'PyQt5', 'PySide2', 'tkinter', 'matplotlib', 'IPython', 'pytest',
              'numpy', 'scipy', 'pandas', 'torch', 'fontTools', 'PIL', 'lxml', 'brotli', 'brotlicffi'],
)
pyz = PYZ(a.pure)
agent = EXE(pyz, a.scripts, [], exclude_binaries=True, name='papermaster-agent', console=True)
collection = COLLECT(agent, a.binaries, a.datas, name='papermaster-agent')
