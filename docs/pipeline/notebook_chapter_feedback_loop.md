# 노트북에 넣을 장: 청킹 과정에서 발견한 파싱 오류 및 개선

파싱 노트북(`notebooks/parsing_step_by_step.ipynb`)에는 13장으로 이미 들어 있습니다. 청킹 노트북에는 같은 장을 아래 조각으로 넣으면 됩니다.
코드 조각은 `REPO`(저장소 루트), `ROOT`(= `data/raw`), `pd`, `csv`, `json`, `collections`, `display`가 정의된 노트북에서 그대로 돌아갑니다(파싱 노트북 01장의 환경 셀과 같은 이름).
입력: `data/raw/improvement/anomaly_measures.json`, `data/raw/improvement/runs/*.json`(`src/pipeline/run_pipeline.py`가 만듦), `docs/pipeline/improvement_log.csv`, `docs/pipeline/pipeline_flow.png`.

개선 이력 표는 `docs/pipeline/improvement_log.csv`입니다.

---

## 13. 청킹 과정에서 발견한 파싱 오류 및 개선 (피드백 루프)

**무엇을 하는가.** 청킹은 파싱 결과를 한 번 더 검증하는 단계입니다. 청킹과 청킹 검증에서 이상한 값이 나오면 원인 단계(파싱·메타데이터·청킹·검증 코드)로 되돌아가 **소스 코드의 공통 규칙**을 고치고, 같은 파이프라인을 다시 돌려 확인합니다. 특정 문서의 결과 파일이나 값을 직접 고치지 않습니다.

**왜 필요한가.** 파싱 검증은 파싱 단계 안에서의 검사입니다. 청크로 나누고 근거(금액·기간·마감 인용문)를 찾아보면 파싱 검증이 보지 못한 문제가 드러날 수 있습니다. 반대로 청킹·검증 쪽 코드의 문제를 파싱 오류로 오해해 파싱 코드를 고치는 일도 막아야 합니다.

**원칙**

- 이상 사례마다 원인 단계를 가려 적습니다. 파싱 쪽 의심은 원본 HWP·PDF와 직접 대조합니다. 대조하지 못한 것은 판단 불가로 남깁니다.
- 수정 뒤에는 ① 처음 발견한 오류가 해결됐는지 ② 같은 유형의 다른 오류도 해결됐는지 ③ 정상이던 문서에 새 오류가 생기지 않았는지 ④ 파싱 결과 변경으로 청킹 결과가 달라졌는지 ⑤ 검증 결과와 보고서가 갱신됐는지를 수정 전후 실측값으로 확인합니다.
- 확인되지 않은 것은 해결했다고 쓰지 않습니다. 검수 상태는 **팀원 확인 전**입니다.

```python
# 파이프라인 흐름도(피드백 루프)
from IPython.display import Image, display
_flow = REPO / 'docs' / 'pipeline' / 'pipeline_flow.png'
if _flow.exists():
    display(Image(filename=str(_flow)))
else:
    print('흐름도 파일이 없습니다:', _flow.name)
```

**그림이 전하는 것:** 원본 → 파싱 → 파싱 품질 검증 → 청킹 → 청킹 품질 검증 → 오류 원인 분석 순으로 가고, 원인에 따라 파싱·청킹으로 되돌아가거나(소스 코드 수정), 메타데이터를 고친 뒤 파싱 검증으로, 검증 코드를 고친 뒤 청킹 검증으로 돌아갑니다. 통과하면 최종 산출물을 확정해 임베딩 담당자에게 넘깁니다. 실행은 `src/pipeline/run_pipeline.py` 하나로 합니다.

### 13.1 발견된 이상 사례

청킹 검증이 남긴 결과 파일(`chunks/`)에서 이상 사례 여덟 가지의 건수를 `src/pipeline/trace_anomalies.py`로 다시 잰 값입니다. 과제 설명에 적힌 개수와 다르면 저장된 결과 파일의 값을 썼습니다(예: 제목 경로 없음 113 → 108).

```python
import json, pandas as pd
IMP = ROOT / 'improvement'
M = json.loads((IMP / 'anomaly_measures.json').read_text(encoding='utf-8'))
rows = [
    ('표 ID 연결 불확실', M['table_id_uncertain'], '쪽의 HTML 표 수와 마크다운 표 수가 같은 것 %d' % M['table_id_uncertain_same_count']),
    ('표 이음 판정 미정', M['boundary_undecided'], '그중 다음 쪽 머리 행이 되풀이됨 %d' % M['boundary_undecided_header_repeated']),
    ('금액을 청크에서 못 찾음', M['amount_not_found'], '문서 %s' % ', '.join(M['amount_not_found_docs'])),
    ('금액 곁 부가세 표기 없음', M['vat_not_near_amount'], '대상 %d건 중' % M['vat_targets']),
    ('예산 인용문 원문 미발견(수정 전)', 9, '수정 전 값: HWP에만 있음 4, 원본 없음 1, 어디에도 없음 4 (수정 전 결과 파일)'),
    ('입찰 마감 인용문 미발견(수정 전)', 76, '수정 전 값: 어디에도 없음 70, HWP에만 있음 3, 원본 없음 3'),
    ('공고번호 문서에 없음', M['notice_not_in_doc'] + M['notice_no_hwp'], 'HWP 있는 문서 %d, HWP 없는 PDF 문서 %d' % (M['notice_not_in_doc'], M['notice_no_hwp'])),
    ('제목 경로 없는 청크', M['heading_empty'], '1~3쪽에 있는 것 %d, 문서 %d개' % (M['heading_empty_page_le3'], M['heading_empty_docs'])),
    ('머리 행 없는 표 조각', M['table_piece_no_header'], '파싱 HTML의 <th> 태그 %d개' % M['table_header_th_tags']),
]
display(pd.DataFrame(rows, columns=['이상 사례', '건수', '참고']))
```

