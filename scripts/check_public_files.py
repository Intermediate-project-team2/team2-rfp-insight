"""공개 저장소·노션에 올라가는 파일을 검사한다(원문 구절, 이름, 키, 개인 경로, 연락처, 한글 파일 이름 등).

사용(저장소 루트에서):
  python -I -X utf8 scripts/check_public_files.py --data-root <데이터 폴더> [--history] [--paths 경로 ...] [--json 결과.json]
  - 기본 대상은 `git ls-files`(실제로 올라가는 추적 파일 전체). --paths 를 주면 그 폴더·파일만 본다(예: 제출 패키지).
  - --data-root 에 원문 말뭉치(parsed/pages_clean.jsonl)와 메타데이터가 있으면 원문 구절·사업명·기관명·예산 겹침도 본다.
    없으면 그 검사는 건너뛰고 결과에 '건너뜀'으로 적는다(키·경로·연락처·한글 파일 이름 검사만 함).
  - --history 를 주면 git 과거 커밋에서 추가된 줄도 같은 규칙으로 본다(결과만 보고, 기록을 고치지 않는다).
출력에는 문제의 종류·파일·줄 번호만 적고 걸린 글 자체는 적지 않는다(원문이 다시 퍼지지 않게).
종료 코드: 실패 항목이 있으면 1.
다른 코드(build_submission.py)가 `Scanner` 를 가져다 쓴다.
"""
import argparse
import csv
import io
import json
import re
import subprocess
import sys
import tokenize
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path

GRAM = 10                                           # 원문 겹침 검사: 공백을 뺀 글자 10개 구간이 원문에 있는지 보고,
RUN = 28                                            # 맞는 구간이 이어져 28글자 이상이면 원문 인용으로 본다(짧은 일반 문구는 걸리지 않게)
HANGUL = re.compile(r"[ㄱ-ㆎ가-힣]")
SECRET = re.compile(
    r"(?P<key>sk-[A-Za-z0-9_-]{16,}|ghp_\w{20,}|AIza[\w-]{20,}|AKIA\w{16}|BEGIN [A-Z ]*PRIVATE KEY)"
    r"|(?P<assign>(?i:api[_-]?key|secret|password|token)\s*[=:]\s*['\"][^'\"\s<>{$]{6,}['\"])"
    r"|(?P<email>[\w.+-]+@(?!users\.noreply\.github\.com)[\w-]+\.[A-Za-z]{2,})"
    r"|(?P<phone>(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d))|(?P<rrn>\d{6}-[1-4]\d{6})"
    r"|(?P<path>[A-Za-z]:[\\/]+Us" + "ers|/c/Us" + "ers|" + "App" + "Data|Desktop[\\/]|\\\\Us" + "ers\\\\|/home/\\w+/)"
    r"|(?P<owner>" + "ai_15" + "기|lgh" + "0109|이다" + "교)")
ENV_FILE = re.compile(r"(^|/)\.env($|\.(?!example))")
norm = lambda s: re.sub(r"\s+", "", unicodedata.normalize("NFC", s))


class Scanner:
    def __init__(self, data_root=None):
        self.grams, self.names, self.budgets, self.skipped = set(), set(), set(), []
        root = Path(data_root) if data_root else None
        pages = root / "parsed" / "pages_clean.jsonl" if root else None
        if pages and pages.exists():
            corpus = "\x00".join(norm(json.loads(x)["text"]) for x in open(pages, encoding="utf-8"))
            self.grams = {hash(corpus[i:i + GRAM]) for i in range(len(corpus) - GRAM + 1)}
            self.corpus_chars = len(corpus)
            del corpus
        else:
            self.skipped.append("원문 구절 겹침(원문 말뭉치 없음)")
        meta = root / "공유자료" / "최종" / "메타데이터_98건.csv" if root else None
        if meta and meta.exists():
            rows = list(csv.DictReader(open(meta, encoding="utf-8-sig", newline="")))
            self.names = {norm(r[k]) for r in rows for k in ("project_name", "agency") if len(norm(r[k])) >= 4}
            self.budgets = {r["budget_krw"] for r in rows if len(r["budget_krw"]) >= 7 and len(r["budget_krw"].rstrip("0")) >= 4}
        else:
            self.skipped.append("사업명·기관명·예산 겹침(메타데이터 없음)")

    # ---- 글 한 덩어리 ----
    def scan_line(self, line: str) -> list[str]:
        out = [f"secret:{m.lastgroup}" for m in SECRET.finditer(line)]
        flat = norm(line)
        if self.grams and len(flat) >= RUN:
            run = best = 0
            for i in range(len(flat) - GRAM + 1):
                run = run + 1 if hash(flat[i:i + GRAM]) in self.grams else 0
                best = max(best, run)
            if best + GRAM - 1 >= RUN:
                out.append("source_text")
        out += ["name" for x in self.names if x in flat][:1]
        out += ["budget" for b in self.budgets if re.search(rf"(?<!\d){re.escape(b)}(?!\d)", line.replace(",", ""))][:1]
        return out

    def scan_text(self, text: str, py: bool = False) -> list[tuple[int, str]]:
        found = []
        if py:                                       # 코드는 주석과 문자열만 본다(식별자는 원문이 아님)
            try:
                for t in tokenize.generate_tokens(io.StringIO(text).readline):
                    if t.type in (tokenize.COMMENT, tokenize.STRING) or t.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
                        for i, line in enumerate(t.string.split("\n")):
                            found += [(t.start[0] + i, k) for k in self.scan_line(line)]
                return found
            except (tokenize.TokenError, IndentationError, SyntaxError):
                pass
        for n, line in enumerate(text.split("\n"), 1):
            found += [(n, k) for k in self.scan_line(line)]
        return found

    # ---- 노트북 ----
    def scan_notebook(self, nb: dict) -> list[tuple[str, str]]:
        """-> [(위치, 종류)]. 위치 예: 'cell 12 output', 'metadata'."""
        found = []
        for k in self.scan_line(json.dumps(nb.get("metadata", {}), ensure_ascii=False)):
            found.append(("metadata", k))
        for i, c in enumerate(nb.get("cells", [])):
            src = "".join(c.get("source", []))
            for _, k in self.scan_text(src):
                found.append((f"cell {i} {c['cell_type']} source", k))
            if c.get("attachments"):
                found.append((f"cell {i} attachment", "image_attachment"))
            for j, o in enumerate(c.get("outputs", [])):
                for _, k in self.scan_text(output_text(o)):
                    found.append((f"cell {i} output {j}", k))
                if any(m.startswith("image/") for m in o.get("data", {})):
                    found.append((f"cell {i} output {j}", "image_output"))
        return found

    def scan_bytes(self, name: str, data: bytes) -> list[tuple[str, str]]:
        suf = Path(name).suffix.lower()
        if suf == ".ipynb":
            try:
                return self.scan_notebook(json.loads(data.decode("utf-8")))
            except ValueError:
                return [(name, "unreadable_notebook")]
        if suf == ".zip":
            out = []
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for m in z.namelist():
                        if HANGUL.search(m):
                            out.append((m, "hangul_name_in_zip"))
                        out += [(f"{m}", k) for _, k in self.scan_bytes(m, z.read(m))]
            except zipfile.BadZipFile:
                out.append((name, "bad_zip"))
            return out
        if suf in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
            return [(name, "image_file")]
        if suf in (".pdf", ".hwp", ".hwpx", ".xlsx", ".sqlite3", ".pyc"):
            return [(name, f"binary_{suf[1:]}")]
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return [(name, "undecodable")]
        return [(f"line {n}", k) for n, k in self.scan_text(text, py=suf == ".py")]


