"""목차만 모델에 보내 '어떤 장이 중요해 보이는지' 의견을 묻는다(본문은 보내지 않는다).

- 보내는 것: 문서의 목차 쪽 텍스트(장·절 제목과 쪽 번호)와 질문뿐이다.
- 키는 프로젝트 폴더 .env 의 OPENAI_API_KEY 에서만 읽고, 화면에 찍지 않는다.
- 결과(토큰 수, 답)는 api_test/ 폴더에 저장한다.

사용: python -I -X utf8 src/api_test/api_toc_test.py <프로젝트 루트> [모델=gpt-6-luna] [doc_id] [--dry]
  기본 doc_id: 글자 수가 가장 많은 문서.  --dry: 보낼 내용만 출력하고 API는 부르지 않는다.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

LEADER = re.compile(r"(…|\.{3,}|·{3,}|ㆍ{3,})\s*\d+")  # 목차 줄: 제목 … 쪽번호

QUESTION = """아래는 정부·공공기관 제안요청서(RFP) 한 건의 '목차'다. 본문은 주지 않는다.
이 요약 서비스는 사용자가 입찰 참여 여부를 판단하도록 RFP의 핵심만 보여 주려 한다.
우리는 ①주요 요구조건 ②대상기관 ③예산 ④제출방식 을 중요하게 보고 있다.

목차만 보고 답해 줘. 모르는 것은 모른다고 하고 지어내지 마.
1. 위 네 가지는 각각 어느 장·절에 있을 가능성이 높은가? (장 제목과 근거)
2. 이 목차에서 네 가지 말고 사용자에게 꼭 전달해야 할 만큼 중요해 보이는 장·절은 무엇이고 왜 그런가?
3. 목차만으로는 판단할 수 없어서 본문을 봐야 하는 것은 무엇인가?
답은 항목마다 3줄 이내로 짧게."""


def read_key(root):
    for ln in (root / ".env").read_text(encoding="utf-8-sig").splitlines():
        if ln.startswith("OPENAI_API_KEY="):
            return ln.split("=", 1)[1].strip().strip('"')
    raise SystemExit(".env 에 OPENAI_API_KEY 줄이 없다")


def load_toc(root, doc_id):
    docs = {}
    for ln in open(root / "파싱_최종본" / "rfp_parsed_final.jsonl", encoding="utf-8"):
        d = json.loads(ln)
        if not d["duplicate_of"]:
            docs.setdefault(d["doc_id"], []).append(d)
    if doc_id is None:
        doc_id = max(docs, key=lambda k: sum(len(p["text"]) for p in docs[k]))
    toc = []
    for p in docs[doc_id][1:8]:  # 목차는 앞쪽에 있다
        lines = p["text"].split("\n")
        n = sum(1 for x in lines if LEADER.search(x))
        if n >= 2 or (toc and n >= 1):
            toc.append(p["text"])
        elif toc:
            break
    return doc_id, docs[doc_id][0]["doc"], "\n".join(toc)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0])
    model = args[1] if len(args) > 1 else "gpt-6-luna"
    doc_id, name, toc = load_toc(root, args[2] if len(args) > 2 else None)
    if not toc:
        raise SystemExit("목차 쪽을 찾지 못했다")
    print(f"문서 {doc_id} {name[:30]} / 목차 {len(toc):,}자(약 {int(len(toc)/1.3):,}토큰)")
    if "--dry" in sys.argv:
        print("--- 보낼 목차 ---")
        print(toc)
        return
    body = json.dumps({"model": model, "messages": [
        {"role": "user", "content": QUESTION + "\n\n[목차]\n" + toc}],
        "max_completion_tokens": 6000}).encode("utf-8")
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", body, {
        "Content-Type": "application/json", "Authorization": "Bearer " + read_key(root)})
    with urllib.request.urlopen(req, timeout=300) as r:
        res = json.load(r)
    u = res["usage"]
    answer = res["choices"][0]["message"]["content"]
    print("실제 사용:", u)
    out = root / "api_test"
    out.mkdir(exist_ok=True)
    f = out / f"{doc_id}_{model}_목차질문.json"
    f.write_text(json.dumps({"usage": u, "answer": answer}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", f)
    print("--- 답 ---")
    print(answer)


if __name__ == "__main__":
    main()
