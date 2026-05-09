"""
MES 数据获取模块 - 支持多种认证方式，获取产能和良率数据
使用 pandas 进行数据处理和聚合分析
"""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

import pandas as pd
import requests


class MESClient:
    """MES 系统客户端，支持 cookie / token / basic 三种认证方式"""

    def __init__(self, config):
        mes_config = config.get("mes", {})
        self.base_url = mes_config.get("base_url", "").rstrip("/")
        self.login_url = mes_config.get("login_url", "")
        self.auth_type = mes_config.get("auth_type", "cookie")
        self.username = mes_config.get("username", "")
        self.password = mes_config.get("password", "")
        self.token = mes_config.get("token", "")
        self.login_username_field = mes_config.get("login_username_field", "username")
        self.login_password_field = mes_config.get("login_password_field", "password")
        self.endpoints = mes_config.get("endpoints", {})

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        self._authenticated = False

    def _build_url(self, path):
        if path.startswith("http"):
            return path
        return urljoin(self.base_url, path)

    def authenticate(self):
        if self._authenticated:
            return True
        if self.auth_type == "cookie":
            return self._auth_cookie()
        elif self.auth_type == "token":
            return self._auth_token()
        elif self.auth_type == "basic":
            return self._auth_basic()
        else:
            raise ValueError("不支持的认证方式: {}".format(self.auth_type))

    def _auth_cookie(self):
        login_url = self._build_url(self.login_url)
        data = {
            self.login_username_field: self.username,
            self.login_password_field: self.password,
        }
        try:
            resp = self.session.post(login_url, data=data, timeout=30, allow_redirects=True)
            resp.raise_for_status()
            self._authenticated = True
            return True
        except requests.RequestException as e:
            raise RuntimeError("MES 登录失败 (cookie模式): {}".format(e))

    def _auth_token(self):
        self.session.headers.update({"Authorization": "Bearer {}".format(self.token)})
        self._authenticated = True
        return True

    def _auth_basic(self):
        self.session.auth = (self.username, self.password)
        self._authenticated = True
        return True

    def fetch_data(self, endpoint_key):
        if not self._authenticated:
            self.authenticate()
        endpoint = self.endpoints.get(endpoint_key, "")
        if not endpoint:
            raise ValueError("未配置接口地址: mes.endpoints.{}".format(endpoint_key))
        url = self._build_url(endpoint)
        try:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
            return self._parse_response(resp)
        except requests.RequestException as e:
            raise RuntimeError("MES 数据获取失败 [{}]: {}".format(endpoint_key, e))

    def _parse_response(self, resp):
        content_type = resp.headers.get("Content-Type", "")
        if "application/json" in content_type or resp.text.strip().startswith(("{", "[")):
            return {"type": "json", "data": resp.json()}
        return {"type": "html", "data": resp.text}


class HTMLTableParser(HTMLParser):
    """从 HTML 中提取表格数据"""

    def __init__(self):
        super().__init__()
        self.tables = []
        self._current_table = None
        self._current_row = None
        self._current_cell = None
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._current_table = []
        elif tag == "tr":
            self._current_row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self._current_table is not None:
            self.tables.append(self._current_table)
            self._current_table = None
        elif tag == "tr" and self._current_row is not None:
            if self._current_table is not None:
                self._current_table.append(self._current_row)
            self._current_row = None
        elif tag in ("td", "th"):
            self._in_cell = False
            if self._current_row is not None and self._current_cell is not None:
                self._current_row.append("".join(self._current_cell).strip())
            self._current_cell = None

    def handle_data(self, data):
        if self._in_cell and self._current_cell is not None:
            self._current_cell.append(data)


def extract_number(text):
    """从文本中提取数字"""
    if isinstance(text, (int, float)):
        return float(text)
    match = re.search(r"[\d,.]+", str(text))
    if match:
        return float(match.group().replace(",", ""))
    return 0.0


