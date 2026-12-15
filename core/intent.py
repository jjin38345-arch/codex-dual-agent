"""Conservative command recognition for fresh user turns only, never archive ingestion."""
from __future__ import annotations

import re
from .base import SIDES, fingerprint, get, now, one, put, scalar

# Standalone connection questions only. A task, quote, example or appended
# instruction is intentionally outside this vocabulary.
LINK_QUERY=re.compile(
    r"(?:请|帮我|请问|顺便|简单|麻烦|再|现在|目前|先|只){0,5}"
    r"(?:(?:测试|检查|检测|确认|核对|看|查)(?:一下|下|看)?(?:当前|现在|目前)?)?"
    r"(?:你们(?:两个|俩)?|双方|两端|双端|插件)?"
    r"(?:是否(?:已|已经)?(?:成功)?配对|(?:已经|已)?(?:连上|配对成功|成功配对|配对)(?:了吗|了没|没有|吗|了)?|"
    r"(?:配对|连接|协作(?:连接|通道|插件)?|协同(?:通道)?|通信|通讯|连通性|协作通道|联通性)"
    r"(?:状态|情况|了吗|了没|是否成功|(?:是否|有没有|是不是|已|已经)?(?:正常|恢复|连通|联通|成功|在线|可用|连接|配对)(?:了没|了吗|吗|了)?)?)"
    r"[？?。！!]*")


def link_query(text):
    if not isinstance(text,str) or not text.strip() or len(text)>72 or "\n" in text.strip():
        return False
    value=re.sub(r"[ \t　]+","",text.strip())
    if value in ("配对","连接","协作","协同","通信","通讯","双端协作","双方协作","你们协作","你们两个协作"):
        return False
    return bool(LINK_QUERY.fullmatch(value)) and bool(
        re.search(r"检测|测试|检查|确认|核对|看|查|状态|情况|是否|是不是|了吗|了没|吗|有没有|连通性|联通性|[?？]",value))


NO = re.compile(r"(?:不要|不能|不准|不希望|不必让|不让|请别|不用|无需|不想|不需要|不允许|禁止|别|停止|取消|暂缓|暂不|不再|不必|别让|请勿|不让|拒绝|不进行)"
                r"[^。！？\n]{0,19}(?:两[个边端方]|双方|另一|对方|协[作同]|合作|共同|一[起来]|分工|联手|商量|唤醒|派单|双端|双人|配合)|"
                r"(?:你|本次|这次|这回|这件事|请).{0,10}(?:自己|独自|单独|单端|一个人).{0,8}(?:完成|做|处理|来|执行|解决)|"
                r"(?:只|仅)(?:让|由)?(?:你|codex|antigravity|agy)(?:来|做|负责|处理|完成)|"
                r"do(?:n.t| not) (?:team up|collaborate|delegate|work together)|(?:alone|by yourself)\b",re.I)
EXAMPLE = re.compile(r"(?:如果|假设|假如|例如|举例|举个例|比如|打个比方|例子|比方说|如何(?:让|请|叫|使)|怎么(?:让|请|叫|使)|如果说|对话回顾|聊天记录|复述|演示|提到|说明文字|文档内容|以下是|模仿|会触发|表达式|说的是|上面这句|这句话|写着|他说|文本中|示例|样例|测试用例|提示词|模板|历史(?:对话|聊天|记录|内容)|"
                     r"之前说|刚才说|上次说|转述|原句|原话|引用|摘录|翻译|解释下|分析这句|是什么意思|会不会|能否|"
                     r"会怎么|是不是|是否|可以吗|怎么用|怎么办|如何触发|能不能|帮我写一句|有人说|他说|她说|写成|"
                     r"what if|for example|how (?:to|do)|would you|does .+ work)",re.I)
BOTH = re.compile(r"(?:你们(?:俩|两个|两位)?|双方|两[边端方]|两个\s*(?:agent|智能体|助手|模型)|"
                  r"(?:codex|你)\s*(?:和|跟|与|、|及|\+|×)\s*(?:antigravity|agy|codex|另一边|对方)|"
                  r"(?:antigravity|agy)\s*(?:和|跟|与|、|及|\+|×)\s*codex)"
                  r"[^。；;!?！？\n]{0,25}?(?:协作|协同|分工|合作|共同|一起|一块|联合|联手|配合|商量|协商|独立(?:研究|调查)|各自|合力)|"
                  r"(?:自主|自行|自动)分工|(?:请|帮我|让双方|让他们|双端|双智能体)(?:协作|合作|共同|协同)(?:完成|处理|做|研究|执行)|"
                  r"\b(?:work together|team up|collaborate (?:with|on)|split (?:this|the) (?:task|work))\b",re.I)
REVIEW = re.compile(r"(?:请|让|找|交给|叫|通知|喊|派给)?(?:另一(?:边|端|个(?:智能体|助手)?)|对方|搭档|另一方)"
                    r".{0,12}(?:检查|看看|审查|复审|复核|核实|核查|验收|review)|"
                    r"(?:请|让|交给)(?:\s*codex|\s*antigravity|\s*agy)\s*(?:独立)?(?:检查|复核|审查|review)|"
                    r"ask (?:the )?(?:other|peer).{0,12}review",re.I)
