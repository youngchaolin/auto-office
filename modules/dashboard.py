"""
HTML 仪表盘生成模块 - 使用 Plotly 生成交互式图表，Jinja2 渲染页面
"""
import os
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import plotly.offline as py_offline
from jinja2 import Environment, FileSystemLoader


# ---- 邮件数据处理 ----

def prepare_email_data(emails):
    """准备邮件数据用于模板渲染，只保留需要关注的邮件"""
    result = []
    for email in emails:
        if email.get("score", 0) > 0 or email.get("needs_reply"):
            date = email.get("date")
            date_str = date.strftime("%m-%d %H:%M") if date else ""
            result.append({
                "subject": email.get("subject", "(无主题)"),
                "sender": email.get("sender", "未知"),
                "date_str": date_str,
                "priority": email.get("priority", "low"),
                "score": email.get("score", 0),
                "needs_reply": email.get("needs_reply", False),
                "matched_keywords": email.get("matched_keywords", []),
                "shift": email.get("shift", ""),
                "shift_label": email.get("shift_label", ""),
            })
    return result


def get_email_stats_df(emails):
    """邮件统计，返回 DataFrame 用于图表和汇总"""
    records = []
    for email in emails:
        records.append({
            "priority": email.get("priority", "low"),
            "score": email.get("score", 0),
            "needs_reply": email.get("needs_reply", False),
        })
    return pd.DataFrame(records) if records else pd.DataFrame(columns=["priority", "score", "needs_reply"])


# ---- MES 数据处理 ----

def _rate_color(rate, threshold):
    """根据达标阈值返回颜色类名和hex色值"""
    if rate >= threshold:
        return {"cls": "tx-c", "hex": COLORS["green"]}
    return {"cls": "tx-w", "hex": COLORS["amber"]}


def prepare_mes_data(mes_result):
    """准备 MES 数据用于模板渲染（预计算所有 CSS 值，避免模板中 Jinja2 条件语句）"""
    if mes_result is None:
        return {"capacity": None, "yield": None, "error": None, "update_time": ""}

    result = {
        "capacity": None,
        "yield": None,
        "error": mes_result.get("error"),
        "update_time": datetime.now().strftime("%H:%M:%S"),
    }

    cap = mes_result.get("capacity")
    if cap:
        cap_summary = cap.get("summary", {})
        cap_rate = cap_summary.get("achievement_rate", 0)
        cap_color = _rate_color(cap_rate, 90)
        cap_lines = []
        for line in cap.get("lines", []):
            lc = _rate_color(line.get("achievement_rate", 0), 90)
            cap_lines.append(dict(line,
                color_cls=lc["cls"],
                color_style="color:{};".format(lc["hex"])))
        result["capacity"] = {
            "summary": dict(cap_summary, color_cls=cap_color["cls"], color_hex=cap_color["hex"],
                total_output_fmt="{:,}".format(int(cap_summary.get("total_output", 0))),
                total_target_fmt="{:,}".format(int(cap_summary.get("total_target", 0)))),
            "lines": cap_lines,
        }

    yld = mes_result.get("yield")
    if yld:
        yld_summary = yld.get("summary", {})
        yld_rate = yld_summary.get("yield_rate", 0)
        yld_color = _rate_color(yld_rate, 95)
        yld_lines = []
        for line in yld.get("lines", []):
            lc = _rate_color(line.get("yield_rate", 0), 95)
            yld_lines.append(dict(line,
                color_cls=lc["cls"],
                color_style="color:{};".format(lc["hex"])))
        result["yield"] = {
            "summary": dict(yld_summary, color_cls=yld_color["cls"], color_hex=yld_color["hex"],
                total_good_fmt="{:,}".format(int(yld_summary.get("total_good", 0)))),
            "lines": yld_lines,
        }

    # Gauge 布局：预计算完整 style 字符串，避免模板中 {{ }} 出现在 CSS 上下文
    has_cap = result["capacity"] is not None
    has_yld = result["yield"] is not None
    gauge_cols = "1fr 1fr" if (has_cap and has_yld) else "1fr"
    result["gauge_style"] = "display:grid;grid-template-columns:{};gap:10px;margin-top:10px;".format(gauge_cols)

    return result


