"""Entry point for PyInstaller's windowed bootloader."""

from multiprocessing import freeze_support

if __name__ == "__main__":
    freeze_support()
    from pid_tune.desktop import main

    raise SystemExit(main())
