"""体力（理智）预警检查"""

import asyncio
from datetime import datetime
from functools import partial

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import MessageChain

from ..api import SklandAPI
from ..db import (
    Character,
    SkUser,
    get_all_users_with_umos,
    get_ark_characters,
    get_ef_characters,
    get_or_create_stamina_alert,
    get_session,
)
from ..schemas import CRED
from ..utils import call_api_with_refresh
from .messages import sk

THRESHOLD = 0.9


async def check_user_stamina(session, user: SkUser, send) -> None:
    """检查单个用户所有角色的体力，必要时通过 send(umo, text) 推送预警"""
    for char in await get_ark_characters(session, user):
        await _check_ark(session, user, char, send)
    for char in await get_ef_characters(session, user):
        await _check_ef(session, user, char, send)
    await session.commit()


async def _check_ark(session, user: SkUser, char: Character, send) -> None:
    cred = CRED(cred=user.cred, token=user.cred_token)
    try:
        card = await call_api_with_refresh(
            user, SklandAPI.ark_card, cred, str(char.uid)
        )
    except Exception as e:
        logger.debug(f"[Skland] 获取方舟看板失败 ({char.nickname}): {e}")
        return

    ap = card.status.ap
    ratio = ap.ap_now / ap.max if ap.max > 0 else 0
    alert = await get_or_create_stamina_alert(session, user.id, char.uid, "arknights")

    if ratio >= THRESHOLD and not alert.alerted:
        msg = (
            f"### 体力预警 · 明日方舟\n"
            f">理智已满或即将回满，请及时清理！\n"
            f"角色：**{card.status.name}**\n"
            f"理智：{ap.ap_now}/{ap.max} ({ratio * 100:.0f}%)"
        )
        try:
            await send(user.umo, sk(msg))
            alert.alerted = True
            logger.info(
                f"[Skland] 已发送方舟体力预警: {user.platform_user_id} / {card.status.name}"
            )
        except Exception as e:
            logger.warning(f"[Skland] 发送预警消息失败: {e}")
    elif ratio < THRESHOLD and alert.alerted:
        alert.alerted = False
        logger.debug(
            f"[Skland] 重置方舟预警状态: {user.platform_user_id} / {char.nickname}"
        )

    alert.last_check_time = int(datetime.now().timestamp())


async def _check_ef(session, user: SkUser, char: Character, send) -> None:
    cred = CRED(cred=user.cred, token=user.cred_token)
    try:
        skland_uid = user.user_id or user.platform_user_id
        card = await call_api_with_refresh(
            user, SklandAPI.endfield_card, cred, skland_uid, char
        )
    except Exception as e:
        logger.debug(f"[Skland] 获取终末地看板失败 ({char.nickname}): {e}")
        return

    dungeon = card.dungeon
    try:
        cur_ap = int(dungeon.curStamina) if dungeon.curStamina else 0
        max_ap = int(dungeon.maxStamina) if dungeon.maxStamina else 1
    except (TypeError, ValueError):
        return

    ratio = cur_ap / max_ap if max_ap > 0 else 0
    alert = await get_or_create_stamina_alert(session, user.id, char.uid, "endfield")

    if ratio >= THRESHOLD and not alert.alerted:
        msg = (
            f"### 体力预警 · 终末地\n"
            f">理智已满或即将回满，请及时清理！\n"
            f"角色：**{card.base.name}**\n"
            f"理智：{cur_ap}/{max_ap} ({ratio * 100:.0f}%)"
        )
        try:
            await send(user.umo, sk(msg))
            alert.alerted = True
            logger.info(
                f"[Skland] 已发送终末地体力预警: {user.platform_user_id} / {card.base.name}"
            )
        except Exception as e:
            logger.warning(f"[Skland] 发送预警消息失败: {e}")
    elif ratio < THRESHOLD and alert.alerted:
        alert.alerted = False
        logger.debug(
            f"[Skland] 重置终末地预警状态: {user.platform_user_id} / {char.nickname}"
        )

    alert.last_check_time = int(datetime.now().timestamp())


# ==================== 后台轮询 ====================


def _cancel_stale_alert_tasks() -> None:
    """取消热重载后残留的旧实例预警任务

    热重载不会自动取消旧插件实例创建的 asyncio 任务，旧任务会继续用旧代码
    发送预警。这里在启动新任务前，把本插件遗留的 _alert_loop 任务全部取消。
    """
    for task in asyncio.all_tasks():
        if task.done() or task is asyncio.current_task():
            continue
        coro = task.get_coro()
        code = getattr(coro, "cr_code", None) or getattr(coro, "gi_code", None)
        filename = getattr(code, "co_filename", "") or ""
        qualname = getattr(coro, "__qualname__", "") or ""
        # 兼容重构前的方法名 SklandPlugin._stamina_alert_loop
        if "astrbot_plugin_sklands" in filename and qualname.endswith("_alert_loop"):
            logger.warning("[Skland] 取消残留的体力预警任务")
            task.cancel()


def start_alert_loop(plugin) -> None:
    """启动体力预警后台轮询任务"""
    if plugin._alert_task and not plugin._alert_task.done():
        return
    _cancel_stale_alert_tasks()
    plugin._alert_stop_event.clear()
    plugin._alert_task = asyncio.create_task(_alert_loop(plugin))
    logger.info("[Skland] 体力预警轮询已启动，间隔 1 小时")


async def _alert_loop(plugin) -> None:
    """体力预警主循环：每小时检查一次所有绑定用户的体力"""
    await asyncio.sleep(30)
    while not plugin._alert_stop_event.is_set():
        try:
            await check_all_stamina(plugin)
        except Exception as e:
            logger.exception(f"[Skland] 体力预警检查异常: {e}")
        try:
            await asyncio.wait_for(plugin._alert_stop_event.wait(), timeout=3600)
        except asyncio.TimeoutError:
            pass


async def _send_message(plugin, umo: str, text: str) -> None:
    chain = MessageChain()
    chain.chain = [Comp.Plain(text)]
    await plugin.context.send_message(umo, chain)


async def check_all_stamina(plugin) -> None:
    """检查所有已保存 UMO 的用户的体力状态"""
    async with await get_session() as session:
        users = await get_all_users_with_umos(session)
    if not users:
        return
    logger.info(f"[Skland] 体力预警：开始检查 {len(users)} 个用户")
    send = partial(_send_message, plugin)
    for user in users:
        try:
            async with await get_session() as session:
                await check_user_stamina(session, user, send)
        except Exception as e:
            logger.warning(f"[Skland] 检查用户 {user.platform_user_id} 体力失败: {e}")
    logger.info("[Skland] 体力预警：本轮检查完成")
