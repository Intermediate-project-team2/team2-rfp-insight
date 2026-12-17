"""문서 한 건의 본문 전체를 모델에 보내 핵심 정보의 위치와 값을 묻는다(목차 질문과 같은 문서로 비교).

- 보내는 것: 쪽 번호를 붙인 본문 전체와 질문이다. 원문이 포함되므로 결과 파일은 git에 올리지 않는다.
- 키는 프로젝트 폴더 .env 의 OPENAI_API_KEY 에서만 읽고, 화면에 찍지 않는다.
- 결과(토큰 수, 답)는 api_test/ 폴더에 저장한다.

사용: python -I -X utf8 src/api_test/api_full_test.py <프로젝트 루트> [모델=gpt-6-luna] [doc_id] [--dry]
  기본 doc_id: 글자 수가 가장 많은 문서.  --dry: 보낼 분량만 출력하고 API는 부르지 않는다.
"""
import json
import sys
import urllib.request
from pathlib import Path

QUESTION = """아래는 정부·공공기관 제안요청서(RFP) 한 건의 본문 전체다. 쪽마다 [쪽 N] 표시가 있다.
이 요약 서비스는 사용자가 입찰 참여 여부를 판단하도록 RFP의 핵심만 보여 주려 한다.
우리는 ①주요 요구조건 ②대상기관 ③예산 ④제출방식 을 중요하게 보고 있다.

본문만 근거로 답해 줘. 없으면 없다고 하고 지어내지 마.
1. 네 가지 각각의 내용을 짧게 요약하고, 근거가 되는 쪽 번호를 적어 줘.
2. 네 가지 말고 사용자에게 꼭 전달해야 할 만큼 중요한 내용은 무엇이고, 어느 쪽에 있는가?
3. 이 문서에서 읽기 어렵거나 빠진 것처럼 보이는 부분이 있으면 알려 줘.
답은 항목마다 5줄 이내로 짧게."""


def read_key(root):
    for ln in (root / ".env").read_text(encoding="utf-8-sig").splitlines():
        if ln.startswith("OPENAI_API_KEY="):
            return ln.split("=", 1)[1].strip().strip('"')
    raise SystemExit(".env 에 OPENAI_API_KEY 줄이 없다")


def load_doc(root, doc_id):
    docs = {}
    for ln in open(root / "파싱_최종본" / "rfp_parsed_final.jsonl", encoding="utf-8"):
        d = json.loads(ln)
        if not d["duplicate_of"]:
            docs.setdefault(d["doc_id"], []).append(d)
    if doc_id is None:
        doc_id = max(docs, key=lambda k: sum(len(p["text"]) for p in docs[k]))
    pages = docs[doc_id]
    text = "\n\n".join(f"[쪽 {p['page']}]\n{p['text']}" for p in pages)
    return doc_id, pages[0]["doc"], len(pages), text


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0])
    model = args[1] if len(args) > 1 else "gpt-6-luna"
    doc_id, name, n_pages, text = load_doc(root, args[2] if len(args) > 2 else None)
    print(f"문서 {doc_id} {name[:30]} / {n_pages}쪽 {len(text):,}자(약 {int(len(text)*0.77):,}토큰)")
    if "--dry" in sys.argv:
        return
    body = json.dumps({"model": model, "messages": [
        {"role": "user", "content": QUESTION + "\n\n[본문]\n" + text}],
        "max_completion_tokens": 12000}).encode("utf-8")
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", body, {
        "Content-Type": "application/json", "Authorization": "Bearer " + read_key(root)})
    with urllib.request.urlopen(req, timeout=600) as r:
        res = json.load(r)
    u = res["usage"]
    answer = res["choices"][0]["message"]["content"]
    print("실제 사용:", u)
    out = root / "api_test"
    out.mkdir(exist_ok=True)
    f = out / f"{doc_id}_{model}_본문질문.json"
    f.write_text(json.dumps({"usage": u, "answer": answer}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", f)
    print("--- 답 ---")
    print(answer)


if __name__ == "__main__":
    main()
