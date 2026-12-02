# Trinh Sát — Thiết kế hệ thống cào Google News RSS và sơ đồ tri thức

- **Ngày:** 2026-12-02
- **Trạng thái:** Chờ duyệt
- **Phạm vi tài liệu:** toàn bộ hệ thống (cào → làm sạch → sơ đồ tri thức → bản đồ sigma.js + heatmap). Kế hoạch triển khai có thể tách thành nhiều plan theo các phân hệ ở mục 3.

---

## 1. Mục tiêu

Tự động lấy **từ khóa đang hot** tại Việt Nam từ Google Trends, rồi đào sâu qua Google News RSS để xây dựng kho tin tức tiếng Việt **sạch, có cấu trúc, liên kết chặt**, nhằm:

1. Làm dữ liệu huấn luyện / tra cứu cho AI tạo nội dung về sau.
2. Biểu diễn thành **sơ đồ tri thức**: bài báo ↔ thực thể ↔ bài báo.
3. Khám phá sơ đồ trên **bản đồ sigma.js**, với **heatmap độ nóng** cho biết thực thể/chủ đề nào được nhắc nhiều nhất, qua nhiều nguồn nhất, và lớp phụ cho biết từ khóa nào được người dùng Google tìm nhiều nhất.

### Ngoài phạm vi (giai đoạn này)

- Bước tạo nội dung bằng AI (chỉ chuẩn bị dữ liệu cho nó).
- Gom cụm sự kiện (cách liên kết số 3) — để mở rộng sau, không cần đổi schema.
- Quy đổi tỷ giá tiền tệ.
- Thông báo đẩy (push/toast); chỉ có nhật ký và trạng thái trên trang web.
- Lượt truy cập thực tế của người dùng — heatmap chỉ đo **mức độ xuất hiện** trên báo và **lượng tìm kiếm ước tính** do Google Trends công bố.
- Vượt CAPTCHA, tường phí hay chặn bot dưới bất kỳ hình thức nào.

## 2. Các quyết định đã chốt

| Chủ đề | Quyết định |
|---|---|
| Hướng dựng sơ đồ | **Phương án B — tự dựng** (không dùng Graphify làm xương sống) |
| Lưu trữ | **Supabase** (Postgres + pgvector) |
| Liên kết bài–bài | **Cách 1** (chung thực thể) + **Cách 2** (gần nghĩa bằng vector) |
| Ý nghĩa heatmap | **Độ nóng báo chí** = số bài gốc × độ đa dạng nguồn, theo khung 24h / 7 ngày / 30 ngày; lớp phụ **độ nóng tìm kiếm** từ Google Trends |
| Nguồn từ khóa | **Từ khóa hot** từ Google Trends RSS (`geo=VN`) là nguồn chính; thêm **ô `manual_keywords` để trống sẵn** trong cấu hình, khi muốn tìm thêm chủ đề khác thì điền vào |
| Đào sâu | Từ khóa hot / tự nhập (độ sâu 0) → **tự mở rộng** theo thực thể nóng (độ sâu 1, 2) |
| Trích thực thể | **Kết hợp**: `underthesea` cho mọi bài, AI cho việc chuẩn hóa tên và chủ đề/sự kiện có ngân sách |
| Nơi chạy | **Máy Windows này**, Task Scheduler gọi mỗi 2 giờ |
| Làm sạch | Khử trùng lặp 4 tầng; chuẩn hóa ngày giờ / số / tiền / đơn vị; quy tắc giá trị thiếu theo từng trường |

## 3. Phân hệ

| # | Phân hệ | Đầu vào → Đầu ra |
|---|---|---|
| 1 | Cào sâu | Google Trends → `keywords`; từ khóa → `raw_articles` (link gốc, toàn văn, metadata) |
| 2 | Làm sạch & chuẩn hóa | `raw_articles` → `articles` / `quarantine` / `quantities` |
| 3 | Sơ đồ tri thức | `articles` → `entities`, `mentions`, `article_links`, `entity_links`, `hotness` |
| 4 | Bản đồ + heatmap | Các bảng trên → trang web sigma.js |

Thứ tự xây dựng: 1 → 2 → 3 → 4. Mỗi phân hệ chạy và kiểm thử được độc lập.

## 4. Ràng buộc chung

