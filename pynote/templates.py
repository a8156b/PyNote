"""内置页面模板。"""
from __future__ import annotations

MEETING_HTML = """
<h2>会议信息</h2>
<p>时间：{date}<br>地点：<br>参与人：</p>
<h2>议题</h2>
<ul>
<li>议题一</li>
<li>议题二</li>
</ul>
<h2>结论与行动项</h2>
<p>☐ 行动项一（负责人 / 截止日期）<br>☐ 行动项二（负责人 / 截止日期）</p>
<blockquote>下次会议前需要确认的事项。</blockquote>
""".strip()

WEEKLY_HTML = """
<h2>本周完成</h2>
<ul>
<li>完成事项</li>
</ul>
<h2>进行中</h2>
<ul>
<li>事项（进度 / 风险）</li>
</ul>
<h2>下周计划</h2>
<p>☐ 计划一<br>☐ 计划二<br>☐ 计划三</p>
<h2>需要协助</h2>
<p>写下需要同步或支持的事情。</p>
""".strip()

READING_HTML = """
<p>《书名》 · 作者</p>
<h2>核心观点</h2>
<p>用自己的话概括这一章最重要的观点。</p>
<blockquote>值得反复读的原句。</blockquote>
<h2>我的理解</h2>
<p>这段内容和已有经验有什么联系？</p>
<h2>行动清单</h2>
<p>☐ 可以立刻应用的一件事<br>☐ 需要继续查证的问题</p>
""".strip()

TODO_HTML = """
<p>把今天要做的事情写下来，点一下方框即可完成。</p>
<h2>今天</h2>
<p>☐ 最重要的一件事<br>☐ 第二件事<br>☐ 第三件事</p>
<h2>稍后</h2>
<p>☐ 有空再处理的事情</p>
<h2>完成记录</h2>
<p>☑ 已完成的事情</p>
""".strip()

DIARY_HTML = """
<p style="color:#8c857d;">{date} · 天气</p>
<h2>今天发生了什么</h2>
<p>记录今天值得记住的片段。</p>
<h2>感受</h2>
<p>此刻的情绪和身体状态。</p>
<h2>明天想做的事</h2>
<p>☐ 一件小事</p>
""".strip()


BUILTIN_TEMPLATES = (
    {
        "name": "会议记录",
        "category": "工作",
        "description": "会议信息、议题、结论与行动项",
        "title": "会议记录 {date}",
        "html": MEETING_HTML,
    },
    {
        "name": "周报",
        "category": "工作",
        "description": "本周完成、进行中、下周计划",
        "title": "周报 {date}",
        "html": WEEKLY_HTML,
    },
    {
        "name": "读书笔记",
        "category": "学习",
        "description": "核心观点、原文摘录、行动清单",
        "title": "读书笔记",
        "html": READING_HTML,
    },
    {
        "name": "待办清单",
        "category": "工作",
        "description": "今天、稍后、完成记录",
        "title": "待办清单 {date}",
        "html": TODO_HTML,
    },
    {
        "name": "日记",
        "category": "生活",
        "description": "今天发生的事、感受、明天",
        "title": "日记 {date}",
        "html": DIARY_HTML,
    },
)
