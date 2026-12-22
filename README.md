# Vitalium

What your computer is busy with, in one small window. Part of the ium family.

- Processor, every core, memory, graphics card, disks and network, with the last 30 seconds as a graph
- Battery: time left, power draw, health, capacity and charge cycles
- The six programs that use the most. Hold one to close it
- A live tray icon: the outer ring is the processor, the inner one the memory
- Colours from your wallpaper
- Inside Corium: three small rings on Corium's bar (processor, memory, battery); they keep their size on hover; a click opens the window below them
- English and Turkish

It measures only while its window is open. The tray icon reads two numbers every two seconds.
On battery a separate graphics card is not read, because reading it would keep it awake (the processor's own is always on, so it is read). A button reads it anyway.
Otherwise it is read by a small process of its own: inside the window's process, NVIDIA's library held up drawing. AMD and Intel cards are read from Windows' own counters, the ones Task Manager shows. That process stops a minute after the window closes, so the card can sleep. Starting it wakes the card, so it is started only after the window has arrived, and kept while the window is opened and closed again.

## Opening it

Click the tray icon or press Ctrl + Alt + H (can be changed). Esc or a click outside closes it.

`vitalium --show`, `--here` (next to the pointer, for a button on a bar), `--settings`, `--wait` (start in the background), `--quit`

## Installing it

Windows 10 (1809) or later, 64-bit. With [Corium](https://github.com/MuratBicici/Corium), add Vitalium from Corium's list; that is the smallest download.
On its own: download `Vitalium-<version>-setup.exe` from the latest release and open it; no administrator rights are needed.
The files are not signed, so Windows may say that it does not know the publisher. The portable zip runs from any folder and keeps its data there.

## Settings and updates

Which rings are on Corium's bar, and whether the graphics card is read on battery. Alone, the settings also hold the shortcut, the language, the look of the ium family (dark or light, the wallpaper's colours or your
own) and the updates; inside Corium those last two are in Corium's settings.

An installed Vitalium looks once a day on GitHub for a new version and changes over while its window is closed. The settings can turn that into a question, or off.
It is a plain download: nothing about you or your computer is sent. Run from source, it looks for nothing.

## Privacy

Besides looking for updates, Vitalium does not use the internet. Settings and small copies of program icons stay in `%LOCALAPPDATA%\ium`.

## Known limits

- With several graphics cards, one is shown: the separate one before the processor's own
- AMD and Intel cards show no watts, and their heat only when the driver tells it to Windows
- Programs with administrator rights and services need Windows' permission to be closed
- The installer is not signed, so Windows may show a warning

## Development

    pip install -e ../iumkit -e .[dev]
    python -m vitalium
    pytest
    pyinstaller packaging/vitalium.spec

Without Windows it starts with made-up numbers.

MIT licence, see [LICENSE](LICENSE). Qt is used under the LGPLv3, see [THIRD_PARTY.md](THIRD_PARTY.md).
