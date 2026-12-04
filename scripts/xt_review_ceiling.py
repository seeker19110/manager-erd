"""Trần reviewer của ADR-0110 (T-5071): effort không quá `high`, không dùng model bậc cao nhất. Chỉ stdlib; `xt.py` gọi vào
đây để không tăng dòng. Dấu review cũ ở effort `max` không bị đọc lại ở đây (lịch sử giữ nguyên)."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")
EFFORT_CEILING = "high"
ENV_KEY = "CLAUDE_CODE_EFFORT_LEVEL"


def over_ceiling(effort: Optional[str]) -> bool:
    """Effort khai có vượt trần không; giá trị lạ (không thuộc bậc nào) coi như không vượt — nơi khác đã từ chối."""
    return effort in EFFORT_ORDER and EFFORT_ORDER.index(str(effort)) > EFFORT_ORDER.index(EFFORT_CEILING)


def config_error(keys: Mapping[str, str]) -> Optional[str]:
    """`reviewer_effort` ở xt.yaml vượt trần ADR-0110 thì `ci-check` từ chối, khớp `pr reviewed --clean` (AUD-HAR-611)."""
    effort = keys.get("reviewer_effort")
    if over_ceiling(effort):
        return f"xt.yaml: reviewer_effort '{effort}' vượt trần '{EFFORT_CEILING}' (ADR-0110, D-623)"
    return None


def reviewer_ceiling_error(
    args: Any, tiers: Mapping[str, int], family: Callable[[str], Optional[str]]
) -> Optional[str]:
    """Lỗi khi review **sạch** vượt trần ADR-0110; None = nhận. Gọi sau khi `args` đã điền model/effort từ cấu hình.
    `--blocking`/`--inconclusive` không mở merge nên không bị chặn ở đây."""
    if not getattr(args, "clean", False):
        return None
    if over_ceiling(args.reviewer_effort):
        return (
            f"reviewer effort '{args.reviewer_effort}' vượt trần '{EFFORT_CEILING}' (ADR-0110, D-623) — chạy reviewer ở "
            f"effort {EFFORT_CEILING} hoặc thấp hơn; kết luận không chắc thì `pr reviewed --inconclusive`"
        )
    model = args.reviewer_model or ""
    if model == "tier:top" or is_top_model(model, tiers, family):
        return f"reviewer '{model}' ở bậc cao nhất — ADR-0110 (D-623) không dùng bậc cao nhất cho reviewer"
    return None


CEILING_FAMILY = "opus"


def at_ceiling(
    model: Optional[str], effort: Optional[str], tiers: Mapping[str, int], family: Callable[[str], Optional[str]]
) -> bool:
    """Reviewer ở đúng trần cố định của bảng tuyến — họ `opus`, effort `high`, không phải bậc cao nhất — thì review sạch
    hợp lệ với mọi người viết (ADR-0131, D-732). Khai thấp hơn hay vượt trần không vào đây: luật năng lực cũ và
    `reviewer_ceiling_error` vẫn áp."""
    name = model or ""
    return effort == EFFORT_CEILING and family(name) == CEILING_FAMILY and not is_top_model(name, tiers, family)


def is_top_model(model: str, tiers: Mapping[str, int], family: Callable[[str], Optional[str]]) -> bool:
    """Model thuộc bậc cao nhất của bảng: họ nhận diện được ở bậc cao nhất, hoặc tên chứa nguyên ID của một model ở bậc
    đó (biến thể do người khai tự ghi như `gpt-6.2-astra-preview`, tiền tố nhà cung cấp, hậu tố ngày; AUD-HAR-604).
    Thiên về từ chối: tên lạ chứa ID bậc cao nhất cũng bị coi là bậc cao nhất — chỉ chặn thêm reviewer, không mở thêm."""
    top = max(tiers.values())
    tail = _squash(model.rsplit("/", 1)[-1])
    marks = {m for k, v in tiers.items() if v == top for m in (_squash(k), _signature(k))}
    return tiers.get(family(model) or "", 0) == top or any(m in tail for m in marks)


def _squash(name: str) -> str:
    """Chuẩn hoá NFKC rồi bỏ mọi ký tự không phải chữ/số: `GPT 6.2 Astra`, `gpt-6-2-astra`, `gpt_6.2_astra` và số toàn
    khổ `gpt-6.２-astra` cùng một dạng (AUD-HAR-604, AUD-HAR-610)."""
    return "".join(c for c in unicodedata.normalize("NFKC", name).lower() if c.isalnum())


def _signature(model_id: str) -> str:
    """Đoạn chữ cuối (≥ 4 chữ cái) của ID model — `astra` của `gpt-6.2-astra` — để tên viết tắt (`GPT Astra`,
    `astra-gpt-6.2`) vẫn bị nhận; ID một từ như `fable` thì chính nó. Rỗng nếu không có đoạn chữ đủ dài."""
    runs = [r for r in re.findall(r"[a-z]+", unicodedata.normalize("NFKC", model_id).lower()) if len(r) >= 4]
    return runs[-1] if runs else ""


SETTINGS_FILES = ("settings.json", "settings.local.json")


def _settings_env(base: Path, name: str) -> Dict[str, Any]:
    try:
        env = json.loads((base / ".claude" / name).read_text(encoding="utf-8")).get("env")
    except (OSError, ValueError, AttributeError):
        return {}
    return env if isinstance(env, dict) else {}


def doctor_findings(finding: Callable[..., Any], base: Path, environ: Optional[Mapping[str, str]] = None) -> List[Any]:
    """Cảnh báo khi `CLAUDE_CODE_EFFORT_LEVEL` (môi trường hoặc `env` của settings dự án) vượt trần: biến này đè
    frontmatter `effort: high` của hai vai reviewer. Fail-open: không đọc được thì bỏ qua."""
    environ = os.environ if environ is None else environ
    out = []
    for where, value in (
        ("môi trường", environ.get(ENV_KEY)),
        *((f".claude/{n} env", _settings_env(base, n).get(ENV_KEY)) for n in SETTINGS_FILES),
    ):
        if isinstance(value, str) and over_ceiling(value.strip().lower()):
            msg = f"{ENV_KEY}={value} ({where}) vượt trần reviewer '{EFFORT_CEILING}' — biến này đè frontmatter hai vai reviewer"
            out.append(finding("orchestration", "warn", msg + " (ADR-0110, T-5071)"))
    return out
