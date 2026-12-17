# 제출 안내

만든 시각 2026-12-18 01:15:27 · 검수 상태 **팀원 확인 전** · 제출 방식(어디에 무엇을 내는지) **미확정**

원본은 `src/`, `notebooks/`, `docs/`에 한 곳으로 두며 이 폴더에는 복사하지 않고 링크만 둡니다. 별도 제출 패키지는 `python -I -X utf8 scripts/build_submission.py --data-root <데이터 폴더>`가 `dist/`에 만듭니다(git 추적 제외).

## parsing

HWP·PDF 원본 → 쪽 단위 글·표(파싱 최종본). 보고서, 노트북, 파싱 코드, 파싱 검증 결과

- [docs/data/RFP_파싱_검증_보고서.md](../docs/data/RFP_파싱_검증_보고서.md)
- [docs/parsing/parsing_notebook_outline.md](../docs/parsing/parsing_notebook_outline.md)
- [notebooks/parsing_step_by_step.ipynb](../notebooks/parsing_step_by_step.ipynb)
- [notebooks/01_hwp_direct_extraction.ipynb](../notebooks/01_hwp_direct_extraction.ipynb)
- [notebooks/02_pdf_direct_extraction.ipynb](../notebooks/02_pdf_direct_extraction.ipynb)
- [notebooks/03_hwp_pdf_comparison.ipynb](../notebooks/03_hwp_pdf_comparison.ipynb)
- [src/parsers/](../src/parsers/)

## chunking

파싱 최종본 → 청크(기준 1000/200, 구조 기반). 노트북, 청킹 코드, 청킹 검증 결과

- [docs/chunking/](../docs/chunking/)
- [notebooks/chunking_step_by_step.ipynb](../notebooks/chunking_step_by_step.ipynb)
- [src/chunking/](../src/chunking/)

## metadata

공고별 메타데이터(예산·기간·마감·공고번호)와 요약 스키마. 필드 설명, 생성 코드

- [docs/data/1_메타데이터_필드.md](../docs/data/1_메타데이터_필드.md)
- [docs/data/2_공고요약_스키마.md](../docs/data/2_공고요약_스키마.md)
- [docs/data/데이터_설계서_최종.md](../docs/data/데이터_설계서_최종.md)
- [src/parsers/build_metadata.py](../src/parsers/build_metadata.py)
- [src/parsers/apply_team_decisions.py](../src/parsers/apply_team_decisions.py)

## pipeline

파싱→검증→청킹→검증→이상 추적→개선 이력을 한 번에 돌리는 진입점과 피드백 루프 문서, 개선 이력표

- [src/pipeline/](../src/pipeline/)
- [docs/pipeline/](../docs/pipeline/)
- [scripts/](../scripts/)

## 원문이 든 파일

파싱 최종본 jsonl, 표 데이터, 청크 jsonl, 검수용 표본, 메타데이터 CSV·xlsx는 원문이 있어 올리지 않습니다. `submission_local_only/`(추적 제외)에 있고 `python -I -X utf8 src/pipeline/run_pipeline.py`로 다시 만듭니다.

## 핵심 수치(코드가 파일에서 읽음)

- parsed_pages: 9455
- parsed_documents: 100
- parsed_final_sha256_16: 24938e41c30d3b7f
- tables: 11401
- chunks_baseline: 13260
- chunks_structure: 14568
- metadata_rows: 98
- metadata_sha256_16: 09b01d41905c1ece
- improvement_log_rows: 18
- table_boundary_undecided: 274