- Hệ điều hành: Windows 11; chạy bằng Task Scheduler, không có tiến trình nền thường trực.
- Python **3.13** (đã kiểm tra: `underthesea` 9.5.0 chạy được trên 3.13).
- Supabase gói miễn phí: giới hạn **500 MB**; cảnh báo khi vượt **80%**. Hai dự án: `trinhsat` (thật) và `trinhsat-test` (kiểm thử).
- Bí mật (`SUPABASE_DB_URL`, `TEST_DATABASE_URL` — chuỗi kết nối Postgres; `ANTHROPIC_API_KEY`) chỉ nằm trong `.env`, không commit. Trang web chỉ dùng **anon/publishable key** trong `web/config.js` (không commit) và chỉ gọi được các hàm RPC chỉ đọc.
- Thời gian lưu dạng `timestamptz` **UTC**; hiển thị theo `Asia/Ho_Chi_Minh`.
- Văn bản lưu ở dạng Unicode **NFC**.
- Lịch sự với máy chủ: nghỉ **3–5 giây** giữa hai lần gọi RSS; **≥ 1 giây** giữa hai lần tải cùng một tên miền; tôn trọng `robots.txt`; User-Agent chung chung, không chứa thông tin cá nhân.
- Ngân sách AI mặc định: **300 lần gọi / ngày** (cấu hình được).
- Giới hạn cào: tối đa **60 từ khóa đang bật** cùng lúc và **40 lần gọi Google News RSS / lượt** (cấu hình được).
- Mọi ngưỡng số trong tài liệu này là **giá trị mặc định trong `config.yaml`**, sẽ được hiệu chỉnh trên dữ liệu thật.

## 5. Kiến trúc

```
Máy Windows ── Task Scheduler (mỗi 2 giờ, không chạy chồng) ── python -m trinhsat.run
│
├─ trinhsat/
│  ├─ config.py / config.yaml   đọc và kiểm tra cấu hình
│  ├─ trends.py                 đọc Google Trends RSS → từ khóa hot + bài đi kèm + lượt tìm
│  ├─ feeds.py                  dựng URL Google News RSS, đọc feed (feedparser)
│  ├─ resolver.py               giải mã link Google → link gốc
│  ├─ fetcher.py                tải trang: giãn cách theo tên miền, thử lại, robots.txt
│  ├─ extractor.py              bóc nội dung chính (trafilatura)
│  ├─ cleaning/
│  │  ├─ text.py                NFC, khoảng trắng, bỏ rác (chú thích ảnh, quảng cáo)
│  │  ├─ dates.py               phân tích ngày giờ tiếng Việt → UTC
│  │  ├─ quantities.py          số / tiền / đơn vị → giá trị chuẩn
│  │  ├─ missing.py             quy tắc giá trị thiếu theo trường
│  │  └─ dedup.py               chuẩn hóa URL, băm nội dung, gần trùng
│  ├─ entities/
│  │  ├─ ner.py                 underthesea NER
│  │  ├─ llm.py                 gọi AI, kiểm tra schema (pydantic), ngân sách
│  │  └─ canonical.py           chuẩn hóa tên, bảng bí danh
│  ├─ embeddings.py             tạo vector
│  ├─ graph.py                  điểm liên kết bài–bài, thực thể–thực thể
│  ├─ hotness.py                công thức độ nóng (hàm thuần, dùng cho test)
│  ├─ expander.py               chọn từ khóa mới
│  ├─ db.py                     lớp duy nhất nói chuyện với Supabase
│  └─ run.py                    điều phối một lượt chạy
├─ sql/migrations/              file SQL tạo bảng, chỉ mục, view, RLS
├─ web/                         index.html + sigma.js + graphology (trang tĩnh)
├─ scripts/register_task.ps1    đăng ký Task Scheduler
├─ tests/                       pytest + fixtures
└─ logs/                        nhật ký xoay vòng (không commit)
```

**Nguyên tắc:** mỗi module một trách nhiệm, nhận dữ liệu vào – trả kết quả ra. Chỉ `db.py` gọi Supabase, nên các module làm sạch, chấm điểm, độ nóng là hàm thuần và kiểm thử không cần cơ sở dữ liệu.

### Công nghệ

| Việc | Thư viện / dịch vụ |
|---|---|
| Đọc RSS (News và Trends, kể cả các thẻ `ht:*`) | `feedparser` |
| Giải mã link Google | `googlenewsdecoder` (bọc trong `resolver.py` để thay được) |
| Tải trang | `httpx` |
| Bóc nội dung | `trafilatura` |
| Ngày giờ | Bộ phân tích tự viết (`cleaning/dates.py`: ISO, RFC822, `dd/mm/yyyy`, tương đối) với múi giờ cố định UTC+7 |
| Đọc Trends RSS | `xml.etree` (giữ đủ các thẻ `ht:news_item` lồng nhau) |
| NER | `underthesea` |
| AI | Anthropic SDK, model mặc định `claude-haiku-5-5` (cấu hình được) |
| Vector | `sentence-transformers` với **`BAAI/bge-m3`** (1024 chiều, chạy trên máy, miễn phí, hỗ trợ tiếng Việt) |
| Kiểm tra dữ liệu | `pydantic` |
| Cơ sở dữ liệu | Supabase (Postgres 15+, `pgvector`), kết nối qua `psycopg` |
| Kiểm thử | `pytest` |
| Bản đồ | `sigma.js` + `graphology` (từ CDN, có ghi phiên bản cụ thể) |

