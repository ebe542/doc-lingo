"""Explicit Windows user-font installation; no passwords or silent elevation."""

import ctypes
import os
import sys
from pathlib import Path

from .book import _sha256_file
from .fonts import read_faces


def _register(path, label):
    import winreg

    key_name = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
        try:
            previous, _ = winreg.QueryValueEx(key, label)
        except FileNotFoundError:
            previous = None
        if previous is not None and previous != str(path):
            raise FileExistsError(f"A different font is already registered as {label}")
        # Register persistently only after Windows accepted the resource.
        added = ctypes.windll.gdi32.AddFontResourceExW(str(path), 0, None)
        if not added:
            raise OSError(f"Windows rejected font: {path}")
        try:
            winreg.SetValueEx(key, label, 0, winreg.REG_SZ, str(path))
        except OSError:
            ctypes.windll.gdi32.RemoveFontResourceExW(str(path), 0, None)
            raise
    # WM_FONTCHANGE to top-level windows, with a bounded wait.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001D, 0, 0, 0x0002, 1000, None)


def install_user_font(source):
    """Install one validated file for this account, preserving existing registrations."""
    if sys.platform != "win32":
        raise OSError("Automatic font installation is currently supported on Windows only")
    source = Path(source).resolve()
    faces = read_faces(source)
    if any(face["variable"] for face in faces):
        raise ValueError("Install variable fonts manually; axis selection is not supported")
    directory = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Fonts"
    directory.mkdir(parents=True, exist_ok=True)
    digest = _sha256_file(source)
    destination = directory / (digest + source.suffix.lower())
    created = False
    try:
        if not destination.exists():
            with destination.open("xb") as stream:
                created = True
                stream.write(source.read_bytes())
        if _sha256_file(destination) != digest:
            raise ValueError("Installed font file differs from the requested font")
        label = " & ".join(
            face["full_name"] or face["postscript_name"] or "Unnamed font" for face in faces
        )
        _register(destination, label + " (TrueType)")
    except Exception:
        if created:
            destination.unlink()
        raise
    return destination


def offer_installation(state, *, ask=input, notify=print):
    """Ask once; declining/EOF never installs. Record individual outcomes for users."""
    files = sorted({file for row in state["fonts"] for file in row.get("install_files", [])})
    if not files:
        return []
    notify("Font files proposed for installation:\n" + "\n".join(files))
    try:
        answer = ask(f"Install these {len(files)} font files for the current user? [y/N] ")
    except EOFError:
        return []
    if answer.strip().lower() not in {"y", "yes", "j", "ja"}:
        return []
    results = []
    for file in files:
        try:
            path = install_user_font(file)
            message = f"Installed: {path}"
        except (OSError, ValueError) as error:
            message = (
                f"Could not install {file}: {error}. Open the font in Windows and use Install "
                "or Install for all users. Any required elevation is handled by Windows."
            )
        notify(message)
        results.append(message)
    notify("Restart Scribus before phase 2 so it can detect the installed fonts.")
    return results
