"""노트북 notebooks/핵심정보_쪽번호_확인.ipynb 를 만들고 실행한다. 사용: python -I -X utf8 make_notebook.py <프로젝트 루트>"""
import sys
from pathlib import Path

import nbformat as nbf
from nbconvert.preprocessors import ExecutePreprocessor

root = Path(sys.argv[1]).resolve()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = []

cells.append(md("""# 핵심 정보 4가지가 원본 PDF 몇 쪽에 있나 — 후보 쪽 찾기와 눈 확인

## 1. 목적
98개 사업(중복 R075·R098 제외)마다 ① 주요 요구조건 ② 대상기관(발주·수요기관) ③ 예산 ④ 제출방식(마감·방법·장소)이 **원본 PDF 몇 쪽**에 있는지 규칙으로 찾고, 원본 PDF 쪽 이미지를 **사람 눈으로 확인**해 규칙이 맞는지 잰다.

- 쪽 번호는 파싱 최종본의 `page`이며 **PDF 파일의 쪽 순서**(1부터)다. 책에 인쇄된 쪽 번호와 다를 수 있다(표지·목차 때문).
- 98건 전부를 눈으로 보기는 어려워 **층화 표본 28건**만 눈으로 확인했다. 나머지 70건은 표에서 `안 봄`으로 구분한다. 확인하지 않은 것을 확인했다고 쓰지 않는다.
- 이 노트북 출력에는 원문 문장을 넣지 않는다(쪽 번호·짧은 장 제목·금액·날짜까지).
- 눈 확인 판정은 `src/review/keyinfo/eye_log.csv`(사람이 쪽 이미지를 보고 적은 기록)에서 읽는다. 나머지 표는 모두 코드로 만든다."""))

cells.append(code("""import sys, inspect, collections
from pathlib import Path
import pandas as pd
ROOT = Path.cwd().resolve().parent if Path.cwd().name == 'notebooks' else Path.cwd().resolve()
sys.path.insert(0, str(ROOT / 'src/review/keyinfo'))
import chapters as CH, rules as R, candidates as K, keytokens as T, build_table as B, eye_join as E, export_csv as X, summary as S, pick_sample as PS
pd.set_option('display.width', 250); pd.set_option('display.max_rows', 200); pd.set_option('display.max_columns', 40)
print('프로젝트 루트 확인:', (ROOT / '파싱_최종본/rfp_parsed_final.jsonl').exists())"""))

cells.append(md("""## 2. 후보 쪽을 찾는 규칙(코드)
정보마다 쪽 글에서 아래 규칙으로 점수를 매긴다. 점수가 0이면 후보가 아니다.

| 정보 | 규칙 |
|---|---|
| 요구조건 | '요구사항 고유번호·번호·ID' 줄이 있는 표·쪽 (요구사항 번호 꼴이 많을수록 높은 점수) |
| 예산 | '예산·추정가격·사업비·사업금액·용역비' 같은 말과 금액 표기(○원, ○천원, ○백만원)가 같은 줄이나 다음 줄에 있는 곳의 수 |
| 제출방식 | '제출·접수 기한/일시/장소/방법/마감' 같은 강한 말이 있는 쪽 (날짜·방법 단어가 있으면 가산) |
| 대상기관 | '발주·수요·주관기관' 말이 있고 문서 이름 앞부분(기관명)이 같은 쪽에 있는 곳. 표지·목차 쪽은 기관명만 있어도 후보 |

- **표지·목차 쪽(앞 3쪽)과 본문 쪽을 나눠 적는다.** 예산·대상기관은 표지·목차 쪽이 있으면 그 쪽을 대표로, 없으면 본문 1순위를 대표로 한다. 요구조건·제출방식은 본문 1순위가 대표다.
- 점수가 같으면 장 제목 보정(+1~2)과 쪽 순서로 정한다. 장 제목은 `chapters.py`가 쪽을 순서대로 읽으며 로마숫자 장 제목을 만나면 바꾼다.
- 아래는 규칙 코드 전체다."""))

cells.append(code("print(inspect.getsource(R))"))

cells.append(md("""## 3. 문서별 결과표
`export_csv.py`와 같은 코드로 표를 만들고 `공유자료/최종/핵심정보_쪽번호.csv`에 저장한다(원문 발췌 열 없음).
표에서 `요/기/예/제`는 각각 요구조건·대상기관·예산·제출방식이고, 숫자는 대표쪽(표지·목차 쪽이면 `*`), 뒤 글자는 눈 확인 결과다(○ 맞음, △ 일부, × 아님, – 안 봄, ∅ 후보 없음)."""))

cells.append(code("""rows = X.make(ROOT)
X.main(ROOT)
mark = {'맞음': '○', '일부': '△', '아님': '×', '안 봄': '–', '후보없음': '∅', '후보없음(다른 쪽 확인)': '∅', '대표쪽 안 봄(다른 쪽 확인)': '–'}
def cell(r, i):
    p = r[f'{i}_대표쪽']
    t = '없음' if p is None else f"{p}{'*' if p <= CH.FRONT else ''}"
    return f"{t}{mark[r[f'{i}_눈확인']]}"
tab = pd.DataFrame([{'doc_id': r['doc_id'], '사업명': r['사업명'][:22], '쪽수': r['전체쪽수'],
                     '요': cell(r, '요구조건'), '기': cell(r, '대상기관'), '예': cell(r, '예산'), '제': cell(r, '제출방식'),
                     '눈확인 문서': '예' if r['눈확인_문서'] else ''} for r in rows])
print(len(tab), '건')
tab"""))