## 6. Mô hình dữ liệu (Supabase)

```sql
-- Từ khóa
keywords(
  id bigserial PK, term text UNIQUE,                          -- term đã chuẩn hóa NFC + chữ thường
  depth smallint,                                             -- 0 = từ khóa hot / tự nhập, tối đa 2
  parent_id bigint NULL → keywords, origin text,              -- 'trend' | 'manual' | 'auto'
  active boolean, pinned_manual boolean,                      -- pinned_manual: đang có trong manual_keywords
  trend_first_seen_at timestamptz NULL, trend_last_seen_at timestamptz NULL,   -- chỉ cho 'trend'
  last_called_at timestamptz NULL, last_new_article_at timestamptz NULL,
  embedding vector(1024) NULL,                                -- dùng cho điều kiện liên quan khi gọi AI
  created_at timestamptz)

-- Lịch sử lượng tìm kiếm (mỗi lần từ khóa xuất hiện trong feed Trends)
trend_snapshots(
  keyword_id bigint → keywords, seen_at timestamptz,
  approx_traffic int,                                         -- "5000+" → 5000, "10K+" → 10000
  PRIMARY KEY(keyword_id, seen_at))

-- Dữ liệu thô (để xử lý lại khi đổi quy tắc làm sạch)
raw_articles(
  id uuid PK, origin text,                                    -- 'news_rss' | 'trends'
  google_guid text UNIQUE,                                    -- với origin 'trends': 'trend:' + URL bài
  google_url text NULL, keyword_id bigint → keywords,
  rss_title text, rss_description text, rss_published text, rss_source_name text, rss_source_url text,
  resolved_url text NULL, raw_text text NULL, raw_meta jsonb,   -- tác giả, ảnh, ngày trên trang, canonical
  fetch_status text,      -- 'pending' | 'ok' | 'unresolved' | 'no_fulltext' | 'failed'
  attempts smallint, fetched_at timestamptz,
  cleaned_at timestamptz NULL)  -- fetched_at > cleaned_at → làm sạch lại (bài tải lại thành công sau đó)

-- Bài đã làm sạch
articles(
  id uuid PK, raw_id uuid UNIQUE → raw_articles,
  url text UNIQUE, url_is_google boolean,
  title text, body text, description text,
  source_domain text, source_name text, author text NULL, image_url text NULL,
  published_at timestamptz, content_hash text,
  duplicate_of uuid NULL → articles, near_dup_score real NULL,
  has_fulltext boolean,
  status text,            -- 'cleaned' | 'enriched' | 'linked'
  ai_status text,         -- 'none' | 'queued' | 'done' | 'skipped'
  embedding vector(1024) NULL, created_at timestamptz)

quarantine(id bigserial PK, raw_id uuid → raw_articles, stage text, reason text, detail text, created_at timestamptz)

quantities(
  id bigserial PK, article_id uuid → articles, raw_text text,
  kind text,              -- 'money' | 'measure' | 'percent' | 'number'
  value numeric, unit text NULL, currency char(3) NULL)

-- Sơ đồ
entities(
  id bigserial PK, name text, type text,     -- 'PERSON' | 'ORG' | 'LOC' | 'EVENT' | 'TOPIC'
  canonical_status text,                     -- 'pending' | 'done'
  created_at timestamptz, UNIQUE(name, type))

entity_aliases(alias_norm text PK, entity_id bigint → entities)

mentions(
  article_id uuid → articles, entity_id bigint → entities,
  count smallint, source text,               -- 'ner' | 'llm'
  confidence real, PRIMARY KEY(article_id, entity_id))

article_links(
  a_id uuid, b_id uuid,                      -- luôn a_id < b_id
  entity_score real, semantic_score real, strength real,
  PRIMARY KEY(a_id, b_id))

-- materialized view, tính lại từ mentions mỗi lượt (không bị đếm trùng khi bài được xử lý lại)
entity_links(a_id bigint, b_id bigint, co_articles int)   -- chỉ cặp có co_articles ≥ 2

-- Vận hành
runs(id bigserial PK, started_at timestamptz, finished_at timestamptz NULL,
     status text,          -- 'running' | 'ok' | 'partial' | 'blocked' | 'failed'
     stats jsonb, db_size_bytes bigint, warnings text[])

ai_calls_daily(day date PK, calls int)

-- Độ nóng (materialized view, làm mới cuối mỗi lượt)
hotness(entity_id, time_window text,        -- '24h' | '7d' | '30d' ("window" là từ khóa SQL)
        n_articles int, n_sources int, score real, score_norm real)

-- Độ nóng tìm kiếm (materialized view, làm mới cùng lúc)
search_hotness(keyword_id, entity_id NULL,  -- entity_id khi term khớp một thực thể qua entity_aliases
               time_window text, max_traffic int, score_norm real)
```

