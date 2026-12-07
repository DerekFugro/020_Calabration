"""previous_runs.py — has this photo folder been calibrated before?

Saving writes one lens result folder next to the photos (cleanup plan, src/result_names.py):

    <photo folder>\\[NOT_PASSED_]<van>_<camera>_<serial>_Lens_<date>\\
        [NOT_PASSED_]<van>_<camera>_<serial>_REPORT.pdf
        Details\\result.yaml            the app's own record (re-opened by Open results)

Before the cleanup it wrote CAL_<serial>_<YYYYMMDD_HHMMSS>.yaml/.pdf next to the photos;
those are still found (D4).  The newest result is the earlier one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

_NAME = re.compile(r"^(?:NOT_PASSED_)?CAL_(.+)_(\d{8}_\d{6})(?:_\d+)?\.ya?ml$", re.I)
RESULT_YAML = "result.yaml"      # in <lens result folder>\Details\


@dataclass
class PreviousRun:
    yaml_path: Path
    pdf_path: Path | None
    serial: str
    when: datetime
    passed: bool | None
    headline: str

    def text(self) -> str:
        state = {True: "PASS", False: "NOT PASSED", None: "no grade"}[self.passed]
        return f"{self.when:%Y-%m-%d %H:%M}, serial {self.serial}: {state}"


def _in_lens_folder(yaml_path: Path) -> bool:
    from src.result_names import DETAILS, LENS, is_result_folder
    return yaml_path.parent.name == DETAILS and is_result_folder(yaml_path.parent.parent.name, LENS)


def photo_folder_of(yaml_path) -> Path:
    """The photo folder a saved lens YAML belongs to: three up in the new layout, beside it before."""
    p = Path(yaml_path)
    return p.parent.parent.parent if _in_lens_folder(p) else p.parent


def report_of(yaml_path) -> Path | None:
    """The PDF report of a saved lens YAML (new layout or old), or None."""
    p = Path(yaml_path)
    if _in_lens_folder(p):
        return next(iter(sorted(p.parent.parent.glob("*_REPORT.pdf"))), None)
    pdf = p.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def _read(f: Path) -> tuple[bool | None, str, str]:
    """(passed, headline, serial) from a saved YAML; a broken file is still an earlier run."""
    try:
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return None, "", ""
    if not isinstance(d, dict):
        return None, "", ""
    g = d.get("grade") or {}
    if not isinstance(g, dict):
        g = {}
    passed, head = (bool(g["passed"]), str(g.get("headline", ""))) if "passed" in g else (None, "")
    return passed, head, str(d.get("serial_number", ""))


def find_previous(folder: str | Path) -> list[PreviousRun]:
    """Earlier results in *folder*, newest first."""
    from src.result_names import DETAILS, LENS, folder_time, is_result_folder
    out = []
    p = Path(folder)
    if not p.is_dir():
        return out
    for f in p.iterdir():
        if f.is_dir() and is_result_folder(f.name, LENS) and not f.name.lower().startswith("calibration_"):
            y = f / DETAILS / RESULT_YAML
            when = folder_time(f.name)
            if not y.is_file() or when is None:
                continue
            passed, head, serial = _read(y)
            out.append(PreviousRun(y, report_of(y), serial, when, passed, head))
            continue
        m = _NAME.match(f.name)
        if not m:
            continue
        try:
            when = datetime.strptime(m.group(2), "%Y%m%d_%H%M%S")
        except ValueError:
            continue
        passed, head, _s = _read(f)
        out.append(PreviousRun(f, report_of(f), m.group(1), when, passed, head))
    return sorted(out, key=lambda r: r.when, reverse=True)
