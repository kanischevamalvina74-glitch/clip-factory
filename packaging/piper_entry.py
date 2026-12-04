"""piper.exe для установщика: тот же интерфейс командной строки, что у пакета piper-tts.

Собирается отдельно от ядра (packaging/piper.spec): Piper распространяется по GPLv3,
поэтому это самостоятельная программа, которую ядро вызывает как внешний процесс.
"""
import sys

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.stdin is not None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    from piper_tts.__main__ import main

    sys.argv[0] = "piper"
    main()