Chỉ mục: HNSW trên `articles.embedding` (cosine); `articles(published_at)`, `articles(status)`, `articles(duplicate_of)`, `mentions(entity_id)`.

**Quyền truy cập:** bật RLS trên mọi bảng và **không tạo policy nào** cho `anon`/`authenticated`; thu hồi quyền của họ trên các materialized view. Trang web chỉ gọi **7 hàm RPC chỉ đọc** (`SECURITY DEFINER`, `SET search_path FROM CURRENT`, cấp `EXECUTE` cho `anon`): `graph_entities`, `graph_articles`, `entity_detail`, `article_detail`, `trend_list`, `keyword_highlight` (duyệt cây từ khóa bằng `WITH RECURSIVE`), `run_status`. Crawler kết nối thẳng Postgres bằng `SUPABASE_DB_URL`.

## 7. Luồng dữ liệu — một lượt `run.py`

1. Tạo bản ghi `runs` (status `running`); lấy khóa `run.lock`, nếu đã có lượt khác đang chạy thì thoát.
2. **Đồng bộ từ khóa tự nhập** (mục 12.2) từ `config.yaml`. **Lấy từ khóa hot** (mục 12.1): gọi `https://trends.google.com/trending/rss?geo=VN`; upsert từng `<title>` vào `keywords` (`origin='trend'`, `depth=0`, `active=true`, cập nhật `trend_last_seen_at`); ghi `trend_snapshots`; đưa các `ht:news_item_url` đi kèm vào `raw_articles` (`origin='trends'`, `fetch_status='pending'`, không cần giải mã link).
3. Chọn các `keywords` đang `active`, sắp theo ưu tiên (mục 12.4), lấy tối đa 40. Với mỗi từ khóa: gọi `https://news.google.com/rss/search?q=<từ khóa>&hl=vi&gl=VN&ceid=VN:vi`, nghỉ 3–5 giây giữa các lần. Bỏ qua tin có `google_guid` đã có.
4. Với mọi tin `pending` (từ cả hai nguồn): giải mã link nếu là link Google → tải trang → bóc nội dung → cập nhật `raw_articles`.
5. Làm sạch (mục 8) → ghi `articles` (status `cleaned`) hoặc `quarantine`.
6. Với bài `cleaned`: NER bằng `underthesea`, trích `quantities`, tạo `embedding`, đánh dấu bản sao gần trùng → status `enriched`.
7. AI (mục 9): chuẩn hóa thực thể mới theo lô; trích chủ đề/sự kiện cho bài đủ điều kiện trong ngân sách.
8. Dựng `article_links` và cập nhật `entity_links` cho bài mới → status `linked`.
9. `REFRESH MATERIALIZED VIEW hotness` và `search_hotness`; chạy `expander` và quy tắc vòng đời từ khóa (mục 12).
10. Đóng `runs` với số liệu: số tin mới, số bài sạch, số bài trùng, số bài bị loại, số lần gọi AI, dung lượng DB, cảnh báo.

Mỗi bước chỉ chọn những bài có `status` phù hợp, nên lượt bị ngắt giữa chừng sẽ được lượt sau làm tiếp; mọi thao tác ghi là upsert theo khóa tự nhiên, chạy lại không sinh trùng.

## 8. Làm sạch và chuẩn hóa

### 8.1 Văn bản
- Chuẩn hóa Unicode **NFC** (bắt buộc với tiếng Việt: cùng một chữ có thể có hai cách mã hóa).
- Gộp khoảng trắng, bỏ ký tự điều khiển, bỏ dòng chú thích ảnh (`Ảnh:`, `Nguồn ảnh:`), bỏ khối "Xem thêm"/"Tin liên quan" còn sót sau trafilatura.

### 8.2 Khử trùng lặp — 4 tầng
| Tầng | Quy tắc |
|---|---|
| Link | Giải mã link Google; ưu tiên `<link rel="canonical">`; hạ chữ thường tên miền; bỏ `www.`; ép `https`; bỏ tham số `utm_*`, `fbclid`, `gclid`; bỏ `/` cuối và `#fragment`. Trùng `url` → không tạo bài mới. |
| Nội dung tuyệt đối | `content_hash` = SHA-256 của `body` đã chuẩn hóa (chữ thường, bỏ dấu câu, gộp khoảng trắng). Trùng → `duplicate_of` = bài cũ nhất. |
| Gần trùng | Cosine giữa embedding ≥ **0,95** và đăng cách nhau ≤ 7 ngày → `duplicate_of` = bài cũ hơn, lưu `near_dup_score`. |
| Thực thể | Tên so khớp qua `entity_aliases.alias_norm` (NFC, chữ thường, bỏ dấu chấm, gộp khoảng trắng). |