**해석**

- 이 중 예산·마감 인용문 미발견 85건(9+76)은 원본에 없어서가 아니라 검사 방식 때문에 생긴 값이 대부분이었습니다(13.2).
- 표 ID, 표 이음, 머리 행은 청킹 규칙과 파싱 표시 방식이 얽힌 한계로, 이번에 고치지 않고 판단 불가·미해결로 남겼습니다.

### 13.2 원본과의 대조

의심 항목마다 파싱 결과와 원본 HWP 글(`parsed/hwp_reference.jsonl`), HWP가 없는 4건은 원본 PDF 글자 층을 직접 대조했습니다. 쪽 그림은 이번 대조에서 따로 보지 않았습니다.

아래 셀은 가장 큰 항목인 인용문 대조를 **같은 파싱 최종본과 메타데이터**로 다시 세어, 표 칸 구분 기호(`|`, `<br>`)를 빼기 전후를 비교합니다. 글 내용은 출력하지 않고 건수만 냅니다.

```python
import re
_meta = list(csv.DictReader(open(ROOT / '공유자료' / '최종' / '메타데이터_98건.csv', encoding='utf-8-sig', newline='')))
_pages = collections.defaultdict(list)
for _line in open(ROOT / '파싱_최종본' / 'rfp_parsed_final.jsonl', encoding='utf-8'):
    _r = json.loads(_line); _pages[_r['doc_id']].append(_r['text'])
sq = lambda s: re.sub(r'\s+', '', s or '')
flat = lambda s: sq(re.sub(r'<br\s*/?>|\|', '', s or ''))
out = []
for label, key in (('사업예산 인용문', 'budget_quote'), ('입찰 마감 인용문', 'deadline_quote')):
    n = ext = raw = fl = 0
    for r in _meta:
        q = r[key]
        if len(sq(q)) < 6:
            continue
        if q.strip().startswith('나라장터'):
            ext += 1; continue
        n += 1
        text = ''.join(_pages[r['doc_id']])
        raw += sq(q) in sq(text)
        fl += flat(q) in flat(text)
    out.append((label, n, raw, fl, ext))
display(pd.DataFrame(out, columns=['인용문', '대상(나라장터 표기 제외)', '파싱 글에서 찾음(| 그대로)', '찾음(| 와 <br> 뺀 뒤)', '나라장터 표기(대상 제외)']))
```

**해석**

- 위 표는 수정한 메타데이터 기준입니다. `|`와 `<br>`를 빼면 대상 인용문이 모두 파싱 글에서 찾아집니다(예산 87 → 89, 마감 5 → 8). 수정 전 검사에서 "HWP 원본에만 있음(파싱 누락 후보)" 7건과 "어디에도 없음" 3건으로 분류됐던 10건을 파싱 글과 직접 대조하니 모두 파싱 글에 있었고, 표 칸 사이의 `|` 때문에 인용문이 맞지 않았을 뿐이었습니다.
- 인용문이 `나라장터 …` 출처 표기인 75건(마감 73, 예산 2)은 문서 본문에 없는 것이 정상인 외부 공고 정보입니다. 이 값들은 HWP 원본에도 없고, HWP가 없는 문서는 원본 PDF 글자 층에도 없음을 확인했습니다.
- 위 대조는 모두 글자 층 대조이고 쪽 그림으로 본 것이 아닙니다.

### 13.3 오류 단계와 원인 분류

개선 이력표(`docs/pipeline/improvement_log.csv`)의 줄을 원인 단계와 상태로 센 것입니다. 파싱 단계가 원인으로 확인된 오류는 이번에 **0건**이었습니다.

```python
_hist = REPO / 'docs' / 'pipeline' / 'improvement_log.csv'
if not _hist.exists():
    _hist = IMP / 'improvement_log.csv'
H = pd.read_csv(_hist, encoding='utf-8-sig')
display(H.groupby(['원인 단계', '상태']).size().rename('줄 수').reset_index())
```

### 13.4 알고리즘 수정

