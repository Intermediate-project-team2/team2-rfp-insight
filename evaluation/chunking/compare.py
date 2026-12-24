"""완료한 동일 조건의 실행만 비교하고 그룹 승자를 결정한다."""
from src.chunking.experiment import digest, matrix, read, save


def compare(folders):
    rows, reference = [], None
    for folder in folders:
        manifest = read(folder / "manifest.json")
        metrics = read(folder / "metrics.json")
        if (manifest["status"] != "dry-run" or manifest["id"] != metrics["id"]
                or digest(folder / "chunks.jsonl") != manifest["chunks"]
                or digest(folder / "quality.json") != manifest["quality"]
                or digest(folder / "retrieval/cohort.json") != metrics["cohort"]
                or digest(folder / "retrieval/records.jsonl") != metrics["records"]):
            raise ValueError("검사 실패 또는 산출물 변경")
        key = (manifest["inputs"], manifest["commit"], manifest["python"], manifest["dependencies"], manifest["tiktoken"], metrics["cohort"])
        if reference is not None and key != reference:
            raise ValueError("입력·코드·문항이 다른 실행")
        reference = key
        rows.append(dict(metrics, run=folder.name, sha256=manifest["chunks"]))
    return rows


def select(rows, group):
    expected = {name for name in matrix()[1] if ("A" if name == "E0" else name[0]) == group}
    if (len(rows) != 8 or {r["id"] for r in rows} != expected or not all(r["complete"] for r in rows)):
        raise ValueError("동일 그룹 8조건과 전체 문항의 평가 완료 필요")
    return min(rows, key=lambda r: (-r["evidence_recall"], r["index_tokens"], r["id"]))


def report(folders, group, output):
    rows = compare(folders)
    winner = select(rows, group)
    output.mkdir(parents=True, exist_ok=False)
    save(output / "summary.json", rows)
    save(output / "selection.json", dict(group=group, winner=winner,
                                         rule="Recall@4 desc, index_tokens asc, id asc"))
    return winner
