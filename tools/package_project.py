"""Build a distributable source ZIP from an allowlist. Never include private runtime state."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from launchpad.scoring import FIELDS, MODELS, formula_catalog

START_FILES=("START-HERE.txt","start_local.py","Start-on-Mac.command","Start-on-Windows.cmd")
PATTERNS=(*START_FILES,"run.py","manage.py","README.md","API.md","ARCHITECTURE.md","SCORING.md","VALIDATION.md",
          "requirements.txt","package.json","Dockerfile","compose.yaml",".env.example",".dockerignore",".gitignore",
          "tests/media/sample.jpg","tests/media/sample.mp4","tests/media/sample.mp3","web/*.html","web/*.js","web/*.css","web/*.svg","launchpad/*.py","launchpad/*.mjs","migrations/*.sql",
          "tools/*.py","tests/*.py","tests/*.mjs","infra/*.tf",".github/workflows/*.yml",".vscode/tasks.json")

def build(output):
    output=output.resolve(); output.parent.mkdir(parents=True,exist_ok=True)
    paths=sorted({p for pattern in PATTERNS for p in ROOT.glob(pattern) if p.is_file() and not p.is_symlink()})
    required={*START_FILES,"run.py","web/app.js","web/ui.js","README.md","migrations/001_initial.sql","launchpad/billing.py","launchpad/credential_files.py",
              "migrations/003_credits.sql","migrations/004_reference_scores.sql","manage.py","launchpad/host_tokens.py",".env.example"}
    assert required <= {p.relative_to(ROOT).as_posix() for p in paths}
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    assignments = [line.strip() for line in template.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if sorted(assignments) != ["APIFY_BACKUP_TOKENS=", "APIFY_TOKEN="] or "apify_api_" in template.lower():
        raise ValueError("Keep .env.example blank. Store private Apify tokens in .env.")
    with ZipFile(output,"x",ZIP_DEFLATED,compresslevel=7) as archive:
        for p in paths:
            name = "Launchpad/" + p.relative_to(ROOT).as_posix()
            if p.name == ".env.example":
                archive.writestr(name, template)
            else:
                archive.write(p, name)
        catalogs=[(p,None,FIELDS) for p in ("Instagram","TikTok")]+[(p,m,f) for m,(p,f) in MODELS.items()]
        for platform,model,_ in catalogs:
            with archive.open("Launchpad/formulas/"+(model or platform)+".csv","w") as f:
                for line in formula_catalog(platform,model): f.write(line)
    with ZipFile(output) as archive:
        assert archive.testzip() is None
        names=archive.namelist()
        assert not any("/.private/" in n or n.endswith((".key",".enc",".token",".pem",".sqlite",".env",".pyc",".media")) for n in names)
        assert [n for n in names if n.endswith(".mp4")] == ["Launchpad/tests/media/sample.mp4"]
        for platform,model,fields in catalogs:
            assert len(archive.read("Launchpad/formulas/"+(model or platform)+".csv").splitlines())==3**len(fields)+1
    print(json.dumps({"path":str(output),"files":len(names),"bytes":output.stat().st_size,"sha256":hashlib.sha256(output.read_bytes()).hexdigest()}))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    build(parser.parse_args().output)
