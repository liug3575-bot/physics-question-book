from pathlib import Path
import hashlib
import importlib.util
import json
import shutil
import requests
import time

script_folder = Path(__file__).resolve().parent
application_folder = script_folder if (script_folder / 'main.py').is_file() else script_folder / 'app_v2'
root = application_folder / 'assets' / 'models'
root.mkdir(parents=True, exist_ok=True)
for name in ['rapidocr', 'rapid_layout']:
    source = Path(importlib.util.find_spec(name).origin).parent / 'models'
    destination = root / name
    destination.mkdir(exist_ok=True)
    for file in source.glob('*.onnx'):
        shutil.copy2(file, destination / file.name)
        print('Copied', file.name, file.stat().st_size, flush=True)
target = root / 'formula'
target.mkdir(exist_ok=True)
sizes = {'encoder.onnx':89008136,'decoder.onnx':50952726,'image_resizer.onnx':38967751,'tokenizer.json':24174}
for name, size in sizes.items():
    path = target / name
    if path.exists() and path.stat().st_size == size:
        continue
    url = 'https://github.com/RapidAI/RapidLaTeXOCR/releases/download/v0.0.0/' + name
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=(20,60)) as response:
                response.raise_for_status()
                with path.with_suffix('.part').open('wb') as stream:
                    for chunk in response.iter_content(1024*1024):
                        stream.write(chunk)
            if path.with_suffix('.part').stat().st_size != size:
                raise ValueError('Downloaded model size mismatch')
            path.with_suffix('.part').replace(path)
            print('Downloaded', name, size, flush=True)
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)
manifest = {str(p.relative_to(root)): {'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in root.rglob('*') if p.is_file()}
(root / 'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print('Total MB', round(sum(x['bytes'] for x in manifest.values())/1024**2,1), flush=True)