cells.append(code("""# 장 제목까지 포함한 표(대표쪽 기준). 긴 표라 문서별로 한 줄에 네 정보의 장을 짧게 적는다.
tab2 = pd.DataFrame([{'doc_id': r['doc_id'], **{i[:2] + ' 장': r[f'{i}_장'][:14] for i in B.INFOS}} for r in rows])
tab2"""))

cells.append(md("""## 4. 눈 확인
### 4-1. 표본 설계
문서 크기(쪽수)와 형식(HWP 변환본/원래 PDF)으로 나눈 층에서 층마다 7건(층이 4건 이하면 전부)을 무작위(시드 15)로 뽑고, 규칙이 후보를 못 찾은 문서를 더했다. 문서마다 네 정보의 대표쪽을 원본 PDF에서 PNG로 바꿔(PyMuPDF) 한 장에 모아 보고, 실제로 그 정보가 있는지 판정했다."""))

cells.append(code("""import csv, os
meta = {r['doc_id']: r for r in csv.DictReader(open(ROOT / '공유자료/최종/메타데이터_98건.csv', encoding='utf-8-sig'))}
fmt = {k: os.path.splitext(v['file_name'])[1] for k, v in meta.items()}
ids, strata = PS.pick(rows, fmt)
seen = {r['doc_id'] for r in rows if r['눈확인_문서']}
size = {r['doc_id']: PS.SIZE(r['전체쪽수']) for r in rows}
df = pd.DataFrame([{'층': f"{fmt[d]} {size[d]}", '본 문서': d in seen} for d in size])
t = df.groupby('층')['본 문서'].agg(['count', 'sum']).rename(columns={'count': '문서 수', 'sum': '눈으로 본 문서'})
t.loc['합계'] = t.sum()
print('눈으로 본 문서:', len(seen), '/ 98   (표본 추출 규칙이 고른 문서와 같은가:', seen == set(ids), ')')
t"""))

cells.append(md("""### 4-2. 대표쪽이 맞았나
눈으로 본 대표쪽만 센다. `안 봄`은 이 표에서 뺀다. '후보 없음'은 규칙이 98건 중 후보를 못 찾은 문서 수다(그 문서에 정말 정보가 없는지는 아래 5절에서 구분)."""))

cells.append(code("pd.DataFrame(S.precision(rows))"))

cells.append(md("""### 4-3. 눈으로 읽은 예산 값과 파싱 값 대조
눈 확인에서 '맞음'으로 본 예산 쪽의 금액을 사람이 적은 것과 같은 숫자가 파싱 텍스트 그 쪽에 있는지 코드로 맞춰 본다."""))

cells.append(code("""pages = CH.load_pages(ROOT / '파싱_최종본/rfp_parsed_final.jsonl')
log = S.load_log(ROOT / 'src/review/keyinfo/eye_log.csv')
ac = S.amount_check(log, pages)
print(f'눈으로 읽은 금액 {len(ac)}개 중 파싱 쪽 글에도 같은 숫자가 있는 것: {sum(a[3] for a in ac)}개')
print('다른 것:', [a for a in ac if not a[3]])
print('눈 확인 쪽 수(문서×정보×쪽):', len(log), ' 판정:', dict(collections.Counter(r['판정'] for r in log)))"""))

cells.append(md("""## 5. 장 제목별 분포
대표쪽이 어느 장에 있는지 98건 전체로 센다(눈 확인 여부와 무관, 규칙이 고른 쪽 기준). 장 제목은 문서마다 달라 갈래로 묶었다(`summary.chapter_kind`)."""))

cells.append(code("""cd = S.chapter_dist(rows)
order = ['(표지·목차)', '사업 개요·현황', '사업 추진·내용', '제안요청 내용', '제안 안내·작성·제출', '평가·협상', '기타(별지·계약조건 등)', '(장 없음)']
dist = pd.DataFrame({i: pd.Series(cd[i]) for i in B.INFOS}).reindex(order).fillna(0).astype(int)
dist.loc['합계'] = dist.sum()
dist"""))

cells.append(code("""pct = (dist.drop(index='합계') / dist.loc['합계']).mul(100).round(0).astype(int)
pct.columns = [c + ' %' for c in pct.columns]
pct"""))

cells.append(md("## 6. 불일치·미확인 목록"))
cells.append(md("### 6-1. 눈 확인에서 대표쪽 또는 같이 본 쪽이 틀렸던 것 (판정 '아님'·'일부')"))
cells.append(code("""bad = pd.DataFrame(S.eye_problems(log))
print(len(bad), '건')
bad"""))

