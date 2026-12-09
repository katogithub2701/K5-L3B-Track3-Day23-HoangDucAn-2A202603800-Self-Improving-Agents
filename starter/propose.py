import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def _read_config_map(config_dir: Path) -> dict[str, str]:
    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.glob("*.md")):
            if skill.is_file():
                config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")
    return config


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards phải >= 0")

    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError(f"Chỉ chấp nhận cụm dev, nhận được: {cluster.get('split')!r}")
        for ev in cluster.get("evidence", []):
            if isinstance(ev, dict) and "split" in ev and ev["split"] != "dev":
                raise ValueError("Evidence phải thuộc split dev")

    limit = min(3, max_cards)
    allowed_event_keys = ("suite", "passed", "attempt", "failed_tags")
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        events: list[dict] = []
        for ev in cluster.get("evidence", []):
            if not isinstance(ev, dict):
                continue
            raw_ev = ev.get("event")
            if isinstance(raw_ev, dict):
                events.append({k: raw_ev[k] for k in allowed_event_keys if k in raw_ev})
        cards.append(
            {
                "key": cluster.get("key", ""),
                "count": len(cluster.get("task_ids", [])),
                "events": events,
            }
        )

    payload = {
        "split": "dev",
        "cards": cards,
        "config": _read_config_map(Path(config_dir)),
    }
    return [
        {
            "role": "system",
            "content": (
                "Propose exactly one configuration improvement as a JSON object with keys: "
                "change_type, target_file, content, target_cluster, hypothesis, "
                "predicted_delta_pp, predicted_token_change_pct."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)

    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    rel_target = Path(proposal.target_file)
    if rel_target.is_absolute() or ".." in rel_target.parts:
        raise ValueError("target_file không hợp lệ")

    base_target = base_dir / rel_target
    if proposal.change_type == "edit_prompt":
        if proposal.target_file != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        before = base_target.read_text(encoding="utf-8") if base_target.is_file() else ""
        after = proposal.content
        if not after.strip() or after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Thay đổi prompt rỗng hoặc không khác bản gốc")
    elif proposal.change_type == "add_skill":
        if base_target.exists():
            raise ValueError(f"Skill đã tồn tại: {proposal.target_file}")
        before = ""
        after = proposal.content
        if not after.strip():
            raise ValueError("Nội dung skill rỗng")
    elif proposal.change_type == "add_memory":
        if proposal.target_file != "memory.jsonl":
            raise ValueError("add_memory chỉ được sửa memory.jsonl")
        lines = [line.strip() for line in proposal.content.splitlines() if line.strip()]
        if not lines or len(lines) > 5:
            raise ValueError("add_memory cần 1 đến 5 dòng JSONL")
        for line in lines:
            if not isinstance(json.loads(line), dict):
                raise ValueError("Mỗi dòng memory phải là object JSON")
        before = base_target.read_text(encoding="utf-8") if base_target.is_file() else ""
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
    else:
        raise ValueError(f"change_type không hợp lệ: {proposal.change_type}")

    shutil.copytree(base_dir, out_dir)
    out_target = out_dir / rel_target
    out_target.parent.mkdir(parents=True, exist_ok=True)
    with out_target.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(after)

    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
