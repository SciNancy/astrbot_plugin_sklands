"""账号绑定同步与签到"""

import asyncio

import qrcode

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import MessageChain

from ..api import SklandAPI, SklandLoginAPI
from ..db import (
    Character,
    SkUser,
    get_ark_characters,
    get_ef_characters,
    get_session,
    get_user_by_platform,
)
from ..schemas import CRED
from ..utils import call_api_with_refresh
from .messages import format_error, sk


async def ensure_user_umo(event) -> None:
    """确保用户的 UMO 已记录到数据库，用于定时任务发消息"""
    sender_id = event.get_sender_id()
    umo = event.unified_msg_origin
    try:
        async with await get_session() as session:
            user = await get_user_by_platform(session, sender_id)
            if user and user.umo != umo:
                user.umo = umo
                await session.commit()
    except Exception as e:
        logger.debug(f"[Skland] 保存 UMO 失败: {e}")


async def cmd_login(plugin, event):
    """扫码绑定森空岛账号（推荐） 用法: /sk login"""
    sender_id = event.get_sender_id()
    umo = event.unified_msg_origin

    try:
        scan_id = await SklandLoginAPI.get_scan()
    except Exception as e:
        yield event.plain_result(sk(f"❌ 获取二维码失败: {e}"))
        return

    try:
        qr_img = qrcode.make(f"hypergryph://scan_login?scanId={scan_id}")
        qr_path = plugin.data_dir / f"qrcode_{sender_id}.png"
        qr_img.save(str(qr_path))
    except Exception as e:
        yield event.plain_result(sk(f"❌ 生成二维码失败: {e}"))
        return

    yield event.plain_result(
        sk("请使用[森空岛APP]扫描下方二维码完成绑定\n二维码有效期约2分钟")
    )
    yield event.image_result(str(qr_path))

    plugin._qrcode_tasks[scan_id] = {"umo": umo, "sender_id": sender_id}
    asyncio.create_task(poll_scan_status(plugin, scan_id))


async def poll_scan_status(plugin, scan_id: str):
    """轮询扫码状态，成功后写入账号与角色"""
    task_info = plugin._qrcode_tasks.get(scan_id)
    if not task_info:
        return
    umo = task_info["umo"]
    sender_id = task_info["sender_id"]

    for i in range(40):
        await asyncio.sleep(3)
        try:
            scan_code = await SklandLoginAPI.get_scan_status(scan_id)
            if not scan_code:
                continue

            token = await SklandLoginAPI.get_token_by_scan_code(scan_code)
            grant_code = await SklandLoginAPI.get_grant_code(token, 0)
            cred_data = await SklandLoginAPI.get_cred(grant_code)

            try:
                skland_user_id = await SklandAPI.get_user_ID(cred_data)
            except Exception:
                skland_user_id = None

            async with await get_session() as session:
                existing = await get_user_by_platform(session, sender_id)
                if existing:
                    existing.cred = cred_data.cred
                    existing.cred_token = cred_data.token
                    existing.access_token = token
                    existing.umo = umo
                    if skland_user_id:
                        existing.user_id = skland_user_id
                    user = existing
                else:
                    user = SkUser(
                        platform_user_id=sender_id,
                        user_id=skland_user_id,
                        access_token=token,
                        cred=cred_data.cred,
                        cred_token=cred_data.token,
                        umo=umo,
                    )
                    session.add(user)
                    await session.flush()

                try:
                    await sync_binding_chars(session, user, cred_data)
                except Exception as e:
                    logger.warning(f"[Skland] 自动拉取角色列表失败: {e}")
                await session.commit()

            has_chars = False
            async with await get_session() as check_session:
                user_check = await get_user_by_platform(check_session, sender_id)
                if user_check:
                    has_chars = bool(
                        await get_ark_characters(check_session, user_check)
                        or await get_ef_characters(check_session, user_check)
                    )

            if has_chars:
                msg = sk("✅ 扫码绑定成功!")
            else:
                msg = sk(
                    "✅ 扫码绑定成功!\n"
                    "⚠️ 但自动同步角色列表失败, 请手动执行 /sk sync 同步游戏角色"
                )
            chain = MessageChain()
            chain.chain = [Comp.Plain(msg)]
            await plugin.context.send_message(umo, chain)
            break
        except Exception as e:
            logger.debug(f"[Skland] 轮询中 ({i + 1}/40): {e}")
            continue
    else:
        chain = MessageChain()
        chain.chain = [Comp.Plain(sk("❌ 二维码已过期, 请重新发送 /sk login"))]
        await plugin.context.send_message(umo, chain)

    plugin._qrcode_tasks.pop(scan_id, None)


