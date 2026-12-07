"""纯文本看板格式化"""

from datetime import datetime

from ..api import SklandAPI
from ..db import (
    get_default_ark_character,
    get_default_ef_character,
    get_session,
    get_user_by_platform,
)
from ..schemas import CRED
from ..utils import call_api_with_refresh
from .accounts import ensure_user_umo
from .messages import fmt_time, format_error, sk


def format_ark_board(card) -> list[str]:
    """格式化明日方舟看板"""
    s = card.status
    ap = s.ap
    now_ts = datetime.now().timestamp()

    # 理智
    ap_now = ap.ap_now
    if ap_now >= ap.max:
        ap_str = f"{ap_now} / {ap.max}  (已满)"
    else:
        recover_secs = max(0, ap.completeRecoveryTime - now_ts)
        ap_str = f"{ap_now} / {ap.max}  ({fmt_time(recover_secs)})"

    # 公招：只统计真正进行中的招募（state!=1 且 startTs>0 说明已放置标签）
    finished = card.recruit_finished
    total_r = len(card.recruit)
    active = [r for r in card.recruit if r.state != 1 and r.startTs > 0]
    if total_r == 0 or not active:
        recruit_str = "暂未公招"
    else:
        active_finishes = [r.finishTs for r in active if r.finishTs > now_ts]
        if active_finishes:
            recruit_str = (
                f"{finished}/{total_r} ✓ ({fmt_time(min(active_finishes) - now_ts)})"
            )
        else:
            recruit_str = f"{finished}/{total_r} ✓"

    # 剿灭
    c = card.campaign
    jm_str = (
        f"已领取 {c.reward.current} / {c.reward.total}"
        if c.reward.total > 0
        else "无记录"
    )

    # 每日/每周
    daily = card.routine.daily
    weekly = card.routine.weekly

    # 训练室：空闲单行，进行中拆分为两行
    training = getattr(card.building, "training", None) if card.building else None
    if training and training.trainee and training.trainee.targetSkill != -1:
        char_info = card.charInfoMap.get(training.trainee.charId)
        trainee_name = char_info.name if char_info else "未知"
        train_lines = [
            f"  训练: {trainee_name} {training.training_state}",
            f"     剩余 {fmt_time(max(0, training.remainSecs))}",
        ]
    else:
        train_lines = ["  训练: 空闲中"]

    return [
        f"═ {s.name}",
        f"  理智:    {ap_str}",
        f"  公招:    {recruit_str}",
        f"  剿灭:    {jm_str}",
        f"  每日:    {daily.current} / {daily.total}",
        f"  每周:    {weekly.current} / {weekly.total}",
        *train_lines,
    ]


def format_ef_board(card) -> list[str]:
    """格式化终末地看板"""
    base = card.base
    dungeon = card.dungeon
    dm = card.dailyMission
    wm = card.weeklyMission
    now_ts = datetime.now().timestamp()

    # 理智
    try:
        cur_ap = int(dungeon.curStamina) if dungeon.curStamina else 0
        max_ap = int(dungeon.maxStamina) if dungeon.maxStamina else 1
        max_ts = float(dungeon.maxTs) if dungeon.maxTs else now_ts
        remain_secs = max(0, max_ts - now_ts)
        ap_str = (
            f"{cur_ap} / {max_ap}  (已满)"
            if remain_secs <= 0
            else f"{cur_ap} / {max_ap}  ({fmt_time(remain_secs)})"
        )
    except (TypeError, ValueError):
        ap_str = "未知"

    lines = [
        f"═ {base.name}",
        f"  理智:      {ap_str}",
        f"  每日任务:  活跃度 {dm.dailyActivation} / {dm.maxDailyActivation}",
        f"  每周任务:  每周事务 {wm.score} / {wm.total}",
    ]

    # 据点票券
    domain_lines = []
    for domain in card.domain:
        mgr = domain.moneyMgr
        if not mgr:
            continue
        name = domain.name or "未知据点"
        try:
            total = int(mgr.total) if mgr.total else 0
            count = int(mgr.count) if mgr.count else 0
            domain_lines.append(f"  {name}:  {count} / {total}")
        except (TypeError, ValueError):
            domain_lines.append(f"  {name}:  数据异常")
    if domain_lines:
        lines.append("  据点票券:")
        lines.extend(domain_lines)

    return lines


# ==================== 指令实现 ====================


async def cmd_board(plugin, event, game: str):
    """明日方舟 / 终末地 纯文本看板"""
    sender_id = event.get_sender_id()
    await ensure_user_umo(event)
    async with await get_session() as session:
        user = await get_user_by_platform(session, sender_id)
        if not user:
            yield event.plain_result(sk("未绑定森空岛账号."))
            return

        cred = CRED(cred=user.cred, token=user.cred_token)
        if game == "arknights":
            char = await get_default_ark_character(session, user)
            if not char:
                yield event.plain_result(sk("未找到绑定的[Arknights]角色."))
                return
            try:
                card = await call_api_with_refresh(
                    user, SklandAPI.ark_card, cred, str(char.uid)
                )
                await session.commit()
            except Exception as e:
                yield event.plain_result(sk(format_error(e)))
                return
            lines = format_ark_board(card)
        else:
            char = await get_default_ef_character(session, user)
            if not char:
                yield event.plain_result(sk("未找到绑定的[EndField]角色."))
                return
            try:
                card = await call_api_with_refresh(
                    user,
                    SklandAPI.endfield_card,
                    cred,
                    user.user_id or sender_id,
                    char,
                )
                await session.commit()
            except Exception as e:
                yield event.plain_result(sk(format_error(e)))
                return
            lines = format_ef_board(card)

        yield event.plain_result(sk("\n".join(lines)))


async def cmd_mr(plugin, event):
    """综合看板(管理员)"""
    sender_id = event.get_sender_id()
    await ensure_user_umo(event)
    async with await get_session() as session:
        user = await get_user_by_platform(session, sender_id)
        if not user:
            yield event.plain_result(sk("未绑定森空岛账号."))
            return

        cred = CRED(cred=user.cred, token=user.cred_token)
        ark_char = await get_default_ark_character(session, user)
        if ark_char:
            try:
                card = await call_api_with_refresh(
                    user, SklandAPI.ark_card, cred, str(ark_char.uid)
                )
                ark_lines = ["### Arknights", *format_ark_board(card)]
            except Exception as e:
                ark_lines = [f"### Arknights\n{format_error(e)}"]
            await session.commit()
        else:
            ark_lines = ["### Arknights\n未绑定角色"]

        ef_char = await get_default_ef_character(session, user)
        if ef_char:
            try:
                card = await call_api_with_refresh(
                    user,
                    SklandAPI.endfield_card,
                    cred,
                    user.user_id or sender_id,
                    ef_char,
                )
                ef_lines = ["### EndField", *format_ef_board(card)]
            except Exception as e:
                ef_lines = [f"### EndField\n{format_error(e)}"]
            await session.commit()
        else:
            ef_lines = ["### EndField\n未绑定角色"]

        final_lines = ["══^森空岛综合看板^══", *ark_lines]
        if ark_lines and ef_lines:
            final_lines.append("")
        final_lines.extend(ef_lines)
        yield event.plain_result(sk("\n".join(final_lines)))
