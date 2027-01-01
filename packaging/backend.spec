from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

root = Path(SPECPATH).parent
models = root / '.build' / 'retrieval-models'
resources = [(str(models / name), 'retrieval-models') for name in (
    'encoder.json', 'encoder.onnx', 'reranker.json', 'reranker.onnx', 'LICENSE-BGE.txt', 'LICENSE-MiniLM.txt')]
resources.append((str(root / 'browser' / 'extension' / 'platforms.json'), 'browser/extension'))
resources.append((str(root / 'packaging' / 'retrieval-models.md'), 'retrieval-models'))
a = Analysis(
    [str(root / 'run.py')],
    pathex=[str(root)],
    hiddenimports=['papermaster.bridge', 'papermaster.updates'],
    datas=copy_metadata('pymupdf') + copy_metadata('pymupdf-layout') + collect_data_files('pymupdf.layout') + resources,
    excludes=['PySide6', 'PyQt6', 'PyQt5', 'PySide2', 'tkinter', 'matplotlib', 'IPython', 'pytest',
              'scipy', 'pandas', 'torch', 'fontTools', 'PIL', 'lxml', 'brotli', 'brotlicffi'],
)
pyz = PYZ(a.pure)
agent = EXE(pyz, a.scripts, [], exclude_binaries=True, name='papermaster', console=True)
collection = COLLECT(agent, a.binaries, a.datas, name='papermaster-agent')
