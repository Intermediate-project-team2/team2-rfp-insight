"""단계별(parsing / chunking / metadata / pipeline) 제출 패키지를 코드로 만든다.

사용(저장소 루트에서):
  python -I -X utf8 scripts/build_submission.py --data-root <데이터 폴더>

만드는 것
  dist/rfp_data_pipeline_submission/   git·노션에 올려도 되는 파일만 (README.md, manifest.json, 단계별 report·notebooks·code·validation)
  submission_local_only/               원문이 든 결과 파일(파싱 jsonl, 표 데이터, 청크 jsonl, 메타데이터 CSV·xlsx, 출력이 든 노트북). 올리지 않음
  submission/                          git 에 올리는 안내: README.md(원본 파일 링크), manifest.json, notion_upload_list.md

원본은 src/, notebooks/, docs/ 에 한 곳으로 두고 패키지는 거기서 복사해 만든다(손으로 복사하지 않는다).
올려도 되는지는 이름이 아니라 내용으로 판정한다: 후보 파일을 scripts/check_public_files.py 의 Scanner 로 훑어 하나라도 걸리면 local_only 로 보낸다.
노트북은 출력을 줄 단위로 가려서(본문·이름·경로가 든 출력은 삭제, 수·통계·그래프는 유지) 넣는다.
마지막에 dist 전체를 다시 검사해 걸리면 실패(종료 코드 1)로 끝낸다.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_public_files import HANGUL, Scanner, output_text  # noqa: E402

REPO = HERE.parent
PKG = "rfp_data_pipeline_submission"
PLOT_OK = re.compile(r"plt\.|\.plot\(|\.bar\(|\.hist\(|savefig|sns\.")
PLOT_BAD = re.compile(r"get_pixmap|imshow|Image\.open|pixmap|\.render|cv2|fitz|pymupdf")
STAGES = ("parsing", "chunking", "metadata", "pipeline")

# (원본 경로[저장소 기준 r:, 데이터 폴더 기준 d:], 단계, 하위 폴더, 영어 이름, 한국어 설명)
NB = "notebooks/"
FILES = [
    ("r:docs/data/RFP_파싱_검증_보고서.md", "parsing", "report", "rfp_parsing_validation_report.md", "파싱·청킹·메타데이터 검증 보고서(청킹 과정에서 발견한 파싱 오류와 개선 절 포함)"),
    ("r:docs/parsing/parsing_notebook_outline.md", "parsing", "report", "parsing_notebook_outline.md", "파싱 노트북 목차와 읽는 순서"),
    ("r:notebooks/parsing_step_by_step.ipynb", "parsing", "notebooks", "parsing_step_by_step.ipynb", "파싱 전체 이야기 노트북(본체)"),
    ("r:notebooks/01_hwp_direct_extraction.ipynb", "parsing", "notebooks", "01_hwp_direct_extraction.ipynb", "HWP 직접 추출 근거 노트북"),
    ("r:notebooks/02_pdf_direct_extraction.ipynb", "parsing", "notebooks", "02_pdf_direct_extraction.ipynb", "PDF 추출 근거 노트북"),
    ("r:notebooks/03_hwp_pdf_comparison.ipynb", "parsing", "notebooks", "03_hwp_pdf_comparison.ipynb", "HWP·PDF 비교 근거 노트북"),
    ("r:notebooks/표_HTML_결과_확인.ipynb", "parsing", "notebooks", "table_html_check.ipynb", "표 HTML 결과 확인 노트북"),
    ("r:notebooks/핵심정보_쪽번호_확인.ipynb", "parsing", "notebooks", "key_info_pages_check.ipynb", "핵심 정보 쪽 번호 확인 노트북"),
    ("d:파싱_최종본/검증보고서.md", "parsing", "validation", "parsing_final_validation.md", "파싱 최종본 통합 검증 결과"),
    ("d:parsed/스키마검증.md", "parsing", "validation", "schema_check.md", "파싱 결과 형식(스키마) 검증"),
    ("d:parsed/표검증.md", "parsing", "validation", "table_check.md", "표 글자 대조 검증"),
    ("r:docs/chunking/README.md", "chunking", "report", "chunking_readme.md", "청킹 결과 설명"),
    ("d:chunks/README.md", "chunking", "report", "chunks_readme.md", "청크 파일 설명(데이터 폴더판)"),
    ("d:chunks/chunk_validation.md", "chunking", "validation", "chunk_validation.md", "청킹 전수 검사 결과"),
    ("d:chunks/chunk_quality_check.md", "chunking", "validation", "chunk_quality_check.md", "숫자·근거 보존 품질 검사"),
    ("d:chunks/chunk_quality_check.json", "chunking", "validation", "chunk_quality_check.json", "품질 검사 수치"),
    ("d:chunks/chunk_check.json", "chunking", "validation", "chunk_check.json", "전수 검사 수치"),
    ("d:chunks/chunk_rule_check.json", "chunking", "validation", "chunk_rule_check.json", "청킹 규칙 확인 수치"),
    ("d:chunks/chunk_boundary_review.md", "chunking", "validation", "chunk_boundary_review.md", "쪽 경계 표 검토 요약"),
    ("d:chunks/chunk_boundary_review.csv", "chunking", "validation", "chunk_boundary_review.csv", "쪽 경계 표 검토표"),
    ("d:chunks/chunk_schema_validation.md", "chunking", "validation", "chunk_schema_check.md", "청크 스키마 검증"),
    ("d:chunks/chunk_tokens.json", "chunking", "validation", "chunk_token_length.json", "토큰 길이"),
    ("d:chunks/chunk_run_log.md", "chunking", "validation", "chunk_run_log.md", "청킹 실행 기록"),
    ("d:chunks/chunk_manifest.json", "chunking", "validation", "chunk_manifest.json", "입력·코드·결과 해시와 핵심 수치"),
    ("d:chunks/chunk_short_chunks.md", "chunking", "validation", "chunk_short_review.md", "짧은 청크 분류"),
    ("d:chunks/chunk_input_check.md", "chunking", "validation", "chunk_input_check.md", "청킹 입력 점검"),
    ("d:chunks/chunk_manual_review_notes.md", "chunking", "validation", "chunk_visual_review_notes.md", "눈으로 읽은 점검 메모"),
    ("d:chunks/chunk_sample_check.md", "chunking", "validation", "chunk_sample_check.md", "표본 대조 결과"),
    ("r:notebooks/chunking_step_by_step.ipynb", "chunking", "notebooks", "chunking_step_by_step.ipynb", "청킹 단계별 노트북"),
    ("r:docs/data/1_메타데이터_필드.md", "metadata", "report", "metadata_fields.md", "메타데이터 필드 설명"),
    ("r:docs/data/2_공고요약_스키마.md", "metadata", "report", "summary_schema.md", "공고 요약 스키마"),
    ("r:docs/data/데이터_설계서_최종.md", "metadata", "report", "data_design.md", "데이터 설계서"),
    ("r:docs/data/핵심정보_위치_탐색.md", "metadata", "report", "key_info_location_study.md", "핵심 정보 위치 탐색"),
    ("r:docs/data/핵심정보_쪽번호.csv", "metadata", "validation", "key_info_pages.csv", "핵심 정보 쪽 번호표"),
    ("r:docs/pipeline/improvement_log.csv", "pipeline", "validation", "improvement_log.csv", "개선 이력 관리표"),
    ("r:docs/pipeline/anomaly_trace.md", "pipeline", "validation", "anomaly_trace.md", "이상 사례 원인 단계 분류"),
    ("r:docs/pipeline/pipeline_flow.png", "pipeline", "report", "pipeline_flow.png", "피드백 루프 흐름도"),
    ("r:docs/pipeline/notebook_chapter_feedback_loop.md", "pipeline", "report", "notebook_chapter_feedback_loop.md", "노트북 장 조각(청킹 노트북용)"),
]
CODE_DIRS = [("src/parsers", "parsing", "parsers"), ("src/compare", "parsing", "compare"), ("src/review", "parsing", "review"),
             ("src/chunking", "chunking", "chunking"), ("src/pipeline", "pipeline", "pipeline"), ("scripts", "pipeline", "scripts")]
META_CODE = ("build_metadata.py", "apply_team_decisions.py")
LOCAL = [("d:파싱_최종본/rfp_parsed_final.jsonl", "parsing", "rfp_parsed_final.jsonl"), ("d:파싱_최종본/tables.jsonl", "parsing", "tables.jsonl"),
         ("d:chunks/baseline_1000_200.jsonl", "chunking", "baseline_1000_200.jsonl"), ("d:chunks/structure_chunks.jsonl", "chunking", "structure_chunks.jsonl"),
         ("d:chunks/chunk_review_sample.md", "chunking", "review_chunk_samples.md"), ("d:공유자료/최종/메타데이터_98건.csv", "metadata", "metadata_98.csv"),
         ("d:공유자료/최종/메타데이터_98건.xlsx", "metadata", "metadata_98.xlsx"), ("d:공유자료/최종/메타데이터_100건.csv", "metadata", "metadata_100.csv")]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lines(p: Path) -> int:
    return sum(1 for _ in p.open(encoding="utf-8"))


def sanitize_notebook(nb: dict, sc: Scanner) -> tuple[dict | None, dict]:
    """출력을 줄 단위로 가린 노트북과 통계. 코드·마크다운(source)에 걸리는 것이 있으면 (None, 통계)."""
    stat = {"outputs_kept": 0, "outputs_dropped": 0, "images_kept": 0}
    for i, c in enumerate(nb["cells"]):
        if sc.scan_text("".join(c.get("source", []))) or c.get("attachments"):
            return None, {"reason": f"cell {i} {c['cell_type']} source or attachment"}
    for c in nb["cells"]:
        keep = []
        for o in c.get("outputs", []):
            bad = bool(sc.scan_text(output_text(o))) or o.get("output_type") == "error"
            if not bad and any(m.startswith("image/") for m in o.get("data", {})):
                src = "".join(c.get("source", []))
                if PLOT_OK.search(src) and not PLOT_BAD.search(src):
                    stat["images_kept"] += 1
                else:
                    bad = True
            if bad:
                stat["outputs_dropped"] += 1
            else:
                keep.append(o)
                stat["outputs_kept"] += 1
        if c["cell_type"] == "code":
            c["outputs"] = keep
    ks = nb.get("metadata", {}).get("kernelspec", {})
    nb["metadata"] = {"kernelspec": {"display_name": ks.get("display_name", "Python 3"), "language": "python", "name": ks.get("name", "python3")}}
    return nb, stat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--dist", default=str(REPO / "dist"))
    ap.add_argument("--local-only", default=str(REPO / "submission_local_only"))
    a = ap.parse_args()
    data = Path(a.data_root).resolve()
    dist, local = Path(a.dist) / PKG, Path(a.local_only)
    for d in (dist, local):
        if d.exists():
            shutil.rmtree(d)
    sc = Scanner(data)
    t0 = time.strftime("%Y-%m-%d %H:%M:%S")
    entries, excluded = [], []

    def resolve(spec):
        kind, rel = spec.split(":", 1)
        return (REPO if kind == "r" else data) / rel

    def to_local(src: Path, stage: str, name: str, why: str):
        dst = local / stage / ("excluded" if why != "contains_source_text_by_design" else "results") / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        excluded.append({"name": f"{stage}/{name}", "reason": why})

    def add(src: Path, stage: str, sub: str, name: str, desc: str, origin: str = ""):
        if not src.exists():
            excluded.append({"name": f"{stage}/{sub}/{name}", "reason": "source file missing"})
            return
        dst = dist / stage / sub / name
        if src.suffix == ".ipynb":
            nb, stat = sanitize_notebook(json.loads(src.read_text(encoding="utf-8")), sc)
            if nb is None:
                to_local(src, stage, name, stat["reason"])
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            extra = stat
        else:
            hits = sc.scan_bytes(name, src.read_bytes())
            bad = [k for _, k in hits if not k.startswith(("image", "binary_"))]
            if bad:
                to_local(src, stage, name, "scan: " + ",".join(sorted(set(bad))))
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            extra = {}
        entries.append({"path": f"{stage}/{sub}/{name}", "stage": stage, "description": desc, "origin": origin, "sha256": sha(dst), "bytes": dst.stat().st_size, **extra})

    for spec, stage, sub, name, desc in FILES:
        add(resolve(spec), stage, sub, name, desc, spec[2:] if spec.startswith("r:") else "")
    for rel, stage, dirname in CODE_DIRS:
        for p in sorted((REPO / rel).rglob("*")):
            if p.is_file() and p.suffix in (".py", ".md") and "__pycache__" not in p.parts and not (rel == "scripts" and p.name == ".gitkeep"):
                sub = Path("code") / dirname / p.relative_to(REPO / rel)
                add(p, stage, str(sub.parent), p.name, f"코드 {rel}/{p.relative_to(REPO / rel).as_posix()}", p.relative_to(REPO).as_posix())
    for n in META_CODE:
        add(REPO / "src/parsers" / n, "metadata", "code", n, f"메타데이터 코드 {n}", f"src/parsers/{n}")

    # ---- 로컬 전용(원문 포함) ----
    local_rows = []
    for spec, stage, name in LOCAL:
        src = resolve(spec)
        if src.exists():
            dst = local / stage / "results" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            local_rows.append({"path": f"{stage}/results/{name}", "sha256": sha(dst), "bytes": dst.stat().st_size,
                               "lines": lines(dst) if dst.suffix in (".jsonl", ".csv", ".md") else None})
    for spec, stage, sub, name, _ in FILES:
        if name.endswith(".ipynb") and resolve(spec).exists():
            dst = local / stage / "notebooks_with_outputs" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(resolve(spec), dst)

    # ---- 수치(코드가 파일에서 읽음) ----
    nums = {}
    final = data / "파싱_최종본/rfp_parsed_final.jsonl"
    if final.exists():
        nums["parsed_pages"] = lines(final)
        nums["parsed_documents"] = len({json.loads(x)["doc_id"] for x in final.open(encoding="utf-8")})
        nums["parsed_final_sha256_16"] = sha(final)[:16]
    if (data / "파싱_최종본/tables.jsonl").exists():
        nums["tables"] = lines(data / "파싱_최종본/tables.jsonl")
    for n, k in (("baseline_1000_200.jsonl", "chunks_baseline"), ("structure_chunks.jsonl", "chunks_structure")):
        if (data / "chunks" / n).exists():
            nums[k] = lines(data / "chunks" / n)
    meta = data / "공유자료/최종/메타데이터_98건.csv"
    if meta.exists():
        nums["metadata_rows"] = lines(meta) - 1
        nums["metadata_sha256_16"] = sha(meta)[:16]
    am = data / "improvement/anomaly_measures.json"
    if am.exists():
        m = json.loads(am.read_text(encoding="utf-8"))
        nums["improvement_log_rows"] = lines(REPO / "docs/pipeline/improvement_log.csv") - 1
        nums["table_boundary_undecided"] = m.get("boundary_undecided")

    # ---- README·manifest(코드가 채움) ----
    desc = {"parsing": "HWP·PDF 원본 → 쪽 단위 글·표(파싱 최종본). 보고서, 노트북, 파싱 코드, 파싱 검증 결과",
            "chunking": "파싱 최종본 → 청크(기준 1000/200, 구조 기반). 노트북, 청킹 코드, 청킹 검증 결과",
            "metadata": "공고별 메타데이터(예산·기간·마감·공고번호)와 요약 스키마. 필드 설명, 생성 코드",
            "pipeline": "파싱→검증→청킹→검증→이상 추적→개선 이력을 한 번에 돌리는 진입점과 피드백 루프 문서, 개선 이력표"}
    for st in STAGES:
        mine = [e for e in entries if e["stage"] == st]
        body = [f"# {st}", "", desc[st], "", f"만든 시각 {t0} · 검수 상태 **팀원 확인 전**", "", "| 파일 | 설명 | SHA-256 앞 16자 |", "|---|---|---|"]
        body += [f"| `{e['path'][len(st) + 1:]}` | {e['description']} | {e['sha256'][:16]} |" for e in mine if not e["path"].split("/")[1] == "code" or e["path"].endswith("README.md")]
        ncode = sum(1 for e in mine if e["path"].split("/")[1] == "code")
        body += ["", f"코드 파일 {ncode}개는 `code/` 아래(목록은 manifest.json).", ""]
        if st == "parsing":
            body += [f"- 문서 {nums.get('parsed_documents')}개, 쪽 {nums.get('parsed_pages')}줄, 표 {nums.get('tables')}개 · 파싱 최종본 해시 앞 16자 `{nums.get('parsed_final_sha256_16')}`"]
        if st == "chunking":
            body += [f"- 청크: 기준(1000/200) {nums.get('chunks_baseline')}개, 구조 기반 {nums.get('chunks_structure')}개"]
        if st == "metadata":
            body += [f"- 메타데이터 {nums.get('metadata_rows')}행 · 해시 앞 16자 `{nums.get('metadata_sha256_16')}`"]
        if st == "pipeline":
            body += [f"- 개선 이력 {nums.get('improvement_log_rows')}줄, 표 이음 판정 미정 {nums.get('table_boundary_undecided')}곳"]
        body += ["", "**원문이 든 결과 파일(파싱 jsonl, 표 데이터, 청크 jsonl, 검수용 표본, 메타데이터 CSV·xlsx)은 이 패키지에 없습니다.** 원문이 있어 git·노션에 올리지 않고 `submission_local_only/`에만 둡니다.",
                 "다시 만드는 방법: 데이터 폴더에 원본을 두고 `python -I -X utf8 src/pipeline/run_pipeline.py --root <데이터 폴더>`(저장된 파싱 결과 읽기) 또는 `--reparse`(원본에서 전체 재추출).", ""]
        (dist / st).mkdir(parents=True, exist_ok=True)
        (dist / st / "README.md").write_text("\n".join(body), encoding="utf-8")
        entries.append({"path": f"{st}/README.md", "stage": st, "description": f"{st} 단계 안내", "sha256": sha(dist / st / "README.md"), "bytes": (dist / st / "README.md").stat().st_size})

    top = [f"# RFP 데이터 파이프라인 제출 패키지", "", f"만든 시각 {t0} · 검수 상태 **팀원 확인 전** · 제출 방식(어디에 무엇을 내는지)은 **미확정**", "",
           "읽는 순서: `parsing/` → `chunking/` → `metadata/` → `pipeline/`(피드백 루프와 개선 이력). 각 폴더는 `report/`, `notebooks/`, `code/`, `validation/` 순으로 봅니다.", "",
           "| 폴더 | 내용 | 파일 수 |", "|---|---|---|"]
    top += [f"| `{st}/` | {desc[st]} | {sum(1 for e in entries if e['stage'] == st)} |" for st in STAGES]
    top += ["", "## 실행 방식", "",
            "- **Demo(원문 없이 읽기)**: 이 패키지의 노트북은 출력을 가려 둔 상태로 읽을 수 있습니다. 노트북은 입력 파일을 읽으므로 원문 없이는 처음부터 다시 실행되지 않습니다.",
            "- **Full(로컬)**: 원문이 든 데이터 폴더가 있을 때 `python -I -X utf8 pipeline/code/rerun.py --data-root <데이터 폴더> [--notebooks]`로 작업 폴더를 만들어 파이프라인(과 노트북)을 다시 실행합니다.",
            "", "## 원문 포함 파일", "", "`submission_local_only/`에만 있으며 git·노션에 올리지 않습니다(`.gitignore`로 추적 제외).", ""]
    (dist / "README.md").write_text("\n".join(top), encoding="utf-8")
    rerun = HERE / "rerun_template.py"
    if rerun.exists():
        shutil.copy2(rerun, dist / "pipeline/code/rerun.py")
        entries.append({"path": "pipeline/code/rerun.py", "stage": "pipeline", "description": "패키지 안에서 작업 폴더를 만들어 재실행", "sha256": sha(dist / "pipeline/code/rerun.py"), "bytes": 0})
    manifest = {"made_at": t0, "status": "팀원 확인 전", "numbers": nums, "files": sorted(entries, key=lambda e: e["path"]),
                "excluded_from_package": excluded, "local_only": local_rows}
    (dist / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    for e in manifest["files"]:
        if e["path"] == "pipeline/code/rerun.py":
            e["bytes"] = (dist / e["path"]).stat().st_size

    # ---- local_only README ----
    for st in ("parsing", "chunking", "metadata"):
        rd = local / st
        if rd.exists():
            (rd / "README.md").write_text(f"# {st} (로컬 전용)\n\n원문이 있어 git·노션에 올리지 않는 파일입니다. 이 폴더는 `.gitignore`로 추적에서 제외됩니다.\n\n"
                                          "다시 만드는 방법: `python -I -X utf8 src/pipeline/run_pipeline.py --root <데이터 폴더>`(또는 `--reparse`). 노트북의 원본 출력은 `notebooks_with_outputs/`에 있습니다.\n\n"
                                          + "\n".join(f"- `{r['path'][len(st) + 1:]}` · SHA-256 {r['sha256'][:16]} · {r['bytes']:,}바이트" for r in local_rows if r["path"].startswith(st + "/")) + "\n", encoding="utf-8")

    # ---- 최종 검사: 패키지 전체 ----
    fails = []
    for p in sorted(Path(dist).rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(dist).as_posix()
        if HANGUL.search(rel):
            fails.append((rel, "hangul_file_name"))
        for _, k in sc.scan_bytes(p.name, p.read_bytes()):
            if k.startswith("image") and rel.endswith("pipeline_flow.png"):
                continue
            if k == "image_output" and rel.endswith(".ipynb"):
                continue  # 그래프만 그리는 셀의 그림(sanitize_notebook 이 셀 코드로 이미 판정, 개수는 manifest 의 images_kept)
            if not k.startswith("binary_"):
                fails.append((rel, k))
    # ---- git 에 올리는 안내(submission/) ----
    sub = REPO / "submission"
    sub.mkdir(exist_ok=True)
    (sub / "manifest.json").write_text(json.dumps({k: manifest[k] for k in ("made_at", "status", "numbers", "files", "excluded_from_package")}, ensure_ascii=False, indent=1), encoding="utf-8")
    nl = ["# 노션 업로드 목록", "", f"`dist/{PKG}/` 안의 파일만 올립니다(원문이 든 파일은 없음, 검사 통과분). 만든 시각 {t0}.", "", "| 파일(영어 이름) | 설명 |", "|---|---|"]
    nl += [f"| `{e['path']}` | {e['description']} |" for e in manifest["files"] if not e["path"].split("/")[1] == "code" or e["path"].endswith(("run_pipeline.py", "rerun.py"))]
    (sub / "notion_upload_list.md").write_text("\n".join(nl) + "\n", encoding="utf-8")
    ORIG = {"parsing": ["docs/data/RFP_파싱_검증_보고서.md", "docs/parsing/parsing_notebook_outline.md", "notebooks/parsing_step_by_step.ipynb", "notebooks/01_hwp_direct_extraction.ipynb",
                        "notebooks/02_pdf_direct_extraction.ipynb", "notebooks/03_hwp_pdf_comparison.ipynb", "src/parsers/"],
            "chunking": ["docs/chunking/", "notebooks/chunking_step_by_step.ipynb", "src/chunking/"],
            "metadata": ["docs/data/1_메타데이터_필드.md", "docs/data/2_공고요약_스키마.md", "docs/data/데이터_설계서_최종.md", "src/parsers/build_metadata.py", "src/parsers/apply_team_decisions.py"],
            "pipeline": ["src/pipeline/", "docs/pipeline/", "scripts/"]}
    rd = ["# 제출 안내", "", f"만든 시각 {t0} · 검수 상태 **팀원 확인 전** · 제출 방식(어디에 무엇을 내는지) **미확정**", "",
          "원본은 `src/`, `notebooks/`, `docs/`에 한 곳으로 두며 이 폴더에는 복사하지 않고 링크만 둡니다. 별도 제출 패키지는 `python -I -X utf8 scripts/build_submission.py --data-root <데이터 폴더>`가 `dist/`에 만듭니다(git 추적 제외).", ""]
    for st in STAGES:
        rd += [f"## {st}", "", desc[st], ""] + [f"- [{o}](../{o})" for o in ORIG[st]] + [""]
    rd += ["## 원문이 든 파일", "", "파싱 최종본 jsonl, 표 데이터, 청크 jsonl, 검수용 표본, 메타데이터 CSV·xlsx는 원문이 있어 올리지 않습니다. `submission_local_only/`(추적 제외)에 있고 `python -I -X utf8 src/pipeline/run_pipeline.py`로 다시 만듭니다.", "",
           "## 핵심 수치(코드가 파일에서 읽음)", ""] + [f"- {k}: {v}" for k, v in nums.items()] + [""]
    (sub / "README.md").write_text("\n".join(rd), encoding="utf-8")

    res = {"files_in_package": len(manifest["files"]), "excluded": len(excluded), "local_only_files": len(local_rows), "final_scan_failures": fails}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    for x in excluded:
        print("  [제외]", x["name"], "←", x["reason"])
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
