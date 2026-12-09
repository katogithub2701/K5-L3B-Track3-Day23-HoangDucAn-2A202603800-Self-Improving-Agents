import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Tệp lock không hợp lệ hoặc thiếu tasks")

    tasks_meta = lock["tasks"]
    expected_ids = set(tasks_meta)
    has_lock_hash = "lock_hash" in lock

    def _validate_branch(rows: list[dict], expected_version: str, expected_cfg_hash: str) -> dict[str, TraceRow]:
        if not isinstance(rows, list) or len(rows) != len(expected_ids):
            raise EvidenceError(f"Số lượng bản ghi nhánh {expected_version} không khớp lock")
        by_id: dict[str, TraceRow] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                raise EvidenceError("Mỗi dòng trace phải là object")
            try:
                trace = TraceRow.from_dict(raw)
            except (TypeError, ValueError, KeyError) as exc:
                raise EvidenceError(f"Trace không hợp lệ: {exc}") from exc

            if trace.task_id in by_id:
                raise EvidenceError(f"Trùng task_id {trace.task_id} trong nhánh {expected_version}")
            if trace.task_id not in expected_ids:
                raise EvidenceError(f"task_id ngoài lock: {trace.task_id}")
            if trace.split != "val" or trace.version != expected_version:
                raise EvidenceError(f"Sai split hoặc version ở {trace.task_id}")

            meta = tasks_meta[trace.task_id]
            if trace.config_hash != expected_cfg_hash:
                raise EvidenceError(f"Sai config_hash ở {trace.task_id}")
            if (
                trace.task_hash != meta.get("sha256")
                or trace.family != meta.get("family")
                or trace.protected != meta.get("protected")
            ):
                raise EvidenceError(f"Metadata tác vụ không khớp lock ở {trace.task_id}")
            if (
                trace.evaluator_hash != lock.get("evaluator_hash")
                or trace.budget_hash != lock.get("budget_hash")
                or (has_lock_hash and trace.lock_hash != lock.get("lock_hash"))
            ):
                raise EvidenceError(f"Hash môi trường/lock không khớp ở {trace.task_id}")

            call_ids = trace.usage.get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not 1 <= len(call_ids) <= 3
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {trace.task_id}")

            by_id[trace.task_id] = trace

        if set(by_id) != expected_ids:
            raise EvidenceError(f"Thiếu task_id trong nhánh {expected_version}")
        return by_id

    base_map = _validate_branch(base, "v0", lock.get("base_hash", ""))
    cand_map = _validate_branch(cand, "v1", lock.get("cand_hash", ""))

    conditions = {
        (t.mode, t.model, t.seed, t.run_id)
        for t in list(base_map.values()) + list(cand_map.values())
    }
    if len(conditions) != 1:
        raise EvidenceError("Hai nhánh không dùng chung (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        b_order = base_map[tid].pair_order
        c_order = cand_map[tid].pair_order
        if type(b_order) is not int or type(c_order) is not int:
            raise EvidenceError(f"pair_order phải là số nguyên ở {tid}")
        expected_b, expected_c = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if b_order != expected_b or c_order != expected_c:
            raise EvidenceError(f"Sai pair_order ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}

    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_by_id):
        p0 = bool(base_by_id[tid]["passed"])
        p1 = bool(cand_by_id[tid]["passed"])
        is_prot = tid in protected
        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({
                "task_id": tid,
                "family": base_by_id[tid]["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": base_by_id[tid]["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail_sum = sum(math.comb(m, i) for i in range(k + 1))
    return min(1.0, math.ldexp(2 * tail_sum, -m))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []

    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(
            f"Mức tăng ròng b - c = {net_gain} nhỏ hơn ngưỡng tối thiểu {prereg['min_net_gain']}"
        )
    if stats["c"] > prereg["max_broken"]:
        reasons.append(
            f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng tối đa {prereg['max_broken']}"
        )
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(
            f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng {prereg['max_critical']}"
        )
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(
            f"Giá trị p = {stats['p_value']:.4f} lớn hơn mức ý nghĩa alpha = {prereg['alpha']}"
        )

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