# ---- Plotly 图表构建 ----

# 深色主题配色
COLORS = {
    "bg": "rgba(0,0,0,0)",
    "paper_bg": "rgba(0,0,0,0)",
    "font": "#9899a0",
    "grid": "rgba(255,255,255,0.05)",
    "zero_line": "rgba(255,255,255,0.08)",
    "accent": "#818cf8",
    "green": "#34d399",
    "amber": "#fbbf24",
    "rose": "#fb7185",
    "cyan": "#22d3ee",
    "purple": "#c084fc",
    "slate": "#94a3b8",
}

LAYOUT_DARK = dict(
    paper_bgcolor=COLORS["paper_bg"],
    plot_bgcolor=COLORS["bg"],
    font=dict(color=COLORS["font"], size=11),
    xaxis=dict(
        gridcolor=COLORS["grid"],
        zerolinecolor=COLORS["zero_line"],
        tickfont=dict(color=COLORS["font"], size=9),
    ),
    yaxis=dict(
        gridcolor=COLORS["grid"],
        zerolinecolor=COLORS["zero_line"],
        tickfont=dict(color=COLORS["font"], size=9),
    ),
    margin=dict(l=16, r=16, t=28, b=16),
    hovermode="closest",
)


def build_email_priority_chart(df):
    """邮件优先级分布环形图"""
    if df.empty:
        return ""

    priority_counts = df["priority"].value_counts()
    labels_map = {"high": "高优先级", "medium": "中优先级", "low": "低优先级"}
    colors_map = {"high": COLORS["rose"], "medium": COLORS["amber"], "low": COLORS["green"]}

    labels = [labels_map.get(k, k) for k in priority_counts.index]
    values = priority_counts.values.tolist()
    marker_colors = [colors_map.get(k, COLORS["slate"]) for k in priority_counts.index]

    fig = go.Figure(data=[
        go.Pie(
            labels=labels, values=values,
            hole=0.6,
            marker=dict(colors=marker_colors, line=dict(color="rgba(0,0,0,0.3)", width=1)),
            textinfo="label+value",
            textfont=dict(size=11),
            hoverinfo="label+percent",
        )
    ])
    fig.update_layout(
        title=dict(text="邮件优先级分布", font=dict(size=14, color=COLORS["font"])),
        paper_bgcolor=COLORS["paper_bg"],
        font=dict(color=COLORS["font"]),
        margin=dict(l=10, r=10, t=40, b=10),
        showlegend=False,
    )
    return py_offline.plot(fig, output_type="div", include_plotlyjs=False)


def build_capacity_chart(capacity_data):
    """产能数据柱状图 - 产出 vs 目标"""
    if not capacity_data or not capacity_data.get("lines"):
        return ""

    lines = capacity_data["lines"]
    if not lines:
        return ""

    df = pd.DataFrame(lines)
    df = df.sort_values("achievement_rate", ascending=False)

    fig = go.Figure()

    # 产出柱状图
    fig.add_trace(go.Bar(
        name="实际产出",
        x=df["name"], y=df["output"],
        marker=dict(
            color=COLORS["accent"],
            line=dict(color="rgba(129, 140, 248, 0.25)", width=1),
        ),
        text=df["output"].apply(lambda v: "{:,.0f}".format(v)),
        textposition="outside",
        textfont=dict(color=COLORS["accent"], size=10),
        hovertemplate="<b>%{x}</b><br>实际产出: %{y:,.0f}<extra></extra>",
    ))

    # 目标线 / 第二组柱
    fig.add_trace(go.Bar(
        name="计划目标",
        x=df["name"], y=df["target"],
        marker=dict(
            color=COLORS["slate"],
            opacity=0.5,
            line=dict(color="rgba(148, 163, 184, 0.25)", width=1),
        ),
        text=df["target"].apply(lambda v: "{:,.0f}".format(v)),
        textposition="outside",
        textfont=dict(color=COLORS["slate"], size=10),
        hovertemplate="<b>%{x}</b><br>计划目标: %{y:,.0f}<extra></extra>",
    ))

    fig.update_layout(
        title=dict(text="产能数据 - 产出 vs 目标", font=dict(size=14, color=COLORS["font"])),
        barmode="group",
        bargap=0.25,
        bargroupgap=0.1,
        **LAYOUT_DARK,
    )
    fig.update_xaxes(tickangle=-15)
    fig.update_yaxes(title="数量")
    return py_offline.plot(fig, output_type="div", include_plotlyjs=False)


