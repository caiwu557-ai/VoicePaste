from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs


datas = [
    ("config.yaml", "."),
    ("prompts/prompt-v4-source.md", "prompts"),
    (
        "models/models--Systran--faster-whisper-small",
        "models/models--Systran--faster-whisper-small",
    ),
]
datas += collect_data_files("opencc")
datas += collect_data_files("faster_whisper")

a = Analysis(
    ["desktop.py"],
    pathex=[],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=datas,
    hiddenimports=["pystray._win32"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoicePaste",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="VoicePaste",
)
