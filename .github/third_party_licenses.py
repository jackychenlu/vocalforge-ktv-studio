"""列出打包進 EXE 的第三方元件與授權全文，隨下載檔一起附上。

用法：python .github/third_party_licenses.py > THIRD-PARTY-LICENSES.txt
"""

import re
import sys
from importlib.metadata import distribution
from pathlib import Path


def bundled(name: str, found: dict) -> dict:
    """從 name 開始，收集它執行時需要的所有套件。"""
    dist = distribution(name)
    if dist.metadata["Name"] not in found:
        found[dist.metadata["Name"]] = dist
        for requirement in dist.requires or []:
            if ";" not in requirement:
                bundled(re.match(r"[\w.-]+", requirement).group(), found)
    return found


def section(title: str, text: str) -> None:
    print("\n" + "=" * 80 + f"\n{title}\n" + "=" * 80 + "\n")
    print(text.strip())


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print("VocalForge KTV Studio contains the following open source software.")
    print("FFmpeg, yt-dlp and the AI packages are not in this download. The app fetches them on first start.")
    # Windows 版 Python 的授權檔也包含 Tcl/Tk、OpenSSL、zlib 等內附元件
    section(f"Python {sys.version.split()[0]}", (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8"))
    for name, dist in [*bundled("customtkinter", {}).items(), ("PyInstaller", distribution("pyinstaller"))]:
        files = [f for f in dist.files or [] if re.search(r"(licen[sc]e|copying|notice)", f.name, re.I)]
        if not files:
            raise SystemExit(f"{name} 沒有附授權檔")
        section(f"{name} {dist.version}", "\n\n".join(f.locate().read_text(encoding="utf-8") for f in files))


main()
