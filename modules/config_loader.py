"""
配置加载模块 - 加载并验证 config.yaml 配置文件
"""
import os
import yaml


DEFAULT_CONFIG = {
    "foxmail": {
        "data_path": "",
        "account": "",
    },
    "email_rules": {
        "keywords": {"high": [], "medium": []},
        "important_senders": [],
        "reply_markers": [],
    },
    "mes": {
        "enabled": False,
        "base_url": "",
        "login_url": "",
        "auth_type": "cookie",
        "username": "",
        "password": "",
        "token": "",
        "login_username_field": "username",
        "login_password_field": "password",
        "endpoints": {"capacity": "", "yield_rate": ""},
        "field_mapping": {
            "line_name": ["line", "name", "line_name", "workshop", "product", "station"],
            "capacity": {
                "output": ["output", "actual", "quantity", "qty", "count"],
                "target": ["target", "plan", "goal", "target_quantity"],
            },
            "yield_rate": {
                "good": ["good", "pass", "ok", "good_count", "qualified"],
                "bad": ["bad", "fail", "ng", "bad_count", "defect", "unqualified"],
            },
        },
    },
    "time_range": {
        "email_days": 2,
        "mes_days": 3,
        "shift": "both",
    },
    "shifts": {
        "day_shift": {"start": "08:00", "end": "20:00"},
        "night_shift": {"start": "20:00", "end": "08:00"},
    },
    "output": {"dir": "./output", "filename": "dashboard.html"},
}


def deep_merge(base, override):
    """递归合并两个字典，override 中的值覆盖 base"""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(config_path="config.yaml"):
    """加载 YAML 配置文件，合并默认值"""
    if not os.path.exists(config_path):
        raise FileNotFoundError(
            "配置文件不存在: {}\n"
            "请复制 config.yaml 并根据实际环境修改配置。".format(config_path)
        )

    with open(config_path, "r", encoding="utf-8") as f:
        user_config = yaml.safe_load(f)

    if user_config is None:
        user_config = {}

    config = deep_merge(DEFAULT_CONFIG, user_config)
    validate_config(config)
    return config


def validate_config(config):
    """验证必要配置项"""
    # Foxmail 验证
    foxmail = config.get("foxmail", {})
    if not foxmail.get("data_path"):
        raise ValueError("foxmail.data_path 未配置，请设置 Foxmail 数据存储目录")
    if not foxmail.get("account"):
        raise ValueError("foxmail.account 未配置，请设置邮箱账号")

    # MES 验证（仅在启用时验证）
    mes = config.get("mes", {})
    if mes.get("enabled") and mes.get("base_url") and mes.get("auth_type") in ("cookie", "basic"):
        if not mes.get("username"):
            raise ValueError("mes.username 未配置，请设置 MES 登录用户名")

    # 输出目录
    output_dir = config.get("output", {}).get("dir", "./output")
    os.makedirs(output_dir, exist_ok=True)
