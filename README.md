# Auto Office - 智能办公自动化系统

解析 Foxmail 本地邮件 + 获取 MES 生产数据，生成科技感 HTML 仪表盘。纯离线运行，无需外网。

## 环境要求

- Python 3.7+
- 操作系统：Windows / macOS / Linux

## 快速开始

```bash
# 1. 创建虚拟环境（推荐）
python -m venv venv
source venv/bin/activate      # macOS / Linux
venv\Scripts\activate         # Windows

# 2. 安装依赖
pip install -r requirements.txt

# 3. 复制并修改配置文件
cp test_config.yaml config.yaml
# 编辑 config.yaml，填入 Foxmail 数据路径和 MES 地址

# 4. 运行
python main.py

# 5. 浏览器打开 output/dashboard.html 查看仪表盘
```

## 安装包及版本

### Python 3.7（公司内网环境）

```
pyyaml==5.4.1
jinja2==3.0.3
requests==2.27.1
numpy==1.21.6
pandas==1.3.5
plotly==5.9.0
```

### Python 3.13（开发环境）

```
pyyaml==6.0.2
jinja2==3.1.6
requests==2.32.5
numpy==2.3.3
pandas==2.3.2
plotly==6.3.0
```

### 离线安装

如果内网无法访问 PyPI，在有网的机器上先下载 wheel 包：

```bash
pip download -d ./packages -r requirements.txt
```

将 `packages/` 目录拷贝到内网机器后安装：

```bash
pip install --no-index --find-links=./packages -r requirements.txt
```

## 项目结构

```
auto-office/
├── main.py                  # 程序入口
├── config.yaml              # 用户配置文件（需自行创建）
├── test_config.yaml         # 测试配置模板
├── requirements.txt         # Python 依赖
├── README.md
├── modules/
│   ├── config_loader.py     # 配置加载与验证
│   ├── foxmail_reader.py    # Foxmail 本地邮件解析
│   ├── mes_fetcher.py       # MES 数据获取
│   └── dashboard.py         # HTML 仪表盘生成 (Plotly + Jinja2)
├── templates/
│   └── dashboard.j2         # Jinja2 模板
├── test_data/               # 测试邮件数据
└── output/                  # 输出目录
    └── dashboard.html       # 生成的仪表盘（单文件，纯离线）
```

## 配置说明 (config.yaml)

```yaml
# Foxmail 本地数据
foxmail:
  data_path: "./test_data"           # Foxmail Storage 目录路径
  account: "your_email@company.com"  # 邮箱账号

# 邮件筛选规则
email_rules:
  keywords:
    high: ["紧急", "重要", "审批", "故障", "异常"]
    medium: ["报告", "周报", "月报", "通知", "会议", "提醒"]
  important_senders: ["boss@company.com", "manager@company.com"]
  reply_markers: ["请回复", "请确认", "请处理", "请审批", "请知悉"]

# MES 数据（默认关闭，确认 API 格式后再开启）
mes:
  enabled: false                     # 设为 true 启用 MES
  base_url: "http://mes.company.com"
  login_url: "/api/login"
  auth_type: "cookie"                # cookie / token / basic
  username: ""
  password: ""
  token: ""
  endpoints:
    capacity: "/api/production/capacity"
    yield_rate: "/api/production/yield"
  field_mapping:                     # MES API 返回字段映射
    line_name: ["line", "name", "line_name", "workshop"]
    capacity:
      output: ["output", "actual", "quantity", "qty"]
      target: ["target", "plan", "goal", "target_quantity"]
    yield_rate:
      good: ["good", "pass", "ok", "good_count", "qualified"]
      bad: ["bad", "fail", "ng", "bad_count", "defect", "unqualified"]

# 时间范围（默认值，CLI 参数可覆盖）
time_range:
  email_days: 2     # 邮件默认查询最近 2 天
  mes_days: 3       # MES 默认查询最近 3 天
  shift: "both"     # both / day / night

# 班次定义
shifts:
  day_shift:        # 白班 8:00 - 20:00
    start: "08:00"
    end: "20:00"
  night_shift:      # 晚班 20:00 - 次日 8:00
    start: "20:00"
    end: "08:00"

# 输出
output:
  dir: "./output"
  filename: "dashboard.html"
```

## CLI 参数

```
python main.py [选项]

选项:
  -c, --config CONFIG       配置文件路径 (默认: config.yaml)
  -o, --output OUTPUT       输出目录
  --email-only              仅运行邮件模块
  --mes-only                仅运行 MES 模块

时间范围:
  --email-days N            查询最近 N 天的邮件 (默认: 2)
  --email-since DATE        从指定日期起查询邮件 (YYYY-MM-DD)
  --mes-days N              查询最近 N 天的 MES 数据 (默认: 3)
  --mes-since DATE          从指定日期起查询 MES 数据 (YYYY-MM-DD)
  --shift {day,night,both}  按班次过滤 (默认: both)

示例:
  python main.py --email-days 7 --shift day     # 最近 7 天白班邮件
  python main.py --email-since 2026-05-01       # 5 月 1 日起的邮件
  python main.py --mes-days 5 --shift night     # 最近 5 天晚班 MES 数据
```

## 仪表盘功能

- 邮件统计卡片（总数 / 高优先级 / 需回复 / 班次分布）
- MES 统计卡片（产能达成率 / 综合良率 / 总产能 / 总良率）
- 邮件优先级环形图 (Plotly)
- 产能柱状图 - 产出 vs 目标 (Plotly)
- 良率分布图 - 良品/不良品堆叠 + 良率折线 (Plotly)
- 达成率仪表盘 (Plotly Gauge)
- 产线明细表格
- 时间范围与班次筛选
- 纯离线单 HTML 文件，无 CDN 依赖

## License

MIT