def build_yield_chart(yield_data):
    """良率数据图表 - 良品/不良品堆叠 + 良率折线"""
    if not yield_data or not yield_data.get("lines"):
        return ""

    lines = yield_data["lines"]
    if not lines:
        return ""

    df = pd.DataFrame(lines)
    df = df.sort_values("yield_rate", ascending=False)

    fig = go.Figure()

    # 良品柱
    fig.add_trace(go.Bar(
        name="良品",
        x=df["name"], y=df["good"],
        marker=dict(
            color=COLORS["green"],
            line=dict(color="rgba(52, 211, 153, 0.25)", width=1),
        ),
        hovertemplate="<b>%{x}</b><br>良品: %{y:,.0f}<extra></extra>",
    ))

    # 不良品柱
    fig.add_trace(go.Bar(
        name="不良品",
        x=df["name"], y=df["bad"],
        marker=dict(
            color=COLORS["rose"],
            line=dict(color="rgba(251, 113, 133, 0.25)", width=1),
        ),
        hovertemplate="<b>%{x}</b><br>不良品: %{y:,.0f}<extra></extra>",
    ))

    # 良率折线 (副Y轴)
    fig.add_trace(go.Scatter(
        name="良率",
        x=df["name"], y=df["yield_rate"],
        mode="lines+markers+text",
        marker=dict(color=COLORS["amber"], size=10, symbol="diamond"),
        line=dict(color=COLORS["amber"], width=2.5),
        text=[f"{v}%" for v in df["yield_rate"]],
        textposition="top center",
        textfont=dict(color=COLORS["amber"], size=11),
        yaxis="y2",
        hovertemplate="<b>%{x}</b><br>良率: %{y:.2f}%<extra></extra>",
    ))

    fig.update_layout(
        title=dict(text="良率数据 - 良品/不良品分布", font=dict(size=14, color=COLORS["font"])),
        barmode="stack",
        bargap=0.3,
        yaxis=dict(
            title="数量", side="left",
            gridcolor=COLORS["grid"],
            zerolinecolor=COLORS["zero_line"],
            tickfont=dict(color=COLORS["font"], size=10),
        ),
        yaxis2=dict(
            title="良率 (%)", overlaying="y", side="right",
            range=[0, 105],
            gridcolor="rgba(0,0,0,0)",
            tickfont=dict(color=COLORS["amber"], size=10),
            titlefont=dict(color=COLORS["amber"]),
        ),
        paper_bgcolor=COLORS["paper_bg"],
        plot_bgcolor=COLORS["bg"],
        font=dict(color=COLORS["font"], size=12),
        margin=dict(l=20, r=20, t=30, b=20),
        hovermode="closest",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    fig.update_xaxes(tickangle=-15)
    return py_offline.plot(fig, output_type="div", include_plotlyjs=False)


def build_gauge_chart(value, title, color_bar=None):
    """仪表盘图 - 用于达成率/良率总览"""
    if color_bar is None:
        color_bar = COLORS["accent"]
    fig = go.Figure(data=[
        go.Indicator(
            mode="gauge+number",
            value=value,
            number=dict(font=dict(size=40, color=COLORS["font"]), suffix="%"),
            title=dict(text=title, font=dict(size=13, color=COLORS["font"])),
            gauge=dict(
                axis=dict(range=[0, 100], tickcolor=COLORS["font"], tickfont=dict(size=9)),
                bar=dict(color=color_bar, thickness=0.15),
                bgcolor="rgba(255,255,255,0.05)",
                borderwidth=1,
                bordercolor="rgba(255,255,255,0.1)",
                steps=[
                    dict(range=[0, 60], color="rgba(251, 113, 133, 0.10)"),
                    dict(range=[60, 85], color="rgba(251, 191, 36, 0.10)"),
                    dict(range=[85, 100], color="rgba(52, 211, 153, 0.10)"),
                ],
                threshold=dict(
                    line=dict(color=COLORS["rose"], width=2),
                    thickness=0.8, value=60,
                ),
            ),
        )
    ])
    fig.update_layout(
        paper_bgcolor=COLORS["paper_bg"],
        font=dict(color=COLORS["font"]),
        margin=dict(l=10, r=10, t=40, b=10),
        height=220,
    )
    return py_offline.plot(fig, output_type="div", include_plotlyjs=False)


# ---- 主入口 ----

def generate_dashboard(emails, mes_result, output_dir="./output", output_filename="dashboard.html", time_range=None):
    """生成完整的 HTML 仪表盘"""
    if time_range is None:
        time_range = {}
    template_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates"
    )
    env = Environment(loader=FileSystemLoader(template_dir))
    template = env.get_template("dashboard.j2")

    # -- 邮件数据 --
    filtered_emails = prepare_email_data(emails)
    df_email = get_email_stats_df(emails)
    # 班次统计
    day_count = sum(1 for e in emails if e.get("shift") == "day")
    night_count = sum(1 for e in emails if e.get("shift") == "night")

    email_stats = {
        "total": len(emails),
        "important": int((df_email["score"] > 0).sum()) if not df_email.empty else 0,
        "high": int((df_email["priority"] == "high").sum()) if not df_email.empty else 0,
        "medium": int((df_email["priority"] == "medium").sum()) if not df_email.empty else 0,
        "needs_reply": int(df_email["needs_reply"].sum()) if not df_email.empty else 0,
        "day_count": day_count,
        "night_count": night_count,
    }

    # -- MES 数据 --
    mes_data = prepare_mes_data(mes_result)

    # -- Plotly 图表 --
    charts_html = {}
    try:
        email_pie = build_email_priority_chart(df_email)
        if email_pie:
            charts_html["email_priority"] = email_pie
    except Exception:
        pass

    try:
        if mes_data.get("capacity"):
            capacity_chart = build_capacity_chart(mes_data["capacity"])
            if capacity_chart:
                charts_html["capacity"] = capacity_chart
            gauge = build_gauge_chart(
                mes_data["capacity"]["summary"]["achievement_rate"],
                "产能达成率",
                COLORS["accent"],
            )
            if gauge:
                charts_html["capacity_gauge"] = gauge
    except Exception:
        pass

    try:
        if mes_data.get("yield"):
            yield_chart = build_yield_chart(mes_data["yield"])
            if yield_chart:
                charts_html["yield"] = yield_chart
            gauge = build_gauge_chart(
                mes_data["yield"]["summary"]["yield_rate"],
                "综合良率",
                COLORS["green"],
            )
            if gauge:
                charts_html["yield_gauge"] = gauge
    except Exception:
        pass

    # 获取 Plotly.js (内联，纯离线)
    plotly_js = py_offline.get_plotlyjs()

    # 时间范围显示信息
    shift = time_range.get("shift", "both")
    shift_display = {"day": "白班 (8:00-20:00)", "night": "晚班 (20:00-8:00)", "both": "全部班次"}.get(shift, "全部班次")

    html = template.render(
        update_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        emails=filtered_emails,
        email_stats=email_stats,
        mes_data=mes_data,
        charts=charts_html,
        plotly_js=plotly_js,
        min=min,
        int=int,
        time_range=time_range,
        time_range_display={
            "email_since": time_range.get("email_since_str", ""),
            "mes_since": time_range.get("mes_since_str", ""),
            "shift": shift,
            "shift_display": shift_display,
        },
    )

    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, output_filename)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path
