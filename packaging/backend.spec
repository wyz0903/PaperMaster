from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / 'run.py')],
    pathex=[str(root)],
    hiddenimports=['papermaster.bridge', 'papermaster.migration', 'papermaster.numbering'],
    excludes=['PySide6', 'PyQt6', 'PyQt5', 'PySide2', 'tkinter', 'matplotlib', 'IPython', 'pytest',
              'numpy', 'scipy', 'pandas', 'torch'],
)
pyz = PYZ(a.pure)
agent = EXE(pyz, a.scripts, [], exclude_binaries=True, name='papermaster-agent', console=True)
collection = COLLECT(agent, a.binaries, a.datas, name='papermaster-agent')
