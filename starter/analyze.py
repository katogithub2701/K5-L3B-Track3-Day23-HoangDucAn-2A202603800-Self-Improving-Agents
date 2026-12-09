import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows: list[dict] = []
    text = Path(path).read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("Mỗi dòng trace phải là một object JSON")
        if obj.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split='dev', nhận được: {obj.get('split')!r}")
        rows.append(obj)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if min_size < 1:
        raise ValueError("min_size phải >= 1")

    for row in rows:
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split='dev', nhận được: {row.get('split')!r}")

    grouped_tasks: dict[str, set[str]] = defaultdict(set)
    grouped_evidence: dict[str, list[dict]] = defaultdict(list)

    for row in rows:
        if row.get("passed"):
            continue
        family = row.get("family")
        failed_tags = row.get("failed_tags") or []
        task_id = row.get("task_id")
        if not family or not failed_tags or not task_id:
            continue

        key = f"{family}:{failed_tags[0]}"
        is_new_task = task_id not in grouped_tasks[key]
        grouped_tasks[key].add(task_id)

        if is_new_task:
            for event in row.get("events") or []:
                if isinstance(event, dict) and event.get("type") == "test_result":
                    grouped_evidence[key].append({
                        "task_id": task_id,
                        "split": "dev",
                        "event": event,
                    })

    clusters: list[Cluster] = []
    for key, task_set in grouped_tasks.items():
        evidence = grouped_evidence[key]
        if len(task_set) < min_size or len(evidence) < 2:
            continue
        clusters.append(
            Cluster(
                key=key,
                task_ids=sorted(task_set),
                evidence=evidence,
                hypothesis="",
                split="dev",
            )
        )

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
