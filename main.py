"""AstrBot 插件入口：森空岛（Skland）

指令前缀为 /sk，提供账号绑定、签到、看板、角色卡片与公招推荐功能。
具体业务逻辑拆分在 services/ 下，本文件仅负责指令注册与轻量编排。
"""

import asyncio
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .api import SklandAPI
from .db import (
    SkUser,
    get_ark_characters,
    get_ef_characters,
    get_session,
    get_user_by_platform,
    init_db,
)
from .schemas import CRED
from .services import accounts, boards, cards, recruit, stamina
from .services.messages import sk


class SklandPlugin(Star):
    """森空岛插件：查询鹰角网络旗下游戏数据"""

    def __init__(self, context: Context):
        super().__init__(context)
        self.data_dir = Path("data/plugin_data/astrbot-plugin-skland")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "skland.db"
        self._qrcode_tasks: dict[str, dict] = {}
        self._alert_task = None
        self._alert_stop_event = asyncio.Event()

    @filter.on_plugin_loaded()
    async def on_plugin_loaded(self, metadata=None):
        """插件（含热重载）加载完成：初始化数据库并启动体力预警轮询"""
        await init_db(str(self.db_path))
        logger.info("[Skland] 插件已加载，数据库就绪")
        stamina.start_alert_loop(self)

    async def terminate(self):
        """插件卸载/热重载时取消后台任务，避免旧实例的轮询继续运行"""
        self._alert_stop_event.set()
        if self._alert_task and not self._alert_task.done():
            self._alert_task.cancel()
            try:
                await self._alert_task
            except asyncio.CancelledError:
                pass
        logger.info("[Skland] 插件已卸载，后台任务已停止")

    # ==================== 指令组 ====================

    @filter.command_group("sk")
    def sk(self):
        """森空岛主指令组"""
        pass

    # ==================== 绑定相关 ====================

    @sk.command("login")
    async def cmd_login(self, event: AstrMessageEvent):
        """扫码绑定森空岛账号（推荐） 用法: /sk login"""
        async for r in accounts.cmd_login(self, event):
            yield r

    @sk.command("bind")
    async def cmd_bind(self, event: AstrMessageEvent, cred: str, cred_token: str):
        """手动绑定  用法: /sk bind <cred> <cred_token>"""
        sender_id = event.get_sender_id()
        umo = event.unified_msg_origin
        async with await get_session() as session:
            user = await get_user_by_platform(session, sender_id)
            if user:
                user.cred = cred
                user.cred_token = cred_token
                user.umo = umo
            else:
                user = SkUser(
                    platform_user_id=sender_id,
                    cred=cred,
                    cred_token=cred_token,
                    umo=umo,
                )
                session.add(user)
                await session.flush()

            cred_data = CRED(cred=cred, token=cred_token)
            try:
                user.user_id = await SklandAPI.get_user_ID(cred_data)
            except Exception:
                pass
            await accounts.sync_binding_chars(session, user, cred_data)
            await session.commit()
        yield event.plain_result(sk("绑定成功!"))

    @sk.command("unbind")
    async def cmd_unbind(self, event: AstrMessageEvent):
        """解绑账号  用法: /sk unbind"""
        sender_id = event.get_sender_id()
        async with await get_session() as session:
            user = await get_user_by_platform(session, sender_id)
            if not user:
                yield event.plain_result(sk("你还没有绑定账号."))
                return
            await session.delete(user)
            await session.commit()
        yield event.plain_result(sk("已解绑."))

    @sk.command("sync")
    async def cmd_sync(self, event: AstrMessageEvent):
        """手动同步角色  用法: /sk sync"""
        sender_id = event.get_sender_id()
        async with await get_session() as session:
            user = await get_user_by_platform(session, sender_id)
            if not user:
                yield event.plain_result(sk("未绑定森空岛账号."))
                return
            try:
                await accounts.sync_binding_chars(
                    session, user, CRED(cred=user.cred, token=user.cred_token)
                )
                await session.commit()
                ark_chars = await get_ark_characters(session, user)
                ef_chars = await get_ef_characters(session, user)
                parts = ["✅ 角色列表同步成功!"]
                if ark_chars:
                    parts.append(f"[Arknights]: {len(ark_chars)}个")
                if ef_chars:
                    parts.append(f"[EndField]: {len(ef_chars)}个")
                if not ark_chars and not ef_chars:
                    parts.append("未找到任何角色")
                yield event.plain_result(sk("\n".join(parts)))
            except Exception as e:
                yield event.plain_result(sk(f"同步失败: {e}"))

    # ==================== 签到 ====================

    async def _sign(self, event: AstrMessageEvent, game: str):
        sender_id = event.get_sender_id()
        async with await get_session() as session:
            results = await (
                accounts.do_ark_sign if game == "arknights" else accounts.do_ef_sign
            )(session, sender_id)
        if results is None:
            yield event.plain_result(sk("未绑定森空岛账号."))
        elif not results:
            name = "Arknights" if game == "arknights" else "EndField"
            yield event.plain_result(sk(f"未找到绑定的[{name}]角色."))
        else:
            yield event.plain_result(sk("\n\n".join(results)))

    @sk.command("arksign")
    async def cmd_arksign(self, event: AstrMessageEvent):
        """明日方舟签到  用法: /sk arksign"""
        async for r in self._sign(event, "arknights"):
            yield r

    @sk.command("efsign")
    async def cmd_efsign(self, event: AstrMessageEvent):
        """终末地签到  用法: /sk efsign"""
        async for r in self._sign(event, "endfield"):
            yield r

    @sk.command("sign")
    async def cmd_sign(self, event: AstrMessageEvent):
        """一键签到所有游戏  用法: /sk sign"""
        sender_id = event.get_sender_id()
        async with await get_session() as session:
            ark_results = await accounts.do_ark_sign(session, sender_id)
            ef_results = await accounts.do_ef_sign(session, sender_id)

        if ark_results is None or ef_results is None:
            yield event.plain_result(sk("未绑定森空岛账号."))
            return

        all_results: list[str] = []
        if ark_results:
            all_results.append("### Arknights")
            all_results.extend(ark_results)
        if ef_results:
            if all_results:
                all_results.append("")
            all_results.append("### EndField")
            all_results.extend(ef_results)
        if not all_results:
            yield event.plain_result(sk("未找到任何可签到的角色."))
            return
        yield event.plain_result(sk("\n".join(all_results)))

    # ==================== 纯文本看板 ====================

    @sk.command("arkmr")
    async def cmd_arkmr(self, event: AstrMessageEvent):
        """明日方舟看板  用法: /sk arkmr"""
        async for r in boards.cmd_board(self, event, "arknights"):
            yield r

    @sk.command("efmr")
    async def cmd_efmr(self, event: AstrMessageEvent):
        """终末地看板  用法: /sk efmr"""
        async for r in boards.cmd_board(self, event, "endfield"):
            yield r

    @sk.command("mr")
    async def cmd_mr(self, event: AstrMessageEvent):
        """综合看板(管理员)  用法: /sk mr"""
        async for r in boards.cmd_mr(self, event):
            yield r

    # ==================== 卡片渲染 ====================

    def _get_bg_path(self, game: str) -> str:
        """获取卡片背景图片路径；game 为 'ark' 或 'endfield'"""
        from .config import RES_DIR

        base = self.data_dir.parent / "resources" / "images" / "background"
        path = base / ("endfield/default_bg.jpg" if game == "endfield" else "bg.jpg")
        if path.exists():
            return str(path)
        return str(
            RES_DIR
            / "images/background"
            / ("endfield/default_bg.jpg" if game == "endfield" else "bg.jpg")
        )

    @sk.command("arkcard")
    async def cmd_arkcard(self, event: AstrMessageEvent):
        """明日方舟卡片  用法: /sk arkcard"""
        async for r in cards.cmd_card(self, event, "arknights"):
            yield r

    @sk.command("efcard")
    async def cmd_efcard(self, event: AstrMessageEvent):
        """终末地卡片  用法: /sk efcard"""
        async for r in cards.cmd_card(self, event, "endfield"):
            yield r

    # ==================== 公招推荐 ====================

    @sk.command("recruit")
    async def cmd_recruit(self, event: AstrMessageEvent):
        """明日方舟公开招募标签推荐  用法: /sk recruit [标签1 标签2 ...] 或直接发送截图"""
        async for r in recruit.cmd_recruit(self, event):
            yield r