RESUME = re.compile(r"(?:你们|双方|两边|协作|一起|共同|接着上次).{0,8}(?:继续|恢复|接着|接续)|"
                    r"(?:继续|恢复|接着).{0,10}(?:协作|协同|分工|合作)|resume (?:our|the) collaboration",re.I)
FIRST = re.compile(r"先.{0,18}(?:商量|协商|可行性|讨论|方案|计划).{0,22}(?:给我|我看|确认|批准|再做|再执行|审批)|"
                   r"(?:给我|让我看|先出|先交|提交).{0,8}(?:方案|计划)|等我(?:确认|批准)|plan first",re.I)
DIRECT = re.compile(r"(?:不用|不要|无需|不必|别)(?:先|再)?.{0,8}(?:给|出|等|看|提交|做)?.{0,4}(?:方案|计划|批准|确认)|"
                    r"直接(?:开始|执行|做|干|推进|动手|完成)|skip (?:the )?plan|execute directly",re.I)


def parse(text):
    if not isinstance(text,str) or not text or len(text)>128000:
        return {}
    text=text.strip()
    if text.startswith(("[CDA4","[TASK-ID:","<","{","# AGENTS","PLEASE IMPLEMENT THIS PLAN")):
        return {}
    plain=re.sub(r"(?ms)^\s*>[^\n]*|~~~.*?(?:~~~|\Z)|\x60{3}.*?(?:\x60{3}|\Z)|\x60[^\x60]*\x60|"
                 r"“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|\"[^\"\n]*\"|'[^'\n]*'"," ",text)
    if re.search(r"(?im)^\s*(?:user|assistant|用户|我|助手|系统|历史|样例|示例|例|引用)\s*[：:]|\[CDA4|<[^>]+>",plain):
        return {}
    if not plain.strip() or re.search(r"(?:吗|呢|么)\s*[。!！?？]?\s*$",plain):
        return {}
    # Allow the task itself to be translation, checking citations, or writing tests.
    match=BOTH.search(plain) or REVIEW.search(plain) or RESUME.search(plain)
    context=EXAMPLE.search(plain)
    if context and (not match or context.start()<=match.start() or
            re.search(r"触发|意思|这句话|能否|如何|会不会|能不能|可以吗|怎么用|是不是",plain[match.end():])):
        return {}
    if re.search(r"[？?]",plain):
        return {}
    direct=bool(DIRECT.search(plain))
    cleaned=DIRECT.sub("",plain)
    if NO.search(cleaned):
        return {"intent":"solo","mode":""}
    if re.search(r"(?:你们|双方).{0,15}(?:别|不要|不能|无需|不许|不必|不想|拒绝|停止|取消|不用).{0,6}(?:一起|协作|协同|共同|合作|分工)",plain):
        return {"intent":"solo","mode":""}
    if RESUME.search(cleaned):
        kind="resume"
    elif REVIEW.search(cleaned):
        kind="review"
    elif BOTH.search(cleaned) or re.search(r"先(?:一起)?(?:商量|协商|讨论).{0,10}(?:给我|方案)",cleaned):
        kind="team"
    elif direct and re.search(r"(?:不用|不要|不必|无需|别)(?:先)?.{0,6}(?:方案|计划)",plain):
        kind="team"
    else:
        return {}
    mode="always" if FIRST.search(cleaned) else "off" if direct else ""
    return {"intent":kind,"mode":mode}


def trigger(db, side, message, payload):
    """One action per current user input. PreInvocation can repeat during a turn."""
    if not isinstance(message,str) or not message.strip() or side not in SIDES:
        return ""
    if side=="agy":
        m=re.fullmatch(r"\s*<USER_REQUEST>(.*?)</USER_REQUEST>\s*",message,re.S)
        if m:
            message=m[1]
    turn=payload.get("turn_id") or payload.get("userMessageId") or payload.get("user_message_id")
    key=fingerprint(message.strip()+str(turn or ""))
    prior=get(db,"command:"+side,{})
    if prior.get("key")==key:
        return ""
    put(db,"command:"+side,{"key":key})
    intent=parse(message)
    if not intent and re.fullmatch(r"(?:请)?(?:继续|恢复|接着)(?:执行|处理)?\s*(?:第\s*\d+\s*阶段|阶段\s*\d+)[。！! ]*",message.strip()):
        intent={"intent":"resume"}
    solo=intent.get("intent")=="solo"
    if get(db,"solo:"+side,False)!=solo:
        put(db,"solo:"+side,solo)
    if not intent or solo:
        return ""
    if get(db,"pendingEdit"):
        return "共享会话配置正在等待生效，不新建任务。请先完成当前步骤及文件交接。"
    if intent["intent"]=="resume":
        from .agenda import resume
        t=resume(db,side,{"text":message})
        if not t:
            return "没有可唯一恢复的自主任务，请先核对任务列表，不要另建任务。"
    else:
        from .agenda import begin
        t=begin(db,side,{"text":message},intent)
    put(db,"command:"+side,{"key":key,"task":t["id"],"at":now()})
    return "已登记自主协作 "+t["id"]+"。读 room_context，按 next 执行，不重复建单。"