def _parse_json_to_dataframe(data, field_mapping, name_fields):
    """
    通用 JSON 数据转 DataFrame，字段名从配置中读取
    field_mapping: {"output": ["candidate1", "candidate2"], "target": [...]}
    name_fields: 产线名称候选字段列表
    """
    if isinstance(data, dict):
        items = data.get("data", data.get("items", data.get("lines", data.get("rows", []))))
    elif isinstance(data, list):
        items = data
    else:
        items = []

    if not items:
        return pd.DataFrame()

    records = []
    for item in items:
        record = {}
        # 数值字段：从候选列表中匹配第一个存在的字段
        for col_name, candidates in field_mapping.items():
            val = 0
            for f in candidates:
                if f in item:
                    val = extract_number(item[f])
                    break
            record[col_name] = val

        # 名称字段
        for nf in name_fields:
            if nf in item:
                record["name"] = str(item[nf])
                break
        if "name" not in record:
            record["name"] = "未知"

        records.append(record)

    return pd.DataFrame(records)


def parse_capacity_data(raw_data, field_mapping=None):
    """解析产能数据，字段映射从配置读取"""
    if field_mapping is None:
        field_mapping = {}
    cap_mapping = field_mapping.get("capacity", {})
    name_fields = field_mapping.get("line_name", ["line", "name", "line_name", "workshop"])

    df = pd.DataFrame()

    if raw_data.get("type") == "json":
        df = _parse_json_to_dataframe(raw_data.get("data", {}), cap_mapping, name_fields)
    elif raw_data.get("type") == "html":
        parser = HTMLTableParser()
        parser.feed(raw_data.get("data", ""))
        for table in parser.tables:
            rows = []
            for row in table:
                if len(row) >= 3:
                    rows.append({
                        "name": row[0],
                        "output": extract_number(row[1]),
                        "target": extract_number(row[2]) if len(row) > 2 else 0,
                    })
            if rows:
                df = pd.DataFrame(rows)
                break

    if df.empty or "output" not in df.columns or "target" not in df.columns:
        return {
            "summary": {"total_output": 0, "total_target": 0, "achievement_rate": 0},
            "lines": [],
        }

    df["achievement_rate"] = (df["output"] / df["target"] * 100).where(df["target"] > 0, 0).round(1)
    df = df.sort_values("achievement_rate", ascending=False)

    total_output = int(df["output"].sum())
    total_target = int(df["target"].sum())
    achievement_rate = round(total_output / total_target * 100, 1) if total_target > 0 else 0

    lines = df[["name", "output", "target", "achievement_rate"]].to_dict("records")

    # 附加分析数据
    analysis = _analyze_capacity(df)

    return {
        "summary": {
            "total_output": total_output,
            "total_target": total_target,
            "achievement_rate": achievement_rate,
        },
        "lines": lines,
        "analysis": analysis,
    }


def parse_yield_data(raw_data, field_mapping=None):
    """解析良率数据，字段映射从配置读取"""
    if field_mapping is None:
        field_mapping = {}
    yld_mapping = field_mapping.get("yield_rate", {})
    name_fields = field_mapping.get("line_name", ["line", "name", "line_name", "product"])

    df = pd.DataFrame()

    if raw_data.get("type") == "json":
        df = _parse_json_to_dataframe(raw_data.get("data", {}), yld_mapping, name_fields)
    elif raw_data.get("type") == "html":
        parser = HTMLTableParser()
        parser.feed(raw_data.get("data", ""))
        for table in parser.tables:
            rows = []
            for row in table:
                if len(row) >= 3:
                    rows.append({
                        "name": row[0],
                        "good": extract_number(row[1]),
                        "bad": extract_number(row[2]) if len(row) > 2 else 0,
                    })
            if rows:
                df = pd.DataFrame(rows)
                break

    if df.empty or "good" not in df.columns or "bad" not in df.columns:
        return {
            "summary": {"total_good": 0, "total_bad": 0, "yield_rate": 0},
            "lines": [],
        }

    df["total"] = df["good"] + df["bad"]
    df["yield_rate"] = (df["good"] / df["total"] * 100).where(df["total"] > 0, 0).round(2)
    df = df.sort_values("yield_rate", ascending=False)

    total_good = int(df["good"].sum())
    total_bad = int(df["bad"].sum())
    total_all = total_good + total_bad
    yield_rate = round(total_good / total_all * 100, 2) if total_all > 0 else 0

    lines = df[["name", "good", "bad", "yield_rate"]].to_dict("records")

    analysis = _analyze_yield(df)

    return {
        "summary": {
            "total_good": total_good,
            "total_bad": total_bad,
            "yield_rate": yield_rate,
        },
        "lines": lines,
        "analysis": analysis,
    }


