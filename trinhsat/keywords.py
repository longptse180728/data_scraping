from datetime import datetime, timezone

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def order_keywords(rows: list[dict], limit: int) -> list[dict]:
    """Spec 12.4: tự nhập trước → độ sâu tăng dần → lượt tìm (gốc) giảm dần → lâu chưa gọi nhất → id."""

    def key(r: dict):
        last = r.get("last_called_at")
        return (
            0 if r.get("pinned_manual") else 1,
            r["depth"],
            -(r.get("root_traffic") or 0),
            0 if last is None else 1,
            last or _EPOCH,
            r["id"],
        )

    return sorted(rows, key=key)[:limit]