async def sync_binding_chars(session, user: SkUser, cred_data: CRED) -> None:
    """从森空岛拉取并合并用户绑定的所有角色"""
    binding_list = await SklandAPI.get_binding(cred_data)
    for app in binding_list:
        for char in app.bindingList:
            if char.roles:
                for role in char.roles:
                    await session.merge(
                        Character(
                            id=user.id,
                            uid=char.uid,
                            role_id=role.roleId,
                            nickname=role.nickname,
                            app_code=app.appCode,
                            channel_master_id=role.serverId,
                            isdefault=len(char.roles) == 1 or role.isDefault,
                        )
                    )
            else:
                await session.merge(
                    Character(
                        id=user.id,
                        uid=char.uid,
                        nickname=char.nickName,
                        app_code=app.appCode,
                        channel_master_id=char.channelMasterId,
                        isdefault=len(app.bindingList) == 1 or char.isDefault,
                    )
                )


def _ark_award_text(result) -> str:
    return "\n".join(
        f"  {award.resource.name} x {award.count}" for award in result.awards
    )


def _ef_award_text(result) -> str:
    resource_info_map = result.resourceInfoMap or {}
    lines = []
    for award in result.awardIds or []:
        info = resource_info_map.get(award.id)
        name, count = (info.name, info.count) if info else ("未知物品", 0)
        lines.append(f"  {name} x{count}")
    return "\n".join(lines) if lines else "  (无奖励信息)"


def _sign_args(game: str, char) -> tuple[str, str]:
    if game == "arknights":
        return str(char.uid), char.channel_master_id
    return char.role_id, char.channel_master_id


async def _do_sign(session, sender_id: str, game: str) -> list[str] | None:
    """通用签到流程；None 表示未绑定账号, [] 表示已绑定但无角色"""
    user = await get_user_by_platform(session, sender_id)
    if not user:
        return None

    if game == "arknights":
        chars = await get_ark_characters(session, user)
        sign_func, award_text = SklandAPI.ark_sign, _ark_award_text
    else:
        chars = await get_ef_characters(session, user)
        sign_func, award_text = SklandAPI.endfield_sign, _ef_award_text

    if not chars:
        return []

    results = []
    for char in chars:
        cred = CRED(cred=user.cred, token=user.cred_token)
        try:
            result = await call_api_with_refresh(
                user, sign_func, cred, *_sign_args(game, char)
            )
            results.append(
                f"✅ {char.nickname} 签到成功, 获得:\n📦{award_text(result)}"
            )
        except Exception as e:
            error_msg = format_error(e)
            if "请勿重复签到" in error_msg or "已签到" in error_msg:
                results.append(f"ℹ️ {char.nickname} 已签到")
            else:
                results.append(f"❌ {char.nickname} 签到失败: {error_msg}")
        await session.commit()
    return results


async def do_ark_sign(session, sender_id: str) -> list[str] | None:
    """执行明日方舟签到"""
    return await _do_sign(session, sender_id, "arknights")


async def do_ef_sign(session, sender_id: str) -> list[str] | None:
    """执行终末地签到"""
    return await _do_sign(session, sender_id, "endfield")
