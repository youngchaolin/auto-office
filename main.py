#!/usr/bin/env python3
"""
Auto Office - 自动化办公系统
读取 Foxmail 邮件 + 获取 MES 数据，生成科技感 HTML 仪表盘
"""
import argparse
import sys
import os
import traceback
from datetime import datetime, timedelta

# 将项目根目录加入路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.config_loader import load_config
from modules.foxmail_reader import read_foxmail_emails
from modules.mes_fetcher import fetch_mes_data
from modules.dashboard import generate_dashboard


def parse_args():
    parser = argparse.ArgumentParser(
        description="Auto Office - 自动化办公仪表盘系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python main.py                                    # 运行全部模块
  python main.py -c my_config.yaml                  # 指定配置文件
  python main.py --email-only                       # 仅运行邮件模块
  python main.py --mes-only                         # 仅运行 MES 模块
  python main.py --email-days 3                     # 查询最近3天邮件
  python main.py --mes-days 5                       # 查询最近5天MES数据
  python main.py --email-days 7 --shift day         # 仅查白班邮件
  python main.py --email-since 2026-05-01           # 查询指定日期起邮件
  python main.py -o ./my_output                     # 指定输出目录
        """,
    )
    parser.add_argument(
        "-c", "--config", default="config.yaml",
        help="配置文件路径 (默认: config.yaml)"
    )
    parser.add_argument(
        "-o", "--output", default=None,
        help="输出目录 (覆盖配置文件中的设置)"
    )
    parser.add_argument(
        "--email-only", action="store_true",
        help="仅运行邮件读取模块"
    )
    parser.add_argument(
        "--mes-only", action="store_true",
        help="仅运行 MES 数据获取模块"
    )

    # 时间范围参数
    time_group = parser.add_argument_group("时间范围设置")
    time_group.add_argument(
        "--email-days", type=int, default=None,
        help="查询最近N天的邮件 (默认: 配置文件中 time_range.email_days，回退2天)"
    )
    time_group.add_argument(
        "--email-since", type=str, default=None,
        help="查询指定日期起的邮件，格式 YYYY-MM-DD (优先级高于 --email-days)"
    )
    time_group.add_argument(
        "--mes-days", type=int, default=None,
        help="查询最近N天的MES数据 (默认: 配置文件中 time_range.mes_days，回退3天)"
    )
    time_group.add_argument(
        "--mes-since", type=str, default=None,
        help="查询指定日期起的MES数据，格式 YYYY-MM-DD (优先级高于 --mes-days)"
    )
    time_group.add_argument(
        "--shift", type=str, default=None,
        choices=["day", "night", "both"],
        help="按班次过滤: day=白班(8:00-20:00), night=晚班(20:00-8:00), both=全部 (默认: both)"
    )
    return parser.parse_args()


def print_banner():
    print("""
  ╔═══════════════════════════════════════╗
  ║   Auto Office  智能办公自动化系统     ║
  ║         v1.0  |  Python 3.7           ║
  ╚═══════════════════════════════════════╝
    """)


def compute_time_range(config, args, module="email"):
    """根据配置文件 + CLI参数计算时间范围
    module: "email" 或 "mes"
    返回: {"email_since"|"mes_since": datetime, "shift": str, "days": int}
    """
    tr_config = config.get("time_range", {})

    if module == "email":
        days = args.email_days or tr_config.get("email_days", 2)
        since_str = args.email_since
        key = "email_since"
    else:
        days = args.mes_days or tr_config.get("mes_days", 3)
        since_str = args.mes_since
        key = "mes_since"

    if since_str:
        try:
            since = datetime.strptime(since_str, "%Y-%m-%d")
        except ValueError:
            print("[警告] 日期格式错误 '{}'，应使用 YYYY-MM-DD，回退到最近{}天".format(since_str, days))
            since = datetime.now() - timedelta(days=days)
    else:
        since = datetime.now() - timedelta(days=days)

    shift = args.shift or tr_config.get("shift", "both")

    return {key: since, "shift": shift, "days": days}


def run_email_module(config, time_range):
    """运行邮件模块"""
    tr_info = time_range or {}
    email_since = tr_info.get("email_since")
    shift = tr_info.get("shift", "both")
    days = tr_info.get("days", 2)

    since_str = email_since.strftime("%Y-%m-%d") if email_since else "最近{}天".format(days)
    shift_label = {"day": "白班", "night": "晚班", "both": "全部班次"}.get(shift, "全部班次")
    print("[Email] 正在扫描 Foxmail 邮件数据... ({} / {})".format(since_str, shift_label))

    try:
        emails = read_foxmail_emails(config, time_range)
        high_count = sum(1 for e in emails if e.get("priority") == "high")
        medium_count = sum(1 for e in emails if e.get("priority") == "medium")
        need_reply_count = sum(1 for e in emails if e.get("needs_reply"))
        day_count = sum(1 for e in emails if e.get("shift") == "day")
        night_count = sum(1 for e in emails if e.get("shift") == "night")
        print("  - 共扫描 {} 封邮件 (白班 {} / 晚班 {})".format(len(emails), day_count, night_count))
        print("  - 高优先级: {} 封".format(high_count))
        print("  - 中优先级: {} 封".format(medium_count))
        print("  - 需要回复: {} 封".format(need_reply_count))
        return emails
    except Exception as e:
        print("[Email] 错误: {}".format(e))
        traceback.print_exc()
        return []


def run_mes_module(config, time_range):
    """运行 MES 模块"""
    tr_info = time_range or {}
    mes_since = tr_info.get("mes_since")
    shift = tr_info.get("shift", "both")
    days = tr_info.get("days", 3)

    since_str = mes_since.strftime("%Y-%m-%d") if mes_since else "最近{}天".format(days)
    shift_label = {"day": "白班", "night": "晚班", "both": "全部班次"}.get(shift, "全部班次")
    print("[MES] 正在获取 MES 生产数据... ({} / {})".format(since_str, shift_label))

    try:
        mes_data = fetch_mes_data(config, time_range)
        if mes_data.get("error"):
            print("  - 警告: {}".format(mes_data["error"]))
        if mes_data.get("capacity"):
            cap = mes_data["capacity"]["summary"]
            print("  - 产能数据: 产出 {} / 目标 {} / 达成率 {}%".format(
                cap["total_output"], cap["total_target"], cap["achievement_rate"]
            ))
        if mes_data.get("yield"):
            yld = mes_data["yield"]["summary"]
            print("  - 良率数据: 良品 {} / 不良 {} / 良率 {}%".format(
                yld["total_good"], yld["total_bad"], yld["yield_rate"]
            ))
        return mes_data
    except Exception as e:
        print("[MES] 错误: {}".format(e))
        traceback.print_exc()
        return {"capacity": None, "yield": None, "error": str(e)}


def main():
    args = parse_args()
    print_banner()

    # 加载配置
    print("[Config] 加载配置文件: {}".format(args.config))
    try:
        config = load_config(args.config)
    except Exception as e:
        print("[Config] 加载失败: {}".format(e))
        sys.exit(1)

    # 输出目录
    output_dir = args.output or config.get("output", {}).get("dir", "./output")
    output_filename = config.get("output", {}).get("filename", "dashboard.html")

    # 计算时间范围
    email_time_range = compute_time_range(config, args, "email")
    mes_time_range = compute_time_range(config, args, "mes")

    emails = []
    mes_data = {"capacity": None, "yield": None, "error": None}

    if args.email_only:
        emails = run_email_module(config, email_time_range)
    elif args.mes_only:
        mes_data = run_mes_module(config, mes_time_range)
    else:
        emails = run_email_module(config, email_time_range)
        print()
        mes_data = run_mes_module(config, mes_time_range)

    # 汇总时间范围信息，传递给仪表盘
    dashboard_time_range = {
        "email_since_str": email_time_range.get("email_since", datetime.now()).strftime("%Y-%m-%d"),
        "mes_since_str": mes_time_range.get("mes_since", datetime.now()).strftime("%Y-%m-%d"),
        "email_days": email_time_range.get("days", 2),
        "mes_days": mes_time_range.get("days", 3),
        "shift": email_time_range.get("shift", "both"),
    }

    # 生成仪表盘
    print()
    print("[Dashboard] 正在生成 HTML 仪表盘...")
    try:
        if mes_data is None:
            mes_data = {"capacity": None, "yield": None, "error": None}
        output_path = generate_dashboard(emails, mes_data, output_dir, output_filename, dashboard_time_range)
        print("[Dashboard] 仪表盘已生成: {}".format(os.path.abspath(output_path)))
    except Exception as e:
        print("[Dashboard] 生成失败: {}".format(e))
        traceback.print_exc()
        sys.exit(1)

    print()
    print("  完成! 用浏览器打开 {} 查看仪表盘".format(os.path.abspath(output_path)))


if __name__ == "__main__":
    main()
