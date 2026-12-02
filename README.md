# Trinh Sát

Cào từ khóa hot (Google Trends VN) → đào sâu qua Google News RSS → làm sạch → sơ đồ tri thức trên Supabase → bản đồ sigma.js + heatmap.

- Thiết kế: `docs/superpowers/specs/2026-12-02-trinh-sat-design.md`
- Kế hoạch: `docs/superpowers/plans/`

## Cài đặt

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env   # rồi điền các khóa
.venv\Scripts\python -X utf8 -m trinhsat.migrate
```

## Chạy

```powershell
.venv\Scripts\python -X utf8 -m trinhsat.run --dry-run --max-keywords 2 --limit 3   # thử, không ghi DB
.venv\Scripts\python -X utf8 -m trinhsat.run                                        # một lượt thật
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1                  # chạy mỗi 2 giờ
```

Muốn tìm thêm chủ đề: điền `manual_keywords` trong `config.yaml` (tối đa 10).

## Test

```powershell
.venv\Scripts\python -m pytest -m "not slow and not db"   # nhanh
.venv\Scripts\python -m pytest                            # đầy đủ (cần TEST_DATABASE_URL)
```
