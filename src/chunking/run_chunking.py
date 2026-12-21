"""청킹 전체 실행: 기준선 → 구조 기반 → 검사 → 검증 문서. 파싱 최종본이 바뀌면 이것만 다시 실행한다.

사용(프로젝트 루트에서): python -I -X utf8 src/chunking/run_chunking.py [데이터 폴더]
출력: data/processed/baseline_1000_200.jsonl, structure_chunks.jsonl, chunk_check.json, chunk_validation.md
"""
import contextlib
import io
import json
import platform
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_chunks  # noqa: E402
import check_input  # noqa: E402
import check_rules  # noqa: E402
import build_manifest  # noqa: E402
import check_quality  # noqa: E402
import check_tokens  # noqa: E402
import audit_page_quality  # noqa: E402
import make_boundary_overrides  # noqa: E402
import explore_input  # noqa: E402
import review_short_chunks  # noqa: E402
import review_table_boundaries  # noqa: E402
import sample_check  # noqa: E402
import write_docs  # noqa: E402
import chunk_baseline  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure  # noqa: E402

DOC = """# 청킹 검증

만든 시각 {now} · 입력 `{input}` ({stamp} 판) · 다시 만들기: `python -I -X utf8 src/chunking/run_chunking.py`

## 방식

| 항목 | 기준(1000/200) `baseline_1000_200.jsonl` | 구조 기반 `structure_chunks.jsonl` |
|---|---|---|
| 자르는 곳 | 문단을 1000자까지 채우고 끝 200자를 겹침 | 요구사항 번호, 제목, 표 경계. 겹침 없음 |
| 길이 상한 | 1000자 | 1000자, 요구사항 1800자 (머리말 포함) |
| 표 | 따로 다루지 않음 | 상한을 넘을 때만 행 단위로 나누고 머리 행을 반복 |
| 긴 요구사항 | 따로 다루지 않음 | 번호·명칭 행을 조각마다 반복, `parent_id`로 묶음 |
| 청크 머리말 | 없음 | 문서번호, 기관, 사업명, 제목 경로, 요구사항 번호 |

- 문서 98건. R075·R098은 청크를 만들지 않고 R006·R017 청크의 `duplicate_doc_ids`, `duplicate_file_names`에 남긴다.
- 청크 필드: `chunk_id`, `doc_id`, `doc`, `file_name`, `org`, `biz`, `pages`, `page_start`, `page_end`, `table_ids`, `text`, `n_chars`, `method`, `spans`(원문 위치).
  구조 기반은 `chunk_type`, `heading_path`, `req_codes`, `parent_id`, `part`, `n_parts`도 있다.
- 본문이 200자 미만인 제목·도입 문장은 상한 안에서 옆 청크에 붙인다.

## 실측값

{table}

## 읽는 법

- 누락 글자는 빈칸을 뺀 원문 글자 중 어느 청크의 위치(`spans`)에도 없는 수다. '원문과 다른 청크'는 청크 본문이 그 위치의 원문과 다른 수다.
- '표 단위' 지표는 구조 기반의 표 묶음(`chunk_structure.collect`가 정한 표 경계)을 기준으로 센다. 두 방식에 같은 기준을 적용한 값이지만, 그 표 경계가 실제 표와 맞는지를 독립으로 확인한 것은 아니다(경계 표본은 별도 읽기로만 점검).
- 기준 원문은 파싱 최종본이다. 파싱이 PDF에서 놓친 글은 여기서 잡히지 않는다.
- '겹침·반복 비율'은 청크 본문 글자 합이 원문보다 얼마나 많은지다. 기준 방식은 겹침, 구조 기반은 반복한 머리 행이 원인이다.

## 남은 한계

- **검색 성능 미측정.** 임베딩·검색은 담당 범위 밖이라 두 방식 중 어느 쪽이 답을 더 잘 찾는지는 모른다.
- 제목 경로는 줄 앞 번호(Ⅰ., IV., 1., 점 없는 번호 '1 추진배경'; 숫자+단위는 제외)로 추정한다. 번호 목록의 한 항목이 제목으로 잡힌 곳이 있고, 제목 경로가 빈 구조 기반 청크가 있으며, 정확도는 재지 않았다.
- 요구사항 인식은 '요구사항 번호/고유번호/ID' 행이 있는 표만 대상이다. 그 밖의 형식은 일반 표로 처리된다. 사람이 원문과 대조한 정확도는 없다.
- 쪽을 넘긴 요구사항 표는 '다음 쪽이 표로 시작하면 이어짐'으로 판단한다.
- 상한보다 긴 표는 나뉜다. 첫 행이 250자를 넘는 표는 그 행을 머리 행으로 반복하지 않는다. 상한보다 긴 행은 행 안에서 잘린다.
- 머리말이 길면 800자에 가까운 표도 나뉠 수 있다.
- 일반 표는 앞 쪽이 표로 끝나고 다음 쪽이 표로 시작할 때, 칸 수가 같고 앞 표의 머리 행이 다시 나오지 않으면 같은 표로 잇는다(머리 행이 되풀이되는 표는 이미 머리 행이 있어 잇지 않는다). 글 모양만 보는 규칙이라 다른 표를 잘못 잇는 곳이 있을 수 있다. 머리 행이 되풀이되지만 이어진 표인지는 확인하지 못한 후보가 남아 있다(`chunk_rule_check.json`).
- 쪽 그림과 청크를 눈으로 맞춰 보지 않았다. 눈으로 읽은 것은 구조 기반 청크 12개(수정 전 결과), 수정 뒤 3개 청크, 쪽 경계 접합 14·45·38곳(규칙 고치기 전후)뿐이다.
- 길이는 글자 수다. 토큰 수는 재지 않았다.
"""


