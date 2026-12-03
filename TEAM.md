# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `LaQuocNghi`
- Lớp: `L3B`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): repo bài lab này (`K5-L3B-Track3-DAY19-SLLV-SyntheticDatasetLab`)
- Task nhóm chọn: **Water jug** — đổ nước giữa 2–3 bình để một bình chứa đúng thể tích mục tiêu; verifier code chấm PASS/FAIL.

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Lã Quốc Nghị | 2A202603947 | Toàn bộ: Environment, Verifier, Dataset & README |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## LaQuocNghi-2A202603947

### Phần việc phụ trách

Phần 1 + Phần 2 (một mình):

- Environment / solver: `waterjug/env.py`, `waterjug/solver.py`
- Verifier + red-team: `WaterJugEnv.verify`, `scripts/redteam_verifier.py`, `data/redteam_report.json`
- Agent Claude CLI (mặc định) + Codex fallback: `waterjug/codex_agent.py`, schema `schemas/actions.schema.json`
- Pipeline dataset: `scripts/generate_dataset.py`, `scripts/summarize_stats.py`
- Data: `data/kept_pass.jsonl`, `data/rejected_fail.jsonl`, `data/all_attempts.jsonl`, `data/stats.json`
- Báo cáo: `README.md`, `TEAM.md`

### Đóng góp cụ thể

- Task water-jug với `reset(seed)` sinh puzzle giải được, độ khó trung bình (BFS 3–10 bước).
- Verifier kiểm capacity, empty-trajectory, illegal action, re-simulate trajectory vs levels, và có `target` trong levels.
- Red-team: forged levels, illegal action, over-capacity, mismatch sim — đều FAIL; BFS reference PASS (xem `data/redteam_report.json`).
- Dataset: Claude Sonnet 5.5 + effort low; task `goal_jug` + BFS 8–16 + budget tối ưu. Số liệu: 16 lượt, 15 PASS / 1 FAIL (seed 7 có cả PASS lẫn FAIL).
- Có sử dụng AI coding assistant (Cursor Agent) khi implement.

### Bằng chứng

- Code + data như đường dẫn trên.
- Lệnh người khác tính lại số sinh / giữ / loại:

```bash
python scripts/summarize_stats.py --pass data/kept_pass.jsonl --fail data/rejected_fail.jsonl --all data/all_attempts.jsonl
```

- Red-team: `python scripts/redteam_verifier.py`
- Tình trạng: dataset chính đã generate bằng Claude Sonnet; có FAIL thật từ model + red-team verifier.
