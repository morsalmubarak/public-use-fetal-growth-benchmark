#!/usr/bin/env python3
"""Build Overleaf upload ZIP with peer-review and competition manuscripts."""

from __future__ import annotations

import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANUSCRIPT = ROOT / "manuscript"
OUT = ROOT / "deliverables" / "overleaf_dual_manuscript_mubarsad012_20260610.zip"

README = """Overleaf upload instructions (dual manuscript package)
======================================================

1. Go to https://www.overleaf.com → New Project → Upload Project
2. Upload this ZIP file.
3. Choose which document to compile:
   - main.tex                              → peer-review / publication manuscript
   - student_research_report_limitations.tex → competition narrative (separate voice)
   - supplement.tex                        → supplementary tables/figures

Set the main document under Menu → Main document before compiling.

Files included
- main.tex
- student_research_report_limitations.tex
- supplement.tex
- references.bib
- tables/   (generated LaTeX tables)
- figures/  (manuscript PNG figures)

Notes
- Both documents use the same underlying data; numbers are aligned.
- student_research_report_limitations.tex is standalone and does not require tables/figures.
- main.tex requires tables/ and figures/ for full compilation.
- Compile main.tex with pdfLaTeX + BibTeX.

Author: Morsal Mubarak
Repository: https://github.com/morsalmubarak/public-use-fetal-growth-benchmark
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README_OVERLEAF.txt", README)
        for name in [
            "main.tex",
            "supplement.tex",
            "references.bib",
            "student_research_report_limitations.tex",
        ]:
            path = MANUSCRIPT / name
            if path.exists():
                zf.write(path, arcname=name)
        for path in sorted((MANUSCRIPT / "tables").glob("*.tex")):
            zf.write(path, arcname=f"tables/{path.name}")
        for path in sorted((MANUSCRIPT / "figures").glob("*.png")):
            zf.write(path, arcname=f"figures/{path.name}")
    print(f"Wrote {OUT}")
    print(f"Size bytes: {OUT.stat().st_size}")


if __name__ == "__main__":
    main()
