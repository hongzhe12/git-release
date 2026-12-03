from setuptools import setup

setup(
    name="release-workbench",
    version="0.1.0",
    description="Keyboard-first Git release TUI",
    py_modules=["release_tui"],
    install_requires=["textual==8.2.8"],
    entry_points={"console_scripts": ["release-tui=release_tui:main"]},
)
