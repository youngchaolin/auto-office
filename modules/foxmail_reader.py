"""
Foxmail 邮件解析模块 - 解析 Foxmail 本地存储的邮件文件
支持 Foxmail 7.x 的 mbox 变体格式和独立 .eml 文件
"""
import os
import re
import email
import mailbox
from email.header import decode_header
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta


def _ensure_naive(dt):
    """将带时区的 datetime 转为 naive datetime（去除时区信息用于比较）"""
    if dt is None:
        return datetime.now()
    if dt.tzinfo is not None:
        from datetime import timezone
        return dt.replace(tzinfo=None)
    return dt


def get_shift(dt, shifts_config):
    """判断给定时间属于哪个班次
    返回: "day" / "night"
    """
    dt = _ensure_naive(dt)
    day_cfg = shifts_config.get("day_shift", {})
    night_cfg = shifts_config.get("night_shift", {})

    day_start = int(day_cfg.get("start", "08:00").split(":")[0])
    day_end = int(day_cfg.get("end", "20:00").split(":")[0])

    hour = dt.hour
    if day_start <= hour < day_end:
        return "day"
    return "night"


def get_shift_label(shift):
    """返回班次中文标签"""
    return "白班" if shift == "day" else "晚班"


def decode_header_value(value):
    """解码邮件头值（处理 =?UTF-8?B?xxx?= 等编码）"""
    if value is None:
        return ""
    parts = decode_header(value)
    result = []
    for part, charset in parts:
        if isinstance(part, bytes):
            try:
                charset = charset or "utf-8"
                result.append(part.decode(charset, errors="replace"))
            except (LookupError, UnicodeDecodeError):
                result.append(part.decode("utf-8", errors="replace"))
        else:
            result.append(str(part))
    return "".join(result)


