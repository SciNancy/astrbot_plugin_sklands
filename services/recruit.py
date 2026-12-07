"""公招标签推荐"""

import astrbot.api.message_components as Comp
from astrbot.api import logger

from ..recruit_calc import (
    calculate_combinations,
    format_recommendation,
    normalize_tags,
)
from ..recruit_data import RECRUIT_TAG_COUNT
from ..recruit_vision import recognize_tags_from_image
from .messages import sk

USAGE = (
    "【公招推荐】\n"
    "用法1（文字）: /sk recruit 近卫 输出 群攻\n"
    "用法2（截图）: /sk recruit + [附带公招截图]\n"
    "\n支持标签：\n"
    "资质: 新手 | 资深干员 | 高级资深干员\n"
    "位置: 远程位 | 近战位\n"
    "职业: 先锋 | 近卫 | 狙击 | 重装 | 医疗 | 辅助 | 术师 | 特种\n"
    "词缀: 治疗 | 输出 | 支援 | 群攻 | 减速 | 生存 | 防护\n"
    "      削弱 | 位移 | 控场 | 爆发 | 召唤 | 快速复活 | 费用回复 | 支援机械"
)


def _extract_tags(msg_str: str) -> list[str]:
    """从消息文本中提取 /sk recruit 后的标签参数"""
    parts = msg_str.split()
    for i, p in enumerate(parts):
        if p in ("recruit", "公招"):
            return parts[i + 1 :]
        if p == "/sk" and i + 1 < len(parts) and parts[i + 1] in ("recruit", "公招"):
            return parts[i + 2 :]
    return []


async def _extract_image(event) -> str | None:
    """从消息链中提取图片（convert_to_file_path 统一处理各类格式）"""
    for comp in event.get_messages():
        if not isinstance(comp, Comp.Image):
            continue
        try:
            path = await comp.convert_to_file_path()
        except Exception:
            logger.warning(
                "[Skland] convert_to_file_path 失败，尝试 fallback 到 url/file"
            )
            path = comp.url or comp.file
        if path:
            return path
    return None


async def cmd_recruit(plugin, event):
    """明日方舟公开招募标签推荐"""
    image_url = await _extract_image(event)
    raw_tags = _extract_tags(event.get_message_str())

    if image_url and not raw_tags:
        try:
            yield event.plain_result(sk("🔍 正在识别公招截图中的标签..."))
            vision_result = await recognize_tags_from_image(plugin.context, image_url)
            raw_tags = vision_result.tags
            logger.info(f"[Skland] LLM 识别公招标签: {raw_tags}")
        except Exception as e:
            logger.exception(f"[Skland] 公招图片识别失败: {e}")
            yield event.plain_result(
                sk(
                    f"❌ 图片识别失败: {e}\n"
                    "请尝试直接输入标签，如：/sk recruit 近卫 输出 群攻"
                )
            )
            event.stop_event()
            return

    if not raw_tags:
        yield event.plain_result(sk(USAGE))
        event.stop_event()
        return

    if len(raw_tags) != RECRUIT_TAG_COUNT:
        yield event.plain_result(
            sk(
                f"⚠️ 公招界面固定显示 {RECRUIT_TAG_COUNT} 个标签，"
                f"你提供了 {len(raw_tags)} 个。继续计算，但结果可能不准确。"
            )
        )

    normalized = normalize_tags(raw_tags)
    if not normalized:
        yield event.plain_result(
            sk(
                f"❌ 无法识别任何有效标签，输入: {' | '.join(raw_tags)}\n"
                "请检查拼写或尝试截图识别。"
            )
        )
        event.stop_event()
        return

    try:
        combos = calculate_combinations(normalized)
        yield event.plain_result(sk(format_recommendation(combos, raw_tags)))
    except Exception as e:
        logger.exception(f"[Skland] 公招计算失败: {e}")
        yield event.plain_result(sk(f"❌ 公招计算出错: {e}"))

    event.stop_event()