Bài bản sao **vẫn được lưu** nhưng: không có liên kết riêng, không được tính vào độ nóng, dùng lại thực thể của bài gốc, không gửi AI.

### 8.3 Ngày giờ
- Giờ đăng trên trang, theo thứ tự: meta `article:published_time` → `itemprop=datePublished` → meta `pubdate`/`publishdate` → JSON-LD `datePublished` → `<time datetime>` (các báo Việt như VnExpress, Dân trí, VietNamNet chỉ có ba nguồn sau).
- Bài từ Google News: giờ trên trang → `pubDate` trong RSS → ngày do trafilatura tìm được (thường chỉ có ngày).
- Bài từ Trends: giờ trên trang → ngày do trafilatura tìm được → thời điểm từ khóa lên hot (chỉ là phương án cuối, vì không phải giờ đăng bài).
- Hỗ trợ: RFC822 (`Mon, 02 Dec 2026 01:30:00 GMT`), ISO 8601, `Thứ hai, 2/12/2026, 08:30 (GMT+7)`, `02/12/2026 08:30`, tương đối (`2 giờ trước`, `hôm qua`) tính từ thời điểm tải.
- Chuỗi không có múi giờ → hiểu là `Asia/Ho_Chi_Minh`. Luôn hiểu `dd/mm/yyyy`.
- Ngày ở tương lai quá 1 giờ hoặc trước năm 2000 → coi là không hợp lệ, chuyển sang nguồn kế tiếp.

### 8.4 Số, tiền tệ, đơn vị
- Số kiểu Việt: `.` phân cách hàng nghìn, `,` thập phân (`1.234,5` → `1234.5`). Số kiểu quốc tế (`1,234.5`) được nhận diện khi có cả hai dấu theo thứ tự đó.
- Bậc số: `nghìn`/`ngàn` = 1e3, `triệu` = 1e6, `tỷ`/`tỉ` = 1e9, `nghìn tỷ` = 1e12.
- Tiền: `đ`, `₫`, `đồng`, `VNĐ`, `VND` → `VND`; `USD`, `$`, `đô la` → `USD`; `EUR`, `€` → `EUR`; `yên` → `JPY`; `nhân dân tệ` → `CNY`.
- Đơn vị đo quy về chuẩn: `km`/`m`/`cm` → `m`; `tấn`/`kg`/`g` → `kg`; `ha`/`m2`/`m²`/`km²` → `m2`; `%` → `percent`.
- Ví dụ: `15 tỷ đồng` → `(money, 15000000000, NULL, VND)`; `2,5 triệu USD` → `(money, 2500000, NULL, USD)`; `120 km` → `(measure, 120000, m, NULL)`.
- Không quy đổi tỷ giá.

### 8.5 Giá trị thiếu
| Trường | Quy tắc |
|---|---|
| `url`, `title` | Bắt buộc. Thiếu → `quarantine(reason='missing_required')` |
| `published_at` | Theo 8.3; không có nguồn hợp lệ → `quarantine(reason='missing_date')` |
| `body` | Thiếu hoặc < 300 ký tự → dùng `rss_description`, `has_fulltext=false`, thử tải lại ở 3 lượt sau |
| `url` chưa giải mã được | Dùng link Google, `url_is_google=true`, thử lại ở 3 lượt sau rồi giữ nguyên |
| `author`, `image_url` | Để `NULL` |
| `source_name` | Lấy từ RSS; thiếu thì dùng `source_domain` |

## 9. Trích thực thể

| Việc | Thực hiện bởi | Phạm vi |
|---|---|---|
| PERSON / ORG / LOC | `underthesea` | Mọi bài gốc (`source='ner'`, `confidence=0.6`) |
| Số / tiền / đơn vị | `cleaning/quantities.py` (regex) | Mọi bài |
| Vector | `bge-m3` | Mọi bài (kể cả bản sao, để phát hiện gần trùng) |
| Chuẩn hóa tên thực thể mới | AI, theo **lô ≤ 50 tên / lần gọi** | Thực thể `canonical_status='pending'` |
| TOPIC / EVENT | AI, một lần gọi / bài | Bài đủ 3 điều kiện bên dưới (`source='llm'`, `confidence=0.9`) |

Điều kiện gửi bài cho AI:
1. `duplicate_of IS NULL`;
2. cosine giữa embedding của bài và embedding của ít nhất một từ khóa `depth=0` đang bật ≥ **0,45**;
3. `ai_calls_daily.calls < ngân_sách`. Hết ngân sách → `ai_status='queued'`, xử lý ở ngày sau theo thứ tự `published_at` mới nhất trước.