파싱 알고리즘은 고치지 않았습니다(원인이 파싱인 오류가 확인되지 않음). 고친 곳은 아래 세 곳이며 모두 문서 전체에 적용되는 공통 규칙입니다. 문서 번호를 직접 쓰는 예외는 없습니다.

1. **검증 코드 `check_quality.py`**
   - 인용문 대조에서 표 칸 구분 `|`와 `<br>`를 빼고 비교(`flat`)
   - 인용문이 `나라장터`로 시작하면 문서 밖 출처로 따로 세고 대상에서 제외
   - 부가세 표기에 `V.A.T`를 인정하고 영문 낱말 속 `vat`(Private 등)는 제외, 금액 곁 항목명에 `과업비|사업규모|한도액` 추가
2. **메타데이터 `build_metadata.py`**: 예산 인용문을 금액이 든 줄 끝에서 자르는 `clip_quote`

```python
def clip_quote(t, start, end, stop):
    seg = t[start:end]
    k = seg.find("\n", max(0, stop - start))   # 금액 뒤 첫 줄바꿈에서 끊는다
    if k != -1:
        seg = seg[:k]
    return re.sub(r"\s+", " ", seg).strip()
```

### 13.5 수정 전후 비교

개선 이력표의 수정 전·후 실측값입니다. 수정 후 값은 `check_history.py`가 지금 다시 잰 값과 같은지 점검합니다.

```python
display(H[['오류 ID', '원인 단계', '상태', '수정 전 실측값', '수정 후 실측값']].style.hide(axis='index'))
```

### 13.6 수정된 결과로 청킹 재실행

수정 뒤 `src/pipeline/run_pipeline.py`로 파싱 검증 → 메타데이터 검증 → 청킹(기준·구조 기반) → 청킹 검증 → 이상 사례 추적 → 개선 이력 점검을 순서대로 돌린 실행 기록입니다.

```python
_runs = sorted((IMP / 'runs').glob('pipeline_run_*.json'))
_full = [p for p in _runs if not json.loads(p.read_text(encoding='utf-8'))['options']['skip_chunking']]
_last = json.loads((_full or _runs)[-1].read_text(encoding='utf-8'))
print('실행', _last['started'], '~', _last['ended'], '| 성공:', _last['success'], '| 오류', _last['total_errors'], '건')
display(pd.DataFrame([{'단계': s['stage'], '원인 단계': s['cause_stage'], '초': s['seconds'], '오류': s.get('errors', 0), '결과': str(s['result'])[:60]} for s in _last['stages']]))
```

### 13.7 기존 정상 데이터 재발 검사

파싱 코드를 고치지 않았으므로 파싱 최종본이 그대로인지, 청크 파일이 그대로인지를 해시로 확인합니다.

```python
print('파싱 최종본 쪽 수', M['parsed_final_rows'], '| 해시 앞 16자', M['parsed_final_sha256_16'])
print('청크 파일(기준·구조 기반)이 수정 전 해시와 같은가:', M.get('chunk_files_identical_to_before'))
print('구조 기반 청크 수', M['chunks_structure'])
```

**해석**

- 파싱 최종본의 해시가 수정 전과 같고(9,455쪽), 파싱 회귀 시험 134개가 모두 통과해 정상이던 문서에 새 오류가 생기지 않았습니다.
- 청크 파일의 해시가 수정 전과 같아, 검증 코드와 메타데이터 인용문 수정은 청크 결과를 바꾸지 않았습니다. 바뀐 것은 검사 결과 문서뿐입니다.

### 13.8 최종 개선 결과와 남은 한계

**개선 결과 (같은 코드로 잰 수정 전 → 후)**

- 예산 인용문이 한 청크 안에 있는 비율: 80/91 → 89/89(나라장터 표기 2건 제외)
- 입찰 마감 인용문: 대상 81 → 8(전부 한 청크 안), 나라장터 표기 73건은 외부 공고 정보로 분리
- "파싱 누락 후보"·"어디에도 없음"으로 분류된 10건은 모두 검증 코드 문제였음(파싱 누락 0건 확인)
- 부가세 표기 검사: 금액·항목명·부가세가 같은 청크 78 → 81

**남은 한계 (고치지 못했거나 확인하지 못한 것)**

- 표 이음 판정 미정 274곳은 그대로입니다. 표 좌표 규칙은 별도 판정이 있는 곳에서 정밀도 0.908, 재현율 0.832라 확정 근거로 쓰지 않았습니다.
- 머리 행이 되풀이되지 않는데 이어진 표로 확인된 경계 10곳을 청킹 규칙이 잇지 않습니다.
- 파싱 HTML에 머리 행 표시(`<th>`)가 없어 머리 행 없는 표 조각 162개가 남습니다. 표 추출 전체를 다시 돌려야 하는 변경이라 이번에는 하지 않았습니다.
- 공고번호 96건·금액 3건·부가세 표기 없음 일부는 문서 밖 출처이거나 판단 불가입니다. 원본 PDF는 글자 층만 대조했고 쪽 그림은 보지 않았습니다.
- 검수 상태는 팀원 확인 전입니다.
