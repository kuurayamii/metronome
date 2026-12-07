"""Ajustes persistentes (JSON en el directorio de configuración del usuario)."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir

from metronome_bpm import APP_NAME

log = logging.getLogger(__name__)


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False)) / "settings.json"


def data_dir() -> Path:
    return Path(user_data_dir(APP_NAME, appauthor=False))


@dataclass
class Settings:
    #: Nombre del dispositivo loopback ("" = salida predeterminada).
    loopback_device: str = ""
    #: Etiqueta del dispositivo de salida del clic ("" = predeterminado).
    output_device: str = ""
    volume: float = 0.7
    muted: bool = False
    #: Ajuste fino de sincronía: positivo = el clic suena más tarde.
    offset_ms: int = 0
    beats_per_bar: int = 4
    auto_follow: bool = True
    getsongbpm_api_key: str = ""

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        path = path or config_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            log.warning("Ajustes ilegibles en %s; uso los valores por defecto", path)
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self, path: Path | None = None) -> None:
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
