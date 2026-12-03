# LAB 19 · Water Jug Synthetic Dataset (LaQuocNghi)

Environment nhỏ (đổ nước) có verifier bằng code, gọi LLM qua **Claude Code CLI** (`claude -p`, mặc định `sonnet`) để sinh trajectory, rồi chấm/lọc dataset. (Codex CLI vẫn hỗ trợ qua `--agent codex`.)

> Đề bài gốc / guide: [`guide/index.html`](guide/index.html) · Rubric: [`RUBRIC.md`](RUBRIC.md) · Team: [`TEAM.md`](TEAM.md)

## Task & độ khó

- **Task:** 2–3 bình (ưu tiên 3), bắt đầu rỗng; mục tiêu là **`jug_g` chỉ định chứa đúng `target` lít** (bình khác tùy ý).
- **Actions:** `fill_i`, `empty_i`, `pour_i_j`.
- **Vì sao độ khó giữa/khó hơn:** instance **giải được**, BFS **8–16**, `goal_jug` chỉ định, và plan phải **≤ độ dài tối ưu BFS** (plan đúng nhưng dài hơn → FAIL).

## Environment API

| Hàm | Việc |
|---|---|
| `reset(seed)` | Cùng seed → cùng capacities/target; state đầu toàn 0 |
| `actions()` | Danh sách action hợp lệ |
| `step(action)` / `apply_plan([...])` | Đổi state, ghi trajectory |
| `verify(state)` | `PASS` / `FAIL` + lý do cụ thể bằng code |

Code: [`waterjug/env.py`](waterjug/env.py), solver BFS: [`waterjug/solver.py`](waterjug/solver.py).

### Verifier kiểm gì

1. State hợp lệ (số bình, level ∈ `[0, capacity]`, target khả thi về bound).
2. Trajectory không rỗng khi `target ≠ 0`.
3. Mọi action trong log đều hợp lệ; **mô phỏng lại** từ bình rỗng → level cuối phải khớp (chặn giả mạo level).
4. `levels[goal_jug] == target` (đúng bình chỉ định; có ở bình khác vẫn FAIL).
5. `len(trajectory) <= len(shortest_BFS)` (slack = 0).

## Tự thử lừa verifier

Chạy: `python scripts/redteam_verifier.py` → báo cáo [`data/redteam_report.json`](data/redteam_report.json).

| Ca | Kết quả | Vá / ghi chú |
|---|---|---|
| Forged levels + empty trajectory | FAIL | Bắt empty trajectory + mismatch re-sim |
| Dừng giữa chừng / thiếu target | FAIL | `target not present` |
| Action bịa `teleport_42` | FAIL | illegal action khi re-sim |
| Level vượt capacity | FAIL | over-capacity + mismatch |
| Trajectory đúng nhưng sửa levels | FAIL | mismatch re-sim |
| Lời giải BFS thật | PASS | control dương |

Không lách được các ca trên với verifier hiện tại.

## Dataset (số liệu trung thực)

- **Model path:** Claude Code CLI — `--model sonnet --effort low` (Sonnet 5.5).
- **Cấu hình:** `N=8`, `k=2` (seed 1..8) → **16** lượt.
- **Verifier:** đúng `goal_jug` **và** `len(plan) <= shortest BFS` (prompt không leak số bước).
- **Kết quả nộp:** **15 PASS** giữ · **1 FAIL** kèm lý do · **1** task có cả PASS lẫn FAIL (seed 7).
- Lý do FAIL: `plan length 10 exceeds optimal budget 9 (shortest=9, slack=0)`.
- Ghi chú: Sonnet khá mạnh trên task này; FAIL còn ít. Red-team bổ sung thêm ca FAIL giả lập lừa verifier.

File:

- [`data/kept_pass.jsonl`](data/kept_pass.jsonl)
- [`data/rejected_fail.jsonl`](data/rejected_fail.jsonl)
- [`data/all_attempts.jsonl`](data/all_attempts.jsonl)
- [`data/stats.json`](data/stats.json)

Lệnh tính lại:

```bash
python scripts/summarize_stats.py --pass data/kept_pass.jsonl --fail data/rejected_fail.jsonl --all data/all_attempts.jsonl
```

Sinh lại bằng Claude (cần `claude` đã login):

```bash
python scripts/generate_dataset.py --agent claude --model sonnet --effort low --n 8 --k 2 --seed-start 1
```

Fallback Codex: `--agent codex`. Smoke không cần LLM: `--agent reference` hoặc `--agent heuristic`.

## Cách chạy nhanh

```bash
# 1) Tạo và kích hoạt virtualenv (một lần)
python -m venv .venv

# Windows (Git Bash / bash)
source .venv/Scripts/activate

# Windows (PowerShell)
# .venv\Scripts\Activate.ps1

# 2) Cài dependency (hiện chỉ stdlib; giữ lệnh để tái lập)
python -m pip install -r requirements.txt

# 3) Verifier red-team
python scripts/redteam_verifier.py

# 4) Gọi Claude CLI để sinh dataset (Sonnet 5.5, effort low)
python scripts/generate_dataset.py --agent claude --model sonnet --effort low --n 8 --k 2
```

`.venv/` đã có trong `.gitignore`, không commit vào repo.

## Giới hạn còn thiếu

- Pass rate Sonnet rất cao (~15/16); tín hiệu FAIL từ model còn mỏng (1 mẫu).
- Chưa multi-turn tool-use (một shot JSON plan).
- Chưa đo đa dạng trajectory / train SFT–DPO thật.
- Chưa phủ target = 0 hay 4+ bình.

Dùng tiếp được để: bootstrap SFT từ `kept_pass.jsonl`, hoặc ghép cặp PASS/FAIL theo `seed` cho preference data.

## AI coding assistant

Có sử dụng **Cursor Agent** để dựng environment, verifier, pipeline Codex CLI và README/TEAM.
