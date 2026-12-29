from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "image-editor" / "config.json"
MAX_RECENT = 10


@dataclass
class Config:
    last_dir: str = ""            # folder of the last opened/saved image
    jpeg_quality: int = 95        # export quality for JPEG / WebP
    proxy_max_side: int = 2000    # longest side of the live-preview proxy
    export_format: str = "jpg"    # last format chosen in Export…
    recent: list = field(default_factory=list)   # recently opened files, newest first

    @staticmethod
    def load() -> "Config":
        if CONFIG_PATH.exists():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                c = Config()
                for k in asdict(c):
                    if k in data:
                        setattr(c, k, data[k])
                if not isinstance(c.recent, list):
                    c.recent = []
                return c
            except Exception:
                pass
        return Config()

    def add_recent(self, path) -> None:
        p = str(Path(path).resolve())
        self.recent = [p] + [r for r in self.recent if r != p]
        del self.recent[MAX_RECENT:]

    def save(self) -> None:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
