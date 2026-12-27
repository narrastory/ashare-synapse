"""Rebuild the database from raw/ using local files only."""
import sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
if (ROOT/'reports/deep.json').exists():raise SystemExit('Deep database installed. Run python update.py to refresh it.')
for command in ['prepare.py','sources.py','suspensions.py --offline','compare.py','statements.py --offline','build.py','verify.py']:
    name,*args=command.split()
    print('Running',name,flush=True)
    subprocess.run([sys.executable,'-u',str(ROOT/'src'/name),*args],cwd=ROOT,check=True)
