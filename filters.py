"""Jinja2 模板过滤器与格式化工具"""

from datetime import datetime, timedelta

# ==================== 时间格式化 ====================


def format_timestamp(timestamp: float) -> str:
    """将秒数格式化为「X天X小时X分钟」"""
    delta = timedelta(seconds=timestamp)
    days = delta.days
    hours, remainder = divmod(delta.seconds, 3600)
    minutes = remainder // 60

    if days > 0:
        return f"{days}天{hours}小时{minutes}分钟"
    if hours > 0:
        return f"{hours}小时{minutes}分钟"
    return f"{minutes}分钟"


def time_to_next_monday_4am(now_ts: float) -> str:
    now = datetime.fromtimestamp(now_ts)
    days_until_monday = (7 - now.weekday()) % 7
    next_monday = now + timedelta(days=days_until_monday)
    next_monday_4am = next_monday.replace(hour=4, minute=0, second=0, microsecond=0)
    if now > next_monday_4am:
        next_monday_4am += timedelta(weeks=1)
    return format_timestamp((next_monday_4am - now).total_seconds())


def time_to_next_4am(now_ts: float) -> str:
    now = datetime.fromtimestamp(now_ts)
    next_4am = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if now > next_4am:
        next_4am += timedelta(days=1)
    return format_timestamp((next_4am - now).total_seconds())


def format_stamina_time(remaining_seconds: float) -> str:
    """将剩余秒数格式化为 XXh XXmin"""
    if remaining_seconds <= 0:
        return "已满"
    hours = int(remaining_seconds // 3600)
    minutes = int((remaining_seconds % 3600) // 60)
    if hours > 0:
        return f"{hours}h {minutes}min"
    return f"{minutes}min"


def format_date_ymd(timestamp: str | float) -> str:
    """时间戳 → YYYY-MM-DD（苏醒日）"""
    ts = float(timestamp) if isinstance(timestamp, str) else timestamp
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


# ==================== 图标映射 ====================

DOMAIN_MAP: dict[str, dict[str, str]] = {
    "domain_1": {"name": "四号谷地", "gradient": "green-linear"},
    "domain_2": {"name": "武陵", "gradient": "blue-linear"},
}


def get_domain_info(domain_id: str) -> dict[str, str]:
    """根据 domainId 获取据点信息（名称和渐变样式类）"""
    return DOMAIN_MAP.get(domain_id, {"name": "未知据点", "gradient": "gray-linear"})


RARITY_COLOR_MAP: dict[str, str] = {
    "rarity_6": "#FF7101",
    "rarity_5": "#FFCC00",
    "rarity_4": "#A85FD6",
    "rarity_3": "#00B0FF",
}


def get_rarity_color(rarity_key: str) -> str:
    return RARITY_COLOR_MAP.get(rarity_key, "#FFFFFF")


EQUIP_RARITY_COLOR_MAP: dict[str, str] = {
    "equip_rarity_6": "#FF7101",
    "equip_rarity_5": "#FFCC00",
    "equip_rarity_4": "#A85FD6",
    "equip_rarity_3": "#00B0FF",
}


def get_equip_rarity_color(rarity_key: str) -> str:
    return EQUIP_RARITY_COLOR_MAP.get(rarity_key, "#FFFFFF")


PROFESSION_MAP: dict[str, str] = {
    "profession_assault": "assault",
    "profession_supporter": "supporter",
    "profession_caster": "caster",
    "profession_vanguard": "vanguard",
    "profession_guard": "guard",
    "profession_defender": "defender",
    "profession_sniper": "sniper",
    "profession_medic": "medic",
}


def get_profession_icon(profession_key: str) -> str:
    return f"profession/{PROFESSION_MAP.get(profession_key, 'unknown')}.png"


PROPERTY_MAP: dict[str, str] = {
    "char_property_fire": "fire",
    "char_property_cryst": "cryst",
    "char_property_natural": "natural",
    "char_property_pulse": "pulse",
    "char_property_physical": "physical",
}


def get_property_icon(property_key: str) -> str:
    return f"property/{PROPERTY_MAP.get(property_key, 'unknown')}.png"


def format_money_wan(value: str | int | None) -> str:
    """货币数值 ≥10000 时以万为单位显示整数部分，否则原样返回"""
    if value is None:
        return ""
    try:
        iv = int(float(value))
    except (TypeError, ValueError):
        return ""
    return f"{iv // 10000}万" if iv >= 10000 else str(iv)
