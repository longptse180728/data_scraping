import json
import os
import re
import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError


class EntityOut(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: Literal["PERSON", "ORG", "LOC"]


class TopicsOut(BaseModel):
    topics: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)
    entities: list[EntityOut] = Field(default_factory=list)


class CanonItem(BaseModel):
    id: int
    name: str = Field(min_length=1, max_length=200)
    type: Literal["PERSON", "ORG", "LOC", "EVENT", "TOPIC"]


class CanonicalOut(BaseModel):
    canonical: list[CanonItem]


TOPICS_SYSTEM = """Bạn là hệ thống trích xuất thông tin từ tin tức tiếng Việt. Chỉ trả về JSON hợp lệ, không giải thích.
Schema: {"topics": [string], "events": [string], "entities": [{"name": string, "type": "PERSON" | "ORG" | "LOC"}]}
- topics: 1–3 chủ đề ngắn (tối đa 4 từ), ví dụ "Giá vàng", "Bóng đá", "Y tế".
- events: 0–2 sự kiện cụ thể, mỗi sự kiện tối đa 12 từ, nêu ai/cái gì làm gì.
- entities: người, tổ chức, địa danh quan trọng; dùng tên đầy đủ chính thức (ví dụ "Thành phố Hồ Chí Minh", không phải "TPHCM").
""" + "{type_rules}" + """
- Chỉ dùng thông tin có trong bài. Viết tiếng Việt có dấu."""

CANON_SYSTEM = """Bạn chuẩn hóa tên thực thể trong tin tức tiếng Việt. Chỉ trả về JSON hợp lệ, không giải thích.
Schema: {"canonical": [{"id": integer, "name": string, "type": "PERSON" | "ORG" | "LOC" | "EVENT" | "TOPIC"}]}
Với mỗi mục đầu vào, trả về đúng id đó kèm tên đầy đủ chuẩn và loại đúng. Ví dụ:
"TPHCM" → "Thành phố Hồ Chí Minh" (LOC); "Giám đốc Công ty VinFast" → "VinFast" (ORG); "Ronaldo" → "Cristiano Ronaldo" (PERSON).
""" + "{type_rules}" + """
Không thêm mục không có trong đầu vào. Viết tiếng Việt có dấu."""

# Lỗi gặp khi chạy thật: "Nga", "Triều Tiên" bị gán PERSON; "Liên đoàn Bóng đá Châu Âu" bị gán LOC.
_TYPE_RULES = """- Quy tắc loại: quốc gia, vùng lãnh thổ, thành phố, tỉnh, địa điểm → LOC (ví dụ "Nga", "Triều Tiên", "Hà Nội").
  Cơ quan, bộ, công ty, câu lạc bộ, liên đoàn, đội tuyển, tổ chức quốc tế → ORG (ví dụ "UEFA", "Bộ Tài chính").
  PERSON chỉ dành cho một con người cụ thể có tên. Dùng cách viết phổ biến trên báo Việt (ví dụ "Ukraine")."""
TOPICS_SYSTEM = TOPICS_SYSTEM.replace("{type_rules}", _TYPE_RULES)
CANON_SYSTEM = CANON_SYSTEM.replace("{type_rules}", _TYPE_RULES)

_FENCE = re.compile(r"```(?:json)?")


def topics_prompt(title: str, body: str, max_chars: int = 4000) -> str:
    return f"Tiêu đề: {title}\n\nNội dung:\n{body[:max_chars]}"


def canon_prompt(items: list[dict]) -> str:
    return json.dumps({"items": items}, ensure_ascii=False)


def parse_json(text: str, model_cls):
    t = _FENCE.sub("", text)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < start:
        raise ValueError("không tìm thấy JSON")
    return model_cls.model_validate_json(t[start : end + 1])


def call_json(llm, system: str, user: str, model_cls, retries: int = 1):
    msg = user
    for _ in range(retries + 1):
        text = llm.complete(system, msg)
        try:
            return parse_json(text, model_cls)
        except (ValidationError, ValueError) as e:
            msg = f"{user}\n\nLần trước bạn trả về JSON không hợp lệ ({str(e)[:300]}). Hãy trả lại đúng schema."
    return None


class BudgetExhausted(Exception):
    pass


class Budget:
    def __init__(self, used: int, limit: int):
        self.used = used
        self.limit = limit

    @property
    def left(self) -> int:
        return max(0, self.limit - self.used)

    def take(self) -> None:
        if self.left <= 0:
            raise BudgetExhausted()
        self.used += 1


class BudgetedLlm:
    def __init__(self, inner, budget: Budget, on_call):
        self.inner = inner
        self.budget = budget
        self.on_call = on_call

    def complete(self, system: str, user: str) -> str:
        self.budget.take()
        self.on_call()
        return self.inner.complete(system, user)


class AnthropicLlm:
    """Claude Haiku 5.5 bật suy nghĩ thích ứng mặc định ở effort 'medium' (token suy nghĩ cũng tính phí);
    trích chủ đề/thực thể là việc đơn giản nên dùng effort 'low'. max_tokens chừa chỗ cho phần suy nghĩ."""

    def __init__(self, model: str, api_key: str | None = None, max_tokens: int = 4000, effort: str = "low"):
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2)
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort

    def complete(self, system: str, user: str) -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system,
                                          output_config={"effort": self.effort},
                                          messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


class GeminiLlm:
    """Google Gemini qua thư viện google-genai; ép trả về JSON và giãn cách các lần gọi
    (gói miễn phí giới hạn số lần gọi mỗi phút)."""

    RETRY_WAITS = (5, 20, 60)  # giây, cho lỗi tạm thời 429/5xx

    def __init__(self, model: str, api_key: str | None = None, max_tokens: int = 4000, min_interval: float = 0.0,
                 sleep=time.sleep, clock=time.monotonic):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.max_tokens = max_tokens
        self.min_interval = min_interval
        self.sleep = sleep
        self.clock = clock
        self._last: float | None = None

    def complete(self, system: str, user: str) -> str:
        from google.genai import types

        if self._last is not None and self.min_interval > 0:
            gap = self.clock() - self._last
            if gap < self.min_interval:
                self.sleep(self.min_interval - gap)
        self._last = self.clock()
        config = types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                             max_output_tokens=self.max_tokens)
        for attempt in range(len(self.RETRY_WAITS) + 1):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=user, config=config)
                return resp.text or ""
            except Exception as e:
                # 503 quá tải / 429 giới hạn gói miễn phí là tạm thời: chờ rồi thử lại; lỗi khác báo ngay.
                if getattr(e, "code", None) not in (429, 500, 502, 503, 504) or attempt == len(self.RETRY_WAITS):
                    raise
                self.sleep(self.RETRY_WAITS[attempt])
        raise RuntimeError("unreachable")


def make_llm(ai, env=None):
    """Tạo client AI theo ai.provider; trả None khi thiếu khóa tương ứng (pipeline bỏ qua bước AI)."""
    env = os.environ if env is None else env
    if ai.provider == "gemini":
        key = env.get("GEMINI_API_KEY")
        return GeminiLlm(ai.model, api_key=key, min_interval=ai.min_interval_seconds) if key else None
    key = env.get("ANTHROPIC_API_KEY")
    return AnthropicLlm(ai.model, api_key=key) if key else None
