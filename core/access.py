"""Room-scoped permissions. Host capabilities may further restrict these grants."""
from .base import SIDES, get, need, scalar

LEVELS=("chat","read","edit")


def levels(roots, supplied=None):
    need(supplied is None or (isinstance(supplied,dict) and set(supplied)==set(SIDES)),
         "请分别设置两端协作权限")
    values={}
    for side in SIDES:
        level=supplied[side] if supplied is not None else ("edit" if roots.get(side) else "chat")
        need(level in LEVELS and (level=="chat" or roots.get(side)), "读写协作需要有效项目目录")
        values[side]=level
    return values


def access(db,side):
    grant=get(db,"room").get("access",{}).get(side)
    return grant if grant in LEVELS else ("edit" if scalar(db,"SELECT root FROM peers WHERE side=?",side) else "chat")


def allow(db,side,write=False):
    value=access(db,side)
    need(value!="chat","此端只共享聊天，未授权项目文件。")
    need(not write or value=="edit","此端仅有只读权限，请交给可编辑端处理。")


def grants(db):
    return {side:access(db,side) for side in SIDES}
