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

Lần chạy thật đầu tiên tải model `BAAI/bge-m3` (~2 GB) về máy, mất khoảng 30 phút.

## AI (chủ đề, sự kiện, chuẩn hóa tên thực thể)

Chọn trong `config.yaml`, khóa đặt trong `.env`:

| `ai.provider` | `ai.model` | Khóa trong `.env` | Ghi chú |
|---|---|---|---|
| `gemini` | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` | Gói miễn phí; `ai.min_interval_seconds: 6` để không vượt giới hạn mỗi phút |
| `anthropic` | `claude-haiku-5-5` | `ANTHROPIC_API_KEY` | Trả theo credit API (không dùng hạn mức gói Claude Pro/Max) |

Không có khóa, hoặc AI báo lỗi: lượt chạy vẫn chạy tiếp các bước khác và ghi cảnh báo `ai_error`; bài chờ AI ở lượt sau. Tối đa `ai.daily_budget` (300) lần gọi mỗi ngày.

## Bản đồ

```powershell
Copy-Item web\config.example.js web\config.js   # rồi điền Project URL + anon/publishable key (không dùng secret key)
python -m http.server 8000 --bind 127.0.0.1 -d web
```

Mở http://localhost:8000. Trang chỉ gọi các hàm RPC chỉ đọc (`sql/migrations/004_web.sql`); khóa công khai không đọc thẳng được bảng nào. Giao diện dùng token, font và lớp chuyển động của taste-skill (`web/assets/`, giấy phép MIT).

## Test

```powershell
.venv\Scripts\python -m pytest -m "not slow and not db"   # nhanh
.venv\Scripts\python -m pytest                            # đầy đủ (cần TEST_DATABASE_URL; slow tải model thật)
node --test "web/tests/*.test.mjs"                        # giao diện
```