cells.append(md("""### 6-2. 규칙이 후보를 못 찾은 문서
**눈 확인은 못 했다.** 그 문서에 정보가 정말 없는지, 규칙이 놓친 것인지 구분하지 못했다. (예: R036은 파싱 텍스트에 예산 비공개 문구가 있으나 PDF 그 쪽은 안 봤다.)"""))
cells.append(code("""none = {i: [r['doc_id'] for r in rows if r[f'{i}_대표쪽'] is None] for i in B.INFOS}
for i, v in none.items(): print(f'{i} ({len(v)}건):', ' '.join(v))"""))

cells.append(md("""### 6-3. PDF 글자층 자동 대조 (눈 확인과 별개)
대표쪽(과 표지·목차 후보 쪽)의 값 조각(금액 숫자, 날짜, 요구사항 번호, 기관·제출 문구 앞부분)이 같은 쪽 PDF 글자층에도 있는지 센다. `일부`는 값 조각 중 일부만 PDF 글자층에서 못 찾았다는 뜻이며, 띄어쓰기·표 서식 차이일 수도 있어 **파싱 오류로 단정하지 않는다**."""))
cells.append(code("""def grade(v):
    if v == '값없음': return '값없음'
    a, b = map(int, v.split('/')); return '전부 일치' if a == b else ('일부 일치' if a else '불일치')
g = pd.DataFrame({i: pd.Series(collections.Counter(grade(r[f'{i}_자동대조']) for r in rows)) for i in B.INFOS}).fillna(0).astype(int)
print(g)
part = [(r['doc_id'], i) for r in rows for i in B.INFOS if grade(r[f'{i}_자동대조']) in ('일부 일치', '불일치')]
both = [(d, i) for d, i in part if any(x['doc_id'] == d and x['정보'] == i for x in log)]
print('자동 대조가 일부·불일치인 (문서, 정보):', len(part), '건, 이 중 눈으로 본 쪽이 있는 것:', len(both), '건')
print('그 눈 판정:', collections.Counter(next(x['판정'] for x in log if x['doc_id'] == d and x['정보'] == i) for d, i in both))"""))

cells.append(md("""### 6-4. 쪽 번호 주의
- 이 표의 쪽 번호는 PDF 쪽 순서다. 인쇄 쪽 번호는 보통 2~3쪽 작다(표지·목차). 예: R042는 PDF 한 쪽에 인쇄 쪽 둘이 들어 있다(모아찍기).
- 파싱 누락·오류 쪽(글이 비거나 값이 틀린 쪽)은 이번 눈 확인 쪽(약 100쪽)에서는 **발견하지 못했다**. 다만 본 쪽이 전체 9,455쪽의 극히 일부라 '없다'가 아니라 '찾지 못했다'로 읽어야 한다."""))

cells.append(md("""## 7. 해석
- **요구조건**: 요구사항 번호 표 규칙은 눈으로 본 21쪽 모두 맞았다. 대부분 '제안요청 내용' 계열 장에 있다. 요구사항 번호 표가 없는 문서(7건)는 후보가 없다.
- **예산**: 사업 개요 쪽이나 표지 가까운 쪽(앞 몇 쪽)에 금액이 적히는 일이 많다. 눈으로 본 24쪽 중 23쪽이 맞았고 틀린 1건(R083)은 '설계가 1억원 이상' 같은 문장에 걸린 것이다. 눈으로 읽은 금액 24개는 모두 파싱 텍스트와 같았다. 예산을 공개하지 않거나 금액이 없는 문서(R026·R036·R067·R085 등)는 후보가 없다.
- **제출방식**: 눈으로 본 23쪽 중 19쪽이 맞았다. 맞은 쪽도 기한·장소는 '입찰공고 참조'로만 적힌 문서가 많아, 제안요청서만으로는 마감 일시를 못 얻는 경우가 흔하다(공고문·메타데이터로 채워야 한다). 틀린 쪽은 입찰 조건·계약 조항·보고서 제출 문구에 걸렸다.
- **대상기관**: 규칙이 가장 약하다. 눈으로 본 26쪽 중 13쪽만 맞고 2쪽은 일부였다. 맞은 쪽은 거의 다 **표지(앞 3쪽)** 의 '주관기관' 칸이나 사업개요의 기관 표기다. 본문 문맥(발주기관 말)에서 고른 쪽은 서식·계약 조항에 자주 걸렸다. → 대상기관은 본문 검색 대신 **표지 쪽 + 메타데이터**로 채우는 편이 안전하다.
- 앞선 키워드 집계의 '요구조건 70%가 제안요청 내용 장, 제출방식 43%가 제안 안내 장' 같은 결론은 규칙 기반 대표쪽으로 다시 세어도 같은 방향이다(5절). 다만 이 분포는 규칙이 고른 쪽 기준이고, 눈 확인은 표본 28건이라 일반화에는 한계가 있다.
- 못 한 것: 70건 눈 확인, 후보 없음 문서의 실제 유무 확인, 파싱 누락·오류 쪽 전수 점검."""))

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = root / "notebooks/핵심정보_쪽번호_확인.ipynb"
ExecutePreprocessor(timeout=600, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(root / "notebooks")}})
nbf.write(nb, out)
print(out)