Đầu ra AI là JSON, kiểm tra bằng pydantic:

```json
{"topics": ["Xe điện"], "events": ["VinFast mở nhà máy tại Ấn Độ"],
 "entities": [{"name": "VinFast", "type": "ORG"}]}
```

```json
{"canonical": [{"id": 12, "name": "Thành phố Hồ Chí Minh", "type": "LOC"}]}
```

Sai schema → thử lại 1 lần; vẫn sai → bỏ qua, giữ nguyên trạng thái chờ.

## 10. Liên kết

### 10.1 Bài–bài (chỉ giữa các bài gốc)
- `entity_score` = Jaccard có trọng số IDF trên tập thực thể của hai bài, với `idf(e) = ln(N / (1 + df(e)))`, `N` = số bài gốc.
- `semantic_score` = cosine giữa hai embedding, lấy từ top-10 láng giềng gần nhất qua pgvector, chỉ giữ khi ≥ **0,80**.
- `strength = 0,5 × entity_score + 0,5 × semantic_score`; thiếu thành phần nào thì thành phần đó = 0.
- Chỉ lưu khi `strength ≥ 0,25`; mỗi bài giữ tối đa **15** liên kết mạnh nhất.

### 10.2 Thực thể–thực thể
- `co_articles` = số bài gốc nhắc cả hai thực thể. Chỉ lưu khi `co_articles ≥ 2`.

## 11. Độ nóng (heatmap)

Với mỗi thực thể `e` và khung `w ∈ {24h, 7d, 30d}`, chỉ tính bài gốc có `published_at` trong khung:

```
score(e, w)      = n_articles × (1 + ln(n_sources))
score_norm(e, w) = score / max(score của mọi thực thể trong khung w)
```

`n_sources` = số `source_domain` khác nhau.

**Lớp phụ — độ nóng tìm kiếm:** với mỗi từ khóa `origin='trend'` và khung `w`, `max_traffic` = `approx_traffic` lớn nhất trong `trend_snapshots` thuộc khung; `score_norm` = `max_traffic / max(max_traffic của mọi từ khóa trong khung w)`. Nếu `term` khớp một thực thể qua `entity_aliases`, gán `entity_id` để tô lên nút thực thể đó trên bản đồ.

## 12. Từ khóa

### 12.1 Từ khóa hot (độ sâu 0)
- Nguồn duy nhất: `https://trends.google.com/trending/rss?geo=VN` (khoảng 10 mục / lần gọi), đọc ở **đầu mỗi lượt**.
- Mỗi `<item>`: `<title>` → `term` (NFC, chữ thường); `<ht:approx_traffic>` → số nguyên (bỏ `+` và `,`; `K` = ×1.000, `M` = ×1.000.000); các `<ht:news_item_url>` → bài cần cào.
- Lỗi khi gọi Trends (mạng, 429, sai định dạng): ghi cảnh báo vào `runs.warnings`, lượt chạy vẫn tiếp tục với các từ khóa đang bật.

### 12.2 Từ khóa tự nhập (độ sâu 0, tùy chọn)
- `config.yaml` có danh sách `manual_keywords`, **mặc định để trống**. Khi muốn tìm thêm chủ đề khác, điền từ khóa vào danh sách; lượt chạy kế tiếp sẽ tự nhận.
- Đầu mỗi lượt: mỗi mục trong danh sách được upsert vào `keywords` với `origin='manual'`, `depth=0`, `active=true`. Từ khóa `manual` có trong DB nhưng đã bị xóa khỏi danh sách → `active=false`.
- Từ khóa `manual` được đào sâu giống hệt từ khóa hot, nhưng **không có lớp độ nóng tìm kiếm** (Google Trends không cung cấp lượt tìm cho chúng).
- Tối đa **10** từ khóa tự nhập; vượt quá thì `config.py` báo lỗi khi đọc cấu hình.

### 12.3 Tự mở rộng (độ sâu 1, 2)
Sau mỗi lượt:
- Chọn tối đa **5** thực thể có `score` cao nhất ở khung **24h**, chưa có trong `keywords`, và đã **xuất hiện chung bài** với ít nhất một từ khóa đang bật.
- Thêm vào với `origin='auto'`, `parent_id` = từ khóa đó, `depth = depth của từ khóa đó + 1`; không thêm nếu `depth > 2`.
- Tối đa **10** từ khóa tự động mới mỗi ngày.

