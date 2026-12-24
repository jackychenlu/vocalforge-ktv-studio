"""記住每支影片分離出來的音軌，換 key、混合比例或影片格式時不必重新跑 AI 分離。"""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

INDEX_NAME = ".vocalforge_stems.json"


def _signature(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


class StemIndex:
    """索引存在輸出資料夾；來源影片、分離設定或音軌檔有任何變動就不沿用。"""

    def __init__(self, output_dir: str, log_fn: Callable[[str], None]):
        self._dir = Path(output_dir)
        self._file = self._dir / INDEX_NAME
        self.log = log_fn

    def _load(self) -> dict[str, dict[str, list]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            self.log(f"  ⚠️ 無法讀取分離紀錄，將重新分離：{e}")
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _key(video: str, options: dict[str, object]) -> str:
        path = Path(video).resolve()
        return json.dumps([str(path), _signature(path), options], ensure_ascii=False, sort_keys=True)

    def find(self, video: str, options: dict[str, object]) -> tuple[str, str] | None:
        """回傳可沿用的 (人聲, 伴奏) 路徑。"""
        entry = self._load().get(self._key(video, options))
        if not isinstance(entry, dict):
            return None
        paths = []
        for role in ("vocal", "instrumental"):
            try:
                name, size, mtime = entry[role]
                path = self._dir / os.path.basename(name)
                if _signature(path) != [size, mtime]:
                    return None
            except (KeyError, TypeError, ValueError, OSError):
                return None
            paths.append(str(path))
        return paths[0], paths[1]

    def remember(self, video: str, options: dict[str, object], vocal: str, instrumental: str) -> None:
        try:
            data = self._load()
            data[self._key(video, options)] = {
                "vocal": [os.path.basename(vocal), *_signature(Path(vocal))],
                "instrumental": [os.path.basename(instrumental), *_signature(Path(instrumental))],
            }
            temp = self._file.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temp, self._file)
        except OSError as e:
            self.log(f"  ⚠️ 無法記錄分離結果，下次會重新分離：{e}")
