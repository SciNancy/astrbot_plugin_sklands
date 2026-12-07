"""统一的回复前缀、错误格式化与时间格式化"""

from ..exception import LoginException, UnauthorizedException

PREFIX = "## Sklands"


def sk(text: str) -> str:
    """统一添加插件前缀，便于外部插件识别来源"""
    return f"{PREFIX}\n{text}"


def format_error(e: Exception) -> str:
    """格式化异常为友好的错误消息，Token 失效时提示重新登录"""
    msg = str(e)
    if isinstance(e, (LoginException, UnauthorizedException)):
        if "Token 已失效" in msg:
            return msg
        return f"Token 已失效, 请使用 /sk login 重新扫码绑定.\n原始错误: {msg}"
    return f"请求失败: {msg}"


def fmt_time(seconds: float) -> str:
    """格式化秒数为「Xh Xm」"""
    if seconds <= 0:
        return "0m"
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"
