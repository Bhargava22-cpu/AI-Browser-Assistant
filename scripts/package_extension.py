"""Package only the built extension, with manifest.json at the ZIP root."""
import argparse
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
args = parser.parse_args()
build = root / 'frontend/extension-dist'
if not (build / 'manifest.json').is_file():
    raise SystemExit('Run npm run build:extension in frontend/ first')
args.output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(args.output, 'w', zipfile.ZIP_DEFLATED) as archive:
    for file in sorted(build.rglob('*')):
        if file.is_file():
            archive.write(file, file.relative_to(build))
print(f'Extension packaged: {args.output}')