### 12.4 Ưu tiên và giới hạn
- Thứ tự gọi Google News RSS trong một lượt: từ khóa `manual` trước (người dùng chủ động yêu cầu); sau đó `depth` tăng dần; cùng `depth` thì `approx_traffic` gần nhất (của chính nó, hoặc của từ khóa hot tổ tiên; nhánh của từ khóa `manual` coi là 0) giảm dần; sau cùng là từ khóa lâu chưa gọi nhất.
- Tối đa **40** lần gọi / lượt. Khi số từ khóa đang bật vượt **60**, tắt các từ khóa `auto` có thứ tự ưu tiên thấp nhất cho tới khi còn 60.

### 12.5 Vòng đời
- Từ khóa `trend`: bật khi xuất hiện trong feed; tự tắt khi đã **3 ngày** không còn trong feed (`trend_last_seen_at`). Nếu xuất hiện lại thì bật lại.
- Từ khóa `manual`: bật khi còn trong `manual_keywords`, tắt khi bị xóa khỏi danh sách; không bao giờ tự tắt theo thời gian.
- Từ khóa `auto`: tự tắt khi **7 ngày** không có bài mới, hoặc khi từ khóa độ sâu 0 tổ tiên đã tắt.
- Nếu một từ khóa vừa là `trend` vừa có trong `manual_keywords`: giữ `origin='trend'` (để có lượt tìm) và không tự tắt chừng nào còn trong danh sách tự nhập.

## 13. Bản đồ sigma.js

- Trang tĩnh `web/index.html`, chạy bằng `python -m http.server` trong thư mục `web/`; cấu hình URL Supabase và anon key trong `web/config.js`.
- **Chế độ Thực thể (mặc định):** tối đa 500 thực thể có `score_norm` cao nhất trong khung đang chọn; cạnh là `entity_links`; kích thước và màu nút theo `score_norm` (thang màu tuần tự); bố cục ForceAtlas2.
- **Chế độ Bài báo:** các bài gốc trong khung thời gian (tối đa 500), cạnh là `article_links`, độ dày cạnh theo `strength`.
- Bấm nút → bảng bên cạnh: tên, loại, độ nóng, danh sách bài liên quan (tiêu đề, nguồn, ngày, link gốc).
- Bộ lọc: khung thời gian (24h / 7d / 30d), loại thực thể, ô tìm kiếm tên.
- Chuyển lớp heatmap: **Báo chí** (`hotness`, mặc định) / **Tìm kiếm** (`search_hotness`; thực thể không khớp từ khóa hot hiện màu trung tính).
- Danh sách bên trái: các từ khóa hot hiện tại kèm lượt tìm; bấm vào để làm nổi bật các bài và thực thể đào được từ từ khóa đó.
- Thanh trạng thái: lượt chạy gần nhất và các cảnh báo từ `runs`.

## 14. Xử lý lỗi

**Nguyên tắc:** lỗi một bài không làm hỏng lượt chạy; lỗi hệ thống (Supabase, Google chặn) dừng lượt sớm, lượt sau làm tiếp nhờ `status`.

| Tình huống | Xử lý |
|---|---|
| RSS trả 429/503 hoặc trang CAPTCHA | Chờ 30 giây → 2 phút → 8 phút; sau 3 lần vẫn lỗi thì ngừng phần RSS của lượt này, `runs.status='blocked'`. Không vượt CAPTCHA. |
| Giải mã link thất bại | `fetch_status='unresolved'`, thử lại 3 lượt, sau đó dùng link Google. |
| Tải trang hết 15 giây / 5xx | Thử lại 2 lần (chờ 2 giây, 6 giây). |
| 403 / tường phí / `robots.txt` cấm | Không vượt; `fetch_status='no_fulltext'`, dùng mô tả RSS. |
| Lỗi làm sạch | `quarantine` kèm `stage`, `reason`, `detail` (traceback rút gọn). |
| `underthesea` lỗi | Giữ `status='cleaned'`, lượt sau thử lại. |
| AI lỗi 429/5xx | Chờ rồi thử lại tối đa 2 lần; sai schema thử lại 1 lần; sau đó giữ trạng thái chờ. |
| Mất kết nối Supabase | Dừng lượt, `runs.status='failed'` nếu còn ghi được; mỗi bài ghi trong giao dịch riêng nên không có dữ liệu ghi dở. |
| Chạy chồng | File khóa `run.lock` (bỏ khóa cũ hơn 3 giờ) + tùy chọn "Do not start a new instance" của Task Scheduler. |
| Dung lượng DB > 80% | Thêm cảnh báo vào `runs.warnings`. |

**Theo dõi:** `logs/trinhsat.log` xoay vòng 5 file × 5 MB; bảng `runs`; trang web hiển thị cảnh báo khi: 3 lượt liên tiếp `failed`, 24 giờ không có bài mới, hoặc có lượt `blocked` trong 24 giờ.

## 15. Cấu hình mẫu (`config.yaml`)

