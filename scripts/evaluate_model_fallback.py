"""Run a read-only cell-location benchmark on existing engineering workbooks."""
from pathlib import Path
import hashlib
import json
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import Config
from src import model_fallback as fallback
from src.equipment_list_writer import DEFAULT_MAPPING, load_mapping, resolve_value_with_source
from src.server import extract_excel
from src.valve_parser import _read_cells


def main():
    cfg = Config()
    mapping = load_mapping(DEFAULT_MAPPING)
    source = ROOT / "data" / "冗余过滤Data sheet" / "00 收集的Excel"
    results = []
    # Existing rule outputs are reference values, not independently reviewed gold labels.
    # Disable supplementation while obtaining those reference values.
    import os
    previous = os.environ.get("MODEL_FALLBACK_ENABLED")
    os.environ["MODEL_FALLBACK_ENABLED"] = "false"
    try:
        for path in sorted(source.glob("*.xls")):
            if len(results) >= 30:
                break
            extracted = extract_excel(path)
            details = extracted.get("关联明细") or []
            if not details:
                continue
            detail = details[0]
            if not detail.get("位号") or not detail.get("PID号"):
                continue
            cells = _read_cells(path)
            digest = hashlib.sha256(path.read_bytes() + DEFAULT_MAPPING.read_bytes()).hexdigest()
            context = {"detail": detail, "public": extracted.get("公共参数") or {}, "source_file": path.name}
            pid_by_tag = {}
            for d in details:
                if d.get("位号") and d.get("PID号"):
                    pid_by_tag.setdefault(fallback._normalized(d["位号"]), set()).add(str(d["PID号"]).strip())
            all_tags = set(pid_by_tag)
            regions = fallback._rule_regions(cells, {c: mapping["columns"][str(c)] for c in (17, 18)}, pid_by_tag)
            for column in (17, 18):
                if len(results) >= 30:
                    break
                rule = mapping["columns"][str(column)]
                expected, _ = resolve_value_with_source(rule, context, 1, column)
                if expected is None or str(expected).strip().casefold() in {"", "n/a", "tbd", "na"}:
                    continue
                prompt, visible, labels = fallback._context(cells, column, rule, detail["位号"], digest, all_tags, regions)
                started = time.monotonic()
                result = {"label_id": None, "value_id": None}
                cached = False
                inference_error = None
                if labels:
                    try:
                        result, cached = fallback._locate(cfg, prompt)
                    except Exception as error:
                        inference_error = type(error).__name__
                value = None
                if result["label_id"] in labels and result["value_id"] in visible:
                    checked = fallback._validated(cells, result["label_id"], result["value_id"], column, rule, detail["位号"], all_tags)
                    if checked:
                        value = checked[0]
                status = "abstained" if value is None else "agrees" if fallback._normalized(value) == fallback._normalized(expected) else "differs"
                if inference_error:
                    status = "error"
                row = {"file": path.name, "column": column, "expected_rule_value": expected,
                       "model_value": value, "status": status, "location": result,
                       "seconds": round(time.monotonic() - started, 3), "cached": cached}
                if inference_error:
                    row["inference_error"] = inference_error
                results.append(row)
                print(json.dumps(row, ensure_ascii=True), flush=True)
    finally:
        if previous is None:
            os.environ.pop("MODEL_FALLBACK_ENABLED", None)
        else:
            os.environ["MODEL_FALLBACK_ENABLED"] = previous
    report = {"comparison": "masked-reference cell-location evaluation; rule values are not manual gold labels",
              "counts": {s: sum(r["status"] == s for r in results) for s in ["agrees", "differs", "abstained", "error"]},
              "cases": results}
    output = ROOT / "outputs" / "model_fallback_evaluation.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(output), "counts": report["counts"]}), flush=True)


if __name__ == "__main__":
    main()
