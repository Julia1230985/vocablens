from setuptools import setup

APP = ['vocablens.py']
DATA_FILES = []
OPTIONS = {
    'argv_emulation': False,
    'plist': {
        'CFBundleName': 'VocabLens',
        'CFBundleIdentifier': 'com.vocablens.desktop',
        'CFBundleVersion': '1.0.0',
        'CFBundleShortVersionString': '1.0',
        'LSBackgroundOnly': False,
        'NSAccessibilityUsageDescription': 'VocabLens needs Accessibility access to read selected text from any application.',
    },
    'packages': ['pynput', 'requests', 'certifi', 'urllib3', 'charset_normalizer', 'idna'],
    'includes': [
        'AppKit', 'Quartz', 'Vision', 'HIServices',
        'ApplicationServices', 'Foundation', 'CoreFoundation',
        'objc',
        'pynput.keyboard._darwin',
        'pynput.mouse._darwin',
        'pyperclip',
    ],
    'frameworks': [],
}

setup(
    name='VocabLens',
    app=APP,
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    setup_requires=['py2app'],
)