```yaml
schedule_hours: 2
trends:
  url: "https://trends.google.com/trending/rss?geo=VN"
  inactive_after_days: 3
manual_keywords: []      # để trống; muốn tìm thêm chủ đề thì điền, ví dụ ["xe điện", "bất động sản"]
crawl:
  max_active_keywords: 60
  max_news_calls_per_run: 40
rss:
  hl: vi
  gl: VN
  ceid: "VN:vi"
  delay_seconds: [3, 5]
fetch:
  timeout_seconds: 15
  per_domain_delay_seconds: 1
  retries: 2
  min_fulltext_chars: 300
expansion:
  per_run: 5
  per_day: 10
  max_depth: 2
  inactive_after_days: 7
ai:
  model: claude-haiku-5-5
  daily_budget: 300
  canonical_batch_size: 50
  relevance_threshold: 0.45
embeddings:
  model: BAAI/bge-m3
  dim: 1024
dedup:
  near_dup_cosine: 0.95
  near_dup_window_days: 7
links:
  semantic_min_cosine: 0.80
  semantic_top_k: 10
  min_strength: 0.25
  max_per_article: 15
  entity_min_co_articles: 2
storage:
  db_warn_ratio: 0.8
  db_limit_bytes: 524288000
```

## 16. Kiểm thử

| Lớp | Nội dung | Cách chạy |
|---|---|---|
| Unit | `cleaning/*`, `dedup`, `hotness` (cả lớp tìm kiếm), phân tích `approx_traffic`, điểm liên kết trong `graph`, quy tắc `expander`, ưu tiên và vòng đời từ khóa, đọc `config` | Bảng đầu vào → đầu ra; không mạng, không DB |
| Fixture | `trends` đọc Trends RSS mẫu (có thẻ `ht:*`); `feeds` đọc News RSS mẫu; `extractor` bóc HTML mẫu của vài báo Việt | `tests/fixtures/` |
| Giả lập AI | Kiểm tra schema, JSON hỏng, thử lại, ngân sách | Client giả trả JSON có sẵn |
| Tích hợp NER | `underthesea` trên ~5 câu mẫu | `@pytest.mark.slow` |
| Tích hợp DB | Upsert không trùng, chạy lại không đổi, tiếp tục theo `status`, pgvector top-k, làm mới `hotness`, RLS chặn ghi bằng anon key | Dự án `trinhsat-test`, `@pytest.mark.db` |
| Đầu cuối | `python -m trinhsat.run --max-keywords 2 --limit 5 --dry-run` (lấy 2 từ khóa hot đầu tiên, mỗi từ khóa 5 bài, chỉ in kết quả) | Thủ công; bỏ `--dry-run` để ghi vào dự án test |
| Web | Hiển thị, lọc, đổi khung heatmap, bảng chi tiết | Danh sách kiểm tra thủ công + ảnh chụp |

Lệnh hằng ngày: `pytest -m "not slow and not db"`. Viết theo TDD: test trước, code sau.

## 17. Rủi ro đã biết

| Rủi ro | Giảm thiểu |
|---|---|
| Google đổi cách mã hóa link → `resolver` hỏng | Tách riêng module; bài vẫn lưu bằng link Google; thử lại sau |
| Google chặn IP nhà | Giãn cách, giới hạn 40 lần gọi / lượt, dừng sớm khi bị chặn, chạy mỗi 2 giờ |
| Google đổi địa chỉ hoặc định dạng Trends RSS (đã từng đổi một lần) | Tách riêng `trends.py`, URL nằm trong cấu hình; lỗi Trends không làm dừng lượt chạy và được cảnh báo trên trang web |
| Từ khóa hot quá rộng (ví dụ "bệnh viện") kéo về nhiều bài ít liên quan nhau | Chấp nhận ở giai đoạn này; liên kết chỉ được tạo khi đủ `min_strength`, nên bài lạc đề không bị nối vào sơ đồ |
| `underthesea` nhận sai loại thực thể (ví dụ "Giám đốc Công ty VinFast" thành LOC) | Bước chuẩn hóa bằng AI sửa tên và loại; nguồn và độ tin cậy được lưu theo từng mention |
| Một số báo dùng trang kiểm tra bot (ví dụ laodong.vn) | Không vượt; bài lưu ở dạng `no_fulltext` với mô tả RSS |
| `bge-m3` nặng (~2 GB, chạy CPU chậm) | Chấp nhận được với vài trăm bài mỗi lượt; có thể đổi model qua cấu hình (cần migration đổi số chiều) |
| Ngưỡng cosine phụ thuộc model | Mọi ngưỡng nằm trong `config.yaml`, hiệu chỉnh sau tuần đầu |
| Hết 500 MB gói miễn phí | Cảnh báo ở 80%; lên gói Pro hoặc lưu trữ bớt `raw_articles` cũ |
