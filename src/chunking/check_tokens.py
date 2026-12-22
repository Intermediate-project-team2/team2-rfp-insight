"""청크의 토큰 길이를 로컬에서 잰다 (API 호출 없음, tiktoken 의 cl100k_base = text-embedding-3-small 의 인코딩).

단가표에 허용으로 적힌 text-embedding-3-small 의 인코딩으로 잰 근삿값이다. 팀의 임베딩 모델은 확정 전이므로, 정해지면 그 모델의 토크나이저와 입력 제한(LIMIT)으로 다시 재야 한다.
tiktoken 이 없으면 건너뛴다(data/processed/chunk_tokens.json 을 만들지 않음).
측정: 청크 전체(머리말 포함)와 본문(구조 기반의 첫 줄 머리말 제외)의 토큰 수, 방식별 분포, 입력 제한 8,191 초과 수, 머리말이 더한 토큰.
사용: python -I -X utf8 src/chunking/check_tokens.py <프로젝트 루트>
"""
import json
import statistics
import sys
from pathlib import Path

LIMIT = 8191                      # text-embedding-3-small 의 알려진 입력 토큰 제한(프로젝트에서 확인한 값이 아님)


def pct(v: list, q: float) -> int:
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def main(root: Path) -> dict:
    try:
        import tiktoken
    except ImportError:
        print("tiktoken 이 없어 토큰 측정을 건너뜀")
        return {}
    enc = tiktoken.encoding_for_model("text-embedding-3-small")
    out = {"인코딩": enc.name, "입력 토큰 제한": LIMIT}
    for name, file in (("기준(1000/200)", "baseline_1000_200.jsonl"), ("구조 기반", "structure_chunks.jsonl")):
        full, body, head = [], [], []
        for line in (root / "data" / "processed" / file).read_text(encoding="utf-8").splitlines():
            c = json.loads(line)
            t = c["text"]
            b = t[t.find("\n") + 1:] if name == "구조 기반" and t.startswith("[") else t
            nf, nb = len(enc.encode_ordinary(t)), len(enc.encode_ordinary(b))
            full.append(nf)
            body.append(nb)
            head.append(nf - nb)
        out[name] = {"청크": len(full), "토큰 합계": sum(full), "평균": round(statistics.mean(full), 1), "중앙값": int(statistics.median(full)),
                    "최소": min(full), "최대": max(full), "P90": pct(full, .9), "P95": pct(full, .95), "P99": pct(full, .99),
                    "입력 제한 초과": sum(v > LIMIT for v in full), "본문만 평균": round(statistics.mean(body), 1), "본문만 최대": max(body),
                    "머리말이 더한 토큰 평균": round(statistics.mean(head), 1), "머리말이 더한 토큰 합계": sum(head)}
    (root / "data" / "processed" / "chunk_tokens.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out.items():
        if isinstance(v, dict):
            print(k, {x: v[x] for x in ("청크", "평균", "중앙값", "최대", "P95", "입력 제한 초과")})
    return out


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
