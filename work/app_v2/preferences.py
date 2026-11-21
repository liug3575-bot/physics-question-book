"""Per-user dialog folders, independent of project content and API settings."""
from __future__ import annotations
import json
import os
from pathlib import Path

from model import atomic_write


class PathPreferences:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(os.environ.get('APPDATA') or Path.home()/'.config')/'PhysicsQuestionEditor'/'paths.json'
        self.data = {key: '' for key in ('import_dir', 'export_dir', 'last_import_dir', 'last_export_dir')}
        try:
            if self.path.stat().st_size <= 65536:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    self.data.update({k:v for k,v in data.items() if k in self.data and isinstance(v,str) and len(v)<4096})
        except (OSError, ValueError, UnicodeError):
            pass

    def start_directory(self, kind):
        if kind not in ('import', 'export'):
            raise ValueError('未知目录类型。')
        home = Path.home()
        for value in (self.data[kind+'_dir'], self.data['last_'+kind+'_dir'], home/('Pictures' if kind=='import' else 'Documents'), home):
            if value and Path(value).is_dir():
                return str(Path(value))
        return str(home)

    def _save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, lambda p:p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'))
        self.data = data

    def set_defaults(self, import_dir, export_dir):
        data = dict(self.data)
        for key, value in (('import_dir',import_dir),('export_dir',export_dir)):
            value = value.strip()
            if value and not Path(value).is_dir():
                raise ValueError('文件夹不存在，请选择已有文件夹，或留空以跟随上次目录。')
            data[key] = str(Path(value).resolve()) if value else ''
        self._save(data)

    def remember(self, kind, directory):
        if kind not in ('import','export') or not Path(directory).is_dir():
            return
        data = dict(self.data)
        data['last_'+kind+'_dir'] = str(Path(directory).resolve())
        self._save(data)
