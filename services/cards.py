"""角色卡片渲染"""

from astrbot.api import logger

from ..api import SklandAPI
from ..db import (
    get_default_ark_character,
    get_default_ef_character,
    get_session,
    get_user_by_platform,
)
from ..render_adapter import render_ark_card, render_ef_card
from ..schemas import CRED
from ..utils import call_api_with_refresh
from .messages import format_error, sk


async def cmd_card(plugin, event, game: str):
    """明日方舟 / 终末地 角色卡片"""
    sender_id = event.get_sender_id()
    async with await get_session() as session:
        user = await get_user_by_platform(session, sender_id)
        if not user:
            yield event.plain_result(sk("未绑定森空岛账号."))
            event.stop_event()
            return

        if game == "arknights":
            char = await get_default_ark_character(session, user)
        else:
            char = await get_default_ef_character(session, user)
        if not char:
            name = "Arknights" if game == "arknights" else "EndField"
            yield event.plain_result(sk(f"未找到绑定的[{name}]角色."))
            event.stop_event()
            return

        yield event.plain_result(sk("正在渲染卡片，请稍候..."))

        cred = CRED(cred=user.cred, token=user.cred_token)
        try:
            if game == "arknights":
                card_data = await call_api_with_refresh(
                    user, SklandAPI.ark_card, cred, str(char.uid)
                )
            else:
                card_data = await call_api_with_refresh(
                    user,
                    SklandAPI.endfield_card,
                    cred,
                    user.user_id or sender_id,
                    char,
                )
            await session.commit()
        except Exception as e:
            yield event.plain_result(sk(format_error(e)))
            event.stop_event()
            return

        try:
            if game == "arknights":
                image_path = await render_ark_card(
                    plugin, card_data, plugin._get_bg_path("ark")
                )
            else:
                image_path = await render_ef_card(
                    plugin, card_data, plugin._get_bg_path("endfield")
                )
            yield event.image_result(image_path)
        except Exception as e:
            logger.exception(f"[Skland] 渲染卡片失败: {e}")
            yield event.plain_result(sk(f"卡片渲染失败: {e}"))
        event.stop_event()