def extract_email_body(msg):
    """提取邮件正文（优先 text/plain，回退到 text/html）"""
    body_parts = {"text": "", "html": ""}

    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain" and not body_parts["text"]:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        body_parts["text"] = payload.decode(charset, errors="replace")
                    except (LookupError, UnicodeDecodeError):
                        body_parts["text"] = payload.decode("utf-8", errors="replace")
            elif content_type == "text/html" and not body_parts["html"]:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        body_parts["html"] = payload.decode(charset, errors="replace")
                    except (LookupError, UnicodeDecodeError):
                        body_parts["html"] = payload.decode("utf-8", errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            content_type = msg.get_content_type()
            try:
                text = payload.decode(charset, errors="replace")
            except (LookupError, UnicodeDecodeError):
                text = payload.decode("utf-8", errors="replace")
            if content_type == "text/html":
                body_parts["html"] = text
            else:
                body_parts["text"] = text

    # 优先返回纯文本
    return body_parts["text"] or strip_html(body_parts["html"])


def strip_html(html_text):
    """简单去除 HTML 标签"""
    if not html_text:
        return ""
    clean = re.sub(r"<style[^>]*>.*?</style>", "", html_text, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<script[^>]*>.*?</script>", "", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<[^>]+>", "", clean)
    clean = re.sub(r"&nbsp;", " ", clean)
    clean = re.sub(r"&lt;", "<", clean)
    clean = re.sub(r"&gt;", ">", clean)
    clean = re.sub(r"&amp;", "&", clean)
    clean = re.sub(r"&quot;", '"', clean)
    clean = re.sub(r"\s+", " ", clean)
    return clean.strip()


def parse_single_email(filepath):
    """解析单个邮件文件（.eml 格式或 mbox 中的单封邮件）"""
    try:
        with open(filepath, "rb") as f:
            msg = email.message_from_binary_file(f)
    except (IOError, email.errors.MessageError):
        return None

    if msg is None:
        return None

    subject = decode_header_value(msg.get("Subject", ""))
    sender = decode_header_value(msg.get("From", ""))
    recipients = decode_header_value(msg.get("To", ""))
    date_str = msg.get("Date", "")

    try:
        date = parsedate_to_datetime(date_str)
    except (ValueError, TypeError):
        date = datetime.now()

    body = extract_email_body(msg)

    return {
        "subject": subject,
        "sender": sender,
        "recipients": recipients,
        "date": date,
        "body": body[:2000],  # 截取前2000字符
        "filepath": filepath,
    }


def find_foxmail_account_dir(data_path, account):
    """在 Foxmail Storage 目录下查找对应账号的邮件目录"""
    if not os.path.isdir(data_path):
        return None

    # Foxmail 7.x 目录结构: Storage/账号邮箱/
    # 尝试直接匹配账号名
    for name in os.listdir(data_path):
        full = os.path.join(data_path, name)
        if os.path.isdir(full):
            # 账号目录名可能是完整邮箱或邮箱前缀
            if account.lower() in name.lower():
                return full

    # 如果没找到，返回 data_path 本身（可能直接指向账号目录）
    return data_path


def scan_mail_files(account_dir):
    """扫描账号目录下的所有邮件文件
    Foxmail 目录结构示例：
      account_dir/
        inbox/          # 收件箱
          *.box          # mbox 格式文件（多个邮件合并在一个文件）
        Sent Mail/       # 已发送
        ...
    返回: 邮件文件路径列表
    """
    mail_files = []
    if not os.path.isdir(account_dir):
        return mail_files

    for root, dirs, filenames in os.walk(account_dir):
        for filename in filenames:
            filepath = os.path.join(root, filename)
            # Foxmail 邮件数据文件通常无扩展名或有 .box 扩展名
            # 也支持 .eml 文件
            if filename.endswith((".eml", ".box")) or "." not in filename:
                mail_files.append(filepath)

    return mail_files


def parse_mbox_file(filepath):
    """解析 mbox 格式文件，返回邮件列表"""
    emails = []
    try:
        mbox = mailbox.mbox(filepath)
        for msg in mbox:
            try:
                subject = decode_header_value(msg.get("Subject", ""))
                sender = decode_header_value(msg.get("From", ""))
                recipients = decode_header_value(msg.get("To", ""))
                date_str = msg.get("Date", "")

                try:
                    date = parsedate_to_datetime(date_str)
                except (ValueError, TypeError):
                    date = datetime.now()

                body = extract_email_body(msg)

                emails.append({
                    "subject": subject,
                    "sender": sender,
                    "recipients": recipients,
                    "date": date,
                    "body": body[:2000],
                    "filepath": filepath,
                })
            except Exception:
                continue
    except (mailbox.NoSuchMailboxError, IOError, email.errors.MessageError):
        pass
    return emails


def parse_all_emails(mail_files):
    """解析所有邮件文件，支持 mbox 和单文件格式"""
    all_emails = []

    for filepath in mail_files:
        # 先尝试作为 mbox 解析
        mbox_emails = parse_mbox_file(filepath)
        if mbox_emails:
            all_emails.extend(mbox_emails)
        else:
            # 回退到单文件解析
            email_data = parse_single_email(filepath)
            if email_data:
                all_emails.append(email_data)

    return all_emails


def score_email(email_data, rules):
    """根据规则对邮件进行重要性评分
    返回:
      - priority: "high" / "medium" / "low"
      - score: 数值分数（越高越重要）
      - needs_reply: 是否需要回复
      - matched_keywords: 匹配到的关键词列表
    """
    subject = email_data.get("subject", "")
    sender = email_data.get("sender", "")
    body = email_data.get("body", "")
    full_text = (subject + " " + body).lower()

    score = 0
    matched_keywords = []
    priority = "low"

    keywords_config = rules.get("keywords", {})
    high_keywords = [k.lower() for k in keywords_config.get("high", [])]
    medium_keywords = [k.lower() for k in keywords_config.get("medium", [])]

    # 匹配高优先级关键词
    for kw in high_keywords:
        if kw in full_text:
            score += 10
            matched_keywords.append(kw)

    # 匹配中优先级关键词
    for kw in medium_keywords:
        if kw in full_text:
            score += 5
            matched_keywords.append(kw)

    # 重要发件人加分
    important_senders = [s.lower() for s in rules.get("important_senders", [])]
    sender_lower = sender.lower()
    for s in important_senders:
        if s in sender_lower:
            score += 15
            matched_keywords.append("发件人:{}".format(s))

    # 需要回复检测
    reply_markers = [r.lower() for r in rules.get("reply_markers", [])]
    needs_reply = any(m in full_text for m in reply_markers)
    if needs_reply:
        score += 3

    # 确定优先级
    if score >= 10:
        priority = "high"
    elif score >= 5:
        priority = "medium"

    return {
        "priority": priority,
        "score": score,
        "needs_reply": needs_reply,
        "matched_keywords": list(set(matched_keywords)),
    }


def read_foxmail_emails(config, time_range=None):
    """
    主入口：读取 Foxmail 邮件并按重要性排序
    time_range: {"email_since": datetime, "shift": "day"|"night"|"both"}
    返回: 排序后的邮件列表
    """
    foxmail_config = config.get("foxmail", {})
    rules = config.get("email_rules", {})
    shifts_config = config.get("shifts", {})

    data_path = foxmail_config.get("data_path", "")
    account = foxmail_config.get("account", "")

    if not data_path or not os.path.isdir(data_path):
        raise ValueError("Foxmail 数据目录不存在: {}".format(data_path))

    # 查找账号目录
    account_dir = find_foxmail_account_dir(data_path, account)
    if account_dir is None:
        raise ValueError("未找到账号 '{}' 的邮件目录，请检查配置".format(account))

    # 扫描邮件文件
    mail_files = scan_mail_files(account_dir)
    if not mail_files:
        raise ValueError("在目录 '{}' 中未找到邮件文件".format(account_dir))

    # 解析所有邮件
    emails = parse_all_emails(mail_files)

    # 时间范围过滤
    if time_range is None:
        tr_config = config.get("time_range", {})
        email_days = tr_config.get("email_days", 2)
        email_since = datetime.now() - timedelta(days=email_days)
        shift_filter = tr_config.get("shift", "both")
    else:
        email_since = time_range.get("email_since", datetime.now() - timedelta(days=2))
        shift_filter = time_range.get("shift", "both")

    # 按日期过滤（统一转为 naive datetime 比较）
    emails = [e for e in emails if _ensure_naive(e.get("date")) >= email_since]

    # 标记班次并过滤
    for e in emails:
        e["shift"] = get_shift(e.get("date", datetime.now()), shifts_config)
        e["shift_label"] = get_shift_label(e["shift"])

    if shift_filter != "both":
        emails = [e for e in emails if e.get("shift") == shift_filter]

    # 评分排序
    for email_data in emails:
        scoring = score_email(email_data, rules)
        email_data.update(scoring)

    # 按分数降序、日期降序排序
    emails.sort(key=lambda e: (e.get("score", 0), e.get("date", datetime.now())), reverse=True)

    return emails