def step(name, fn, log):
    """한 단계를 실행하고 시간·경고·출력 줄을 log 에 남긴다. 오류가 나면 그대로 멈춘다."""
    buf = io.StringIO()
    t = time.time()
    with warnings.catch_warnings(record=True) as w, contextlib.redirect_stdout(buf):
        warnings.simplefilter("always")
        result = fn()
    sec = round(time.time() - t, 1)
    # 경고는 종류만 적는다(메시지에 경로가 들어 있을 수 있음)
    log.append((name, sec, sorted({x.category.__name__ for x in w}), buf.getvalue().strip().splitlines()))
    print(f"{name}: {sec}초, 경고 {len(w)}건")
    return result


def main(root: Path, override_file: Path | None = None) -> None:
    (root / "data" / "processed").mkdir(parents=True, exist_ok=True)  # 처음 실행하는 폴더에는 data/processed 가 없을 수 있다
    log = []
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    step("입력 점검 (check_input)", lambda: check_input.main(root), log)
    step("기준 청킹 (chunk_baseline)", lambda: chunk_baseline.main(root), log)
    step("표 경계 검수 판정 (make_boundary_overrides)", lambda: make_boundary_overrides.main(root, override_file), log)
    step("구조 기반 청킹 (chunk_structure)", lambda: chunk_structure.main(root, require_overrides=True, override_file=override_file), log)
    result = step("전수 검사 (check_chunks)", lambda: check_chunks.main(root), log)
    step("규칙 확인 (check_rules)", lambda: check_rules.main(root), log)
    step("표본 대조 (sample_check)", lambda: sample_check.main(root), log)
    step("쪽 경계 검토표 (review_table_boundaries)", lambda: review_table_boundaries.main(root), log)
    step("짧은 청크 분류 (review_short_chunks)", lambda: review_short_chunks.main(root), log)
    names = list(result)
    keys = list(dict.fromkeys(k for v in result.values() for k in v))
    table = ["| 항목 | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    table += [f"| {k} | " + " | ".join(f"{result[n].get(k, 0):,}" for n in names) + " |" for k in keys]
    stamp = time.strftime("%m-%d %H:%M", time.localtime((root / C.INPUT).stat().st_mtime))
    (root / "data" / "processed" / "chunk_validation.md").write_text(
        DOC.format(now=time.strftime("%m-%d %H:%M"), input=C.INPUT, stamp=stamp, table="\n".join(table)), encoding="utf-8")
    step("문서 만들기 (write_docs)", lambda: write_docs.main(root), log)
    step("품질 검사: 숫자·근거 보존 (check_quality)", lambda: check_quality.main(root), log)
    step("토큰 길이 (check_tokens)", lambda: check_tokens.main(root), log)
    step("쪽 단위 자동 대조 (audit_page_quality)", lambda: audit_page_quality.main(root), log)
    step("입력 탐색 (explore_input)", lambda: explore_input.main(root), log)
    step("실행 기록·문서 수치 대조 (build_manifest)", lambda: build_manifest.main(root), log)
    import pydantic
    out = ["# 청킹 실행 기록", "",
           f"시작 {started}, 끝 {time.strftime('%Y-%m-%d %H:%M:%S')}. Python {platform.python_version()}, Pydantic {pydantic.VERSION}, {platform.system()}. 오류 없이 끝남(오류가 나면 이 파일은 만들어지지 않는다).", "",
           "| 단계 | 시간(초) | 경고 |", "|---|---|---|"]
    out += [f"| {n} | {sec} | {len(w)}건{(' — ' + '; '.join(w)) if w else ''} |" for n, sec, w, _ in log]
    out += ["", "## 청크 파일과 방식의 대응 (실행 중 출력과 파일에서 직접 확인)", ""]
    for n, _, _, lines in log:
        if "청킹 (" in n:
            out += [f"- {n}: `{lines[0]}`"] if lines else []
    for name, (file, _) in check_rules.FILES.items():
        k = json.loads((root / "data" / "processed" / "chunk_rule_check.json").read_text(encoding="utf-8"))[name]
        out.append(f"- {name} = `{k['파일']}`, 줄 수 {k['줄 수']:,}, method 값 {k['method 값']}")
    (root / "data" / "processed" / "chunk_run_log.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    code_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(code_root))
    from src.config import load_settings  # noqa: E402  (설정은 진입점에서만 읽는다)

    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else code_root, load_settings().override_file)