def _analyze_capacity(df):
    """产能分析：识别瓶颈产线、达标情况"""
    if df.empty:
        return {}
    below_target = df[df["achievement_rate"] < 90]
    return {
        "max_line": df.loc[df["achievement_rate"].idxmax(), "name"] if len(df) > 0 else "",
        "max_rate": df["achievement_rate"].max() if len(df) > 0 else 0,
        "min_line": df.loc[df["achievement_rate"].idxmin(), "name"] if len(df) > 0 else "",
        "min_rate": df["achievement_rate"].min() if len(df) > 0 else 0,
        "below_target_count": len(below_target),
        "below_target_lines": below_target["name"].tolist() if len(below_target) > 0 else [],
    }


def _analyze_yield(df):
    """良率分析：识别问题产线"""
    if df.empty:
        return {}
    below_threshold = df[df["yield_rate"] < 95]
    return {
        "best_line": df.loc[df["yield_rate"].idxmax(), "name"] if len(df) > 0 else "",
        "best_rate": df["yield_rate"].max() if len(df) > 0 else 0,
        "worst_line": df.loc[df["yield_rate"].idxmin(), "name"] if len(df) > 0 else "",
        "worst_rate": df["yield_rate"].min() if len(df) > 0 else 0,
        "below_threshold_count": len(below_threshold),
        "below_threshold_lines": below_threshold["name"].tolist() if len(below_threshold) > 0 else [],
    }


def fetch_mes_data(config, time_range=None):
    """主入口：获取 MES 数据并返回汇总结果
    time_range: {"mes_since": datetime, "shift": "day"|"night"|"both"}
    """
    mes_config = config.get("mes", {})

    # 开关检查
    if not mes_config.get("enabled", False):
        return {"capacity": None, "yield": None, "error": "MES 功能未启用 (mes.enabled = false)"}

    if not mes_config.get("base_url"):
        return {"capacity": None, "yield": None, "error": "MES 地址未配置"}

    # 时间范围（默认最近3天）
    if time_range is None:
        from datetime import datetime as dt, timedelta
        tr_config = config.get("time_range", {})
        mes_days = tr_config.get("mes_days", 3)
        time_range = {
            "mes_since": dt.now() - timedelta(days=mes_days),
            "shift": tr_config.get("shift", "both"),
        }

    field_mapping = mes_config.get("field_mapping", {})

    client = MESClient(config)
    try:
        client.authenticate()
    except Exception as e:
        return {"capacity": None, "yield": None, "error": "MES 登录失败: {}".format(e)}

    result = {"capacity": None, "yield": None, "error": None, "time_range": time_range}

    if mes_config.get("endpoints", {}).get("capacity"):
        try:
            raw_capacity = client.fetch_data("capacity")
            result["capacity"] = parse_capacity_data(raw_capacity, field_mapping)
        except Exception as e:
            result["error"] = "产能数据获取失败: {}".format(e)

    if mes_config.get("endpoints", {}).get("yield_rate"):
        try:
            raw_yield = client.fetch_data("yield_rate")
            result["yield"] = parse_yield_data(raw_yield, field_mapping)
        except Exception as e:
            prefix = "; " if result["error"] else ""
            result["error"] = (result["error"] or "") + prefix + "良率数据获取失败: {}".format(e)

    return result
