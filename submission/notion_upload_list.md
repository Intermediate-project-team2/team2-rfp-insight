# 노션 업로드 목록

`dist/rfp_data_pipeline_submission/` 안의 파일만 올립니다(원문이 든 파일은 없음, 검사 통과분). 만든 시각 2026-12-18 01:15:27.

| 파일(영어 이름) | 설명 |
|---|---|
| `chunking/README.md` | chunking 단계 안내 |
| `chunking/code\chunking/__init__.py` | 코드 src/chunking/__init__.py |
| `chunking/code\chunking/build_manifest.py` | 코드 src/chunking/build_manifest.py |
| `chunking/code\chunking/check_chunks.py` | 코드 src/chunking/check_chunks.py |
| `chunking/code\chunking/check_input.py` | 코드 src/chunking/check_input.py |
| `chunking/code\chunking/check_quality.py` | 코드 src/chunking/check_quality.py |
| `chunking/code\chunking/check_rules.py` | 코드 src/chunking/check_rules.py |
| `chunking/code\chunking/check_tokens.py` | 코드 src/chunking/check_tokens.py |
| `chunking/code\chunking/chunk_baseline.py` | 코드 src/chunking/chunk_baseline.py |
| `chunking/code\chunking/chunk_common.py` | 코드 src/chunking/chunk_common.py |
| `chunking/code\chunking/chunk_structure.py` | 코드 src/chunking/chunk_structure.py |
| `chunking/code\chunking/explore_input.py` | 코드 src/chunking/explore_input.py |
| `chunking/code\chunking/match_hwp_tables.py` | 코드 src/chunking/match_hwp_tables.py |
| `chunking/code\chunking/notebook_stats.py` | 코드 src/chunking/notebook_stats.py |
| `chunking/code\chunking/review_short_chunks.py` | 코드 src/chunking/review_short_chunks.py |
| `chunking/code\chunking/review_table_boundaries.py` | 코드 src/chunking/review_table_boundaries.py |
| `chunking/code\chunking/run_chunking.py` | 코드 src/chunking/run_chunking.py |
| `chunking/code\chunking/sample_check.py` | 코드 src/chunking/sample_check.py |
| `chunking/code\chunking/write_docs.py` | 코드 src/chunking/write_docs.py |
| `chunking/notebooks/chunking_step_by_step.ipynb` | 청킹 단계별 노트북 |
| `chunking/report/chunking_readme.md` | 청킹 결과 설명 |
| `chunking/report/chunks_readme.md` | 청크 파일 설명(데이터 폴더판) |
| `chunking/validation/chunk_boundary_review.csv` | 쪽 경계 표 검토표 |
| `chunking/validation/chunk_boundary_review.md` | 쪽 경계 표 검토 요약 |
| `chunking/validation/chunk_check.json` | 전수 검사 수치 |
| `chunking/validation/chunk_input_check.md` | 청킹 입력 점검 |
| `chunking/validation/chunk_manifest.json` | 입력·코드·결과 해시와 핵심 수치 |
| `chunking/validation/chunk_quality_check.json` | 품질 검사 수치 |
| `chunking/validation/chunk_quality_check.md` | 숫자·근거 보존 품질 검사 |
| `chunking/validation/chunk_rule_check.json` | 청킹 규칙 확인 수치 |
| `chunking/validation/chunk_run_log.md` | 청킹 실행 기록 |
| `chunking/validation/chunk_sample_check.md` | 표본 대조 결과 |
| `chunking/validation/chunk_schema_check.md` | 청크 스키마 검증 |
| `chunking/validation/chunk_short_review.md` | 짧은 청크 분류 |
| `chunking/validation/chunk_token_length.json` | 토큰 길이 |
| `chunking/validation/chunk_validation.md` | 청킹 전수 검사 결과 |
| `chunking/validation/chunk_visual_review_notes.md` | 눈으로 읽은 점검 메모 |
| `metadata/README.md` | metadata 단계 안내 |
| `metadata/report/data_design.md` | 데이터 설계서 |
| `metadata/report/key_info_location_study.md` | 핵심 정보 위치 탐색 |
| `metadata/report/metadata_fields.md` | 메타데이터 필드 설명 |
| `metadata/report/summary_schema.md` | 공고 요약 스키마 |
| `parsing/README.md` | parsing 단계 안내 |
| `parsing/code\compare/__init__.py` | 코드 src/compare/__init__.py |
| `parsing/code\compare/compare.py` | 코드 src/compare/compare.py |
| `parsing/code\compare/data.py` | 코드 src/compare/data.py |
| `parsing/code\compare/hwp.py` | 코드 src/compare/hwp.py |
| `parsing/code\compare/measure.py` | 코드 src/compare/measure.py |
| `parsing/code\compare/paths.py` | 코드 src/compare/paths.py |
| `parsing/code\compare/report.py` | 코드 src/compare/report.py |
| `parsing/code\parsers/README.md` | 코드 src/parsers/README.md |
| `parsing/code\parsers/__init__.py` | 코드 src/parsers/__init__.py |
| `parsing/code\parsers/apply_team_decisions.py` | 코드 src/parsers/apply_team_decisions.py |
| `parsing/code\parsers/audit_graphics.py` | 코드 src/parsers/audit_graphics.py |
| `parsing/code\parsers/build_final.py` | 코드 src/parsers/build_final.py |
| `parsing/code\parsers/build_metadata.py` | 코드 src/parsers/build_metadata.py |
| `parsing/code\parsers/build_tables_html.py` | 코드 src/parsers/build_tables_html.py |
| `parsing/code\parsers/clean_pages.py` | 코드 src/parsers/clean_pages.py |
| `parsing/code\parsers/export_review_md.py` | 코드 src/parsers/export_review_md.py |
| `parsing/code\parsers/extract_pdf.py` | 코드 src/parsers/extract_pdf.py |
| `parsing/code\parsers/glyph_shape.py` | 코드 src/parsers/glyph_shape.py |
| `parsing/code\parsers/glyphs.py` | 코드 src/parsers/glyphs.py |
| `parsing/code\parsers/hwp_reference.py` | 코드 src/parsers/hwp_reference.py |
| `parsing/code\parsers/hwp_to_pdf.py` | 코드 src/parsers/hwp_to_pdf.py |
| `parsing/code\parsers/make_doc_ids.py` | 코드 src/parsers/make_doc_ids.py |
| `parsing/code\parsers/ocr_empty_pages.py` | 코드 src/parsers/ocr_empty_pages.py |
| `parsing/code\parsers/ocr_figures.py` | 코드 src/parsers/ocr_figures.py |
| `parsing/code\parsers/ole.py` | 코드 src/parsers/ole.py |
| `parsing/code\parsers/restore_spacing.py` | 코드 src/parsers/restore_spacing.py |
| `parsing/code\parsers/run_all.py` | 코드 src/parsers/run_all.py |
| `parsing/code\parsers/split_rows.py` | 코드 src/parsers/split_rows.py |
| `parsing/code\parsers/validate_schema.py` | 코드 src/parsers/validate_schema.py |
| `parsing/code\parsers/validate_tables.py` | 코드 src/parsers/validate_tables.py |
| `parsing/code\parsers/verify_all.py` | 코드 src/parsers/verify_all.py |
| `parsing/code\review/api_targets.py` | 코드 src/review/api_targets.py |
| `parsing/code\review/compare_tables.py` | 코드 src/review/compare_tables.py |
| `parsing/code\review/compare_text.py` | 코드 src/review/compare_text.py |
| `parsing/code\review/direct_result.py` | 코드 src/review/direct_result.py |
| `parsing/code\review/hwp_features.py` | 코드 src/review/hwp_features.py |
| `parsing/code\review/page_profile.py` | 코드 src/review/page_profile.py |
| `parsing/code\review/pdf_coverage.py` | 코드 src/review/pdf_coverage.py |
| `parsing/code\review/review_sheet.py` | 코드 src/review/review_sheet.py |
| `parsing/code\review\keyinfo/build_table.py` | 코드 src/review/keyinfo/build_table.py |
| `parsing/code\review\keyinfo/candidates.py` | 코드 src/review/keyinfo/candidates.py |
| `parsing/code\review\keyinfo/chapters.py` | 코드 src/review/keyinfo/chapters.py |
| `parsing/code\review\keyinfo/export_csv.py` | 코드 src/review/keyinfo/export_csv.py |
| `parsing/code\review\keyinfo/eye_join.py` | 코드 src/review/keyinfo/eye_join.py |
| `parsing/code\review\keyinfo/keytokens.py` | 코드 src/review/keyinfo/keytokens.py |
| `parsing/code\review\keyinfo/make_notebook.py` | 코드 src/review/keyinfo/make_notebook.py |
| `parsing/code\review\keyinfo/pdf_index.py` | 코드 src/review/keyinfo/pdf_index.py |
| `parsing/code\review\keyinfo/pick_sample.py` | 코드 src/review/keyinfo/pick_sample.py |
| `parsing/code\review\keyinfo/render_pages.py` | 코드 src/review/keyinfo/render_pages.py |
| `parsing/code\review\keyinfo/rules.py` | 코드 src/review/keyinfo/rules.py |
| `parsing/code\review\keyinfo/summary.py` | 코드 src/review/keyinfo/summary.py |
| `parsing/notebooks/01_hwp_direct_extraction.ipynb` | HWP 직접 추출 근거 노트북 |
| `parsing/notebooks/02_pdf_direct_extraction.ipynb` | PDF 추출 근거 노트북 |
| `parsing/notebooks/03_hwp_pdf_comparison.ipynb` | HWP·PDF 비교 근거 노트북 |
| `parsing/notebooks/key_info_pages_check.ipynb` | 핵심 정보 쪽 번호 확인 노트북 |
| `parsing/notebooks/parsing_step_by_step.ipynb` | 파싱 전체 이야기 노트북(본체) |
| `parsing/notebooks/table_html_check.ipynb` | 표 HTML 결과 확인 노트북 |
| `parsing/report/parsing_notebook_outline.md` | 파싱 노트북 목차와 읽는 순서 |
| `parsing/report/rfp_parsing_validation_report.md` | 파싱·청킹·메타데이터 검증 보고서(청킹 과정에서 발견한 파싱 오류와 개선 절 포함) |
| `parsing/validation/parsing_final_validation.md` | 파싱 최종본 통합 검증 결과 |
| `parsing/validation/schema_check.md` | 파싱 결과 형식(스키마) 검증 |
| `parsing/validation/table_check.md` | 표 글자 대조 검증 |
| `pipeline/README.md` | pipeline 단계 안내 |
| `pipeline/code/rerun.py` | 패키지 안에서 작업 폴더를 만들어 재실행 |
| `pipeline/code\pipeline/README.md` | 코드 src/pipeline/README.md |
| `pipeline/code\pipeline/check_history.py` | 코드 src/pipeline/check_history.py |
| `pipeline/code\pipeline/draw_flow.py` | 코드 src/pipeline/draw_flow.py |
| `pipeline/code\pipeline/run_pipeline.py` | 코드 src/pipeline/run_pipeline.py |
| `pipeline/code\pipeline/trace_anomalies.py` | 코드 src/pipeline/trace_anomalies.py |
| `pipeline/code\scripts/build_submission.py` | 코드 scripts/build_submission.py |
| `pipeline/code\scripts/check_consistency.py` | 코드 scripts/check_consistency.py |
| `pipeline/code\scripts/check_duplicate_files.py` | 코드 scripts/check_duplicate_files.py |
| `pipeline/code\scripts/check_public_files.py` | 코드 scripts/check_public_files.py |
| `pipeline/code\scripts/inspect_environment.py` | 코드 scripts/inspect_environment.py |
| `pipeline/code\scripts/rerun_template.py` | 코드 scripts/rerun_template.py |
| `pipeline/report/notebook_chapter_feedback_loop.md` | 노트북 장 조각(청킹 노트북용) |
| `pipeline/report/pipeline_flow.png` | 피드백 루프 흐름도 |
| `pipeline/validation/anomaly_trace.md` | 이상 사례 원인 단계 분류 |
| `pipeline/validation/improvement_log.csv` | 개선 이력 관리표 |