def output_text(o: dict) -> str:
    parts = []
    if "text" in o:
        parts.append("".join(o["text"]) if isinstance(o["text"], list) else o["text"])
    for mime, v in o.get("data", {}).items():
        if mime.startswith(("text/", "application/json")):
            parts.append("".join(v) if isinstance(v, list) else json.dumps(v, ensure_ascii=False))
    if o.get("output_type") == "error":
        parts.append("\n".join(o.get("traceback", [])) + o.get("evalue", ""))
    return "\n".join(parts)


def tracked(repo: Path) -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files"], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [x for x in out.splitlines() if x]


def scan_history(sc: Scanner, repo: Path) -> Counter:
    """과거 모든 커밋에서 추가된 줄(+)을 같은 규칙으로 본다. -> Counter[(종류)]"""
    p = subprocess.Popen(["git", "-c", "core.quotepath=false", "log", "-p", "-U0", "--no-color", "--format=commit %h"], cwd=repo,
                         stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    res, commit, path = Counter(), "", ""
    for line in p.stdout:
        if line.startswith("commit "):
            commit = line.split()[1]
        elif line.startswith("+++ "):
            path = line[6:].strip()
        elif line.startswith("+") and not line.startswith("+++"):
            if len(line) > 300_000:
                continue
            for k in sc.scan_line(line[1:]):
                res[(k, commit, path)] += 1
    p.wait()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--paths", nargs="*")
    ap.add_argument("--json")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    a = ap.parse_args()
    repo = Path(a.repo)
    sc = Scanner(a.data_root)
    if a.paths:
        base = [p for p in a.paths]
        files = []
        for p in base:
            q = Path(p)
            files += [str(x.relative_to(repo)) if x.is_relative_to(repo) else str(x) for x in (q.rglob("*") if q.is_dir() else [q]) if x.is_file()]
        root_for_read = repo
    else:
        files, root_for_read = tracked(repo), repo
    fails, reviews = [], []
    for f in files:
        if HANGUL.search(f):
            fails.append((f, "", "hangul_file_name"))
        if ENV_FILE.search(f):
            fails.append((f, "", "env_file"))
        p = root_for_read / f if not Path(f).is_absolute() else Path(f)
        if not p.exists():
            continue
        for where, kind in sc.scan_bytes(f, p.read_bytes()):
            (reviews if kind.startswith(("image", "binary_")) else fails).append((f, where, kind))
    by_kind = Counter(k for _, _, k in fails)
    print(f"검사한 파일 {len(files)}개 | 실패 {len(fails)}건 | 사람이 볼 것 {len(reviews)}건 | 건너뜀: {sc.skipped or '없음'}")
    print("실패 종류별:", dict(by_kind))
    for f, w, k in fails[:80]:
        print(f"  [실패] {k} | {f} | {w}")
    if len(fails) > 80:
        print(f"  ... 외 {len(fails) - 80}건")
    for f, w, k in reviews[:20]:
        print(f"  [검토] {k} | {f} | {w}")
    hist = None
    if a.history:
        hist = scan_history(sc, repo)
        hk = Counter(k for (k, _, _) in hist)
        print("과거 커밋 추가 줄:", dict(hk) or "걸린 것 없음")
        for (k, c, pth), n in list(hist.items())[:30]:
            print(f"  [과거] {k} | 커밋 {c} | {pth} | {n}줄")
    if a.json:
        Path(a.json).write_text(json.dumps({"files": len(files), "fail": dict(by_kind), "fail_items": [list(x) for x in fails], "review": len(reviews),
                                            "skipped": sc.skipped, "history": None if hist is None else {k: v for k, v in Counter(k for (k, _, _) in hist).items()}},
                                           ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
