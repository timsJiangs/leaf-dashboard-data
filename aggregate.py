#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Leaf Dashboard 数据聚合脚本
===========================

抓取天气 / 美股行情 / 新闻 / 历史上的今天，清洗后输出 dashboard.json。
所有数据源免费、无需 API key，仅依赖 Python 标准库。

数据源：
  - 天气         Open-Meteo          https://api.open-meteo.com
  - 美股行情     腾讯行情             https://qt.gtimg.cn
  - 新闻         IT之家 + 新华网 RSS
  - 历史上的今天 百度百科             https://baike.baidu.com/cms/home/eventsOnHistory

用法：
  python3 aggregate.py [输出路径]
  不传参数时输出到标准输出，便于 `python3 aggregate.py > dashboard.json`。
"""

import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, date, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9 fallback
    ZoneInfo = None

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

UA = "LeafDashboard/0.1 (aggregation script; contact: leaf-dashboard@example.com)"

# 目标时区：设备在中国，日期/星期按北京时间算
TZ = timezone(timedelta(hours=8))

# 天气：三座城市（名称 / 英文名 / 经纬度）
CITIES = [
    {"name": "深圳", "subtitle": "Shenzhen", "lat": 22.5431, "lon": 114.0579},
    {"name": "旧金山", "subtitle": "San Francisco", "lat": 37.7749, "lon": -122.4194},
    {"name": "伦敦", "subtitle": "London", "lat": 51.5074, "lon": -0.1278},
]

# 行情：纳斯达克综合指数 + 美股七巨头（腾讯代码 / 展示名 / 展示代码）
STOCKS = [
    {"code": "usIXIC", "symbol": "NASDAQ", "name": "纳斯达克"},
    {"code": "usNVDA", "symbol": "NVDA", "name": "英伟达"},
    {"code": "usAAPL", "symbol": "AAPL", "name": "苹果"},
    {"code": "usMSFT", "symbol": "MSFT", "name": "微软"},
    {"code": "usGOOGL", "symbol": "GOOGL", "name": "谷歌"},
    {"code": "usAMZN", "symbol": "AMZN", "name": "亚马逊"},
    {"code": "usMETA", "symbol": "META", "name": "Meta"},
    {"code": "usTSLA", "symbol": "TSLA", "name": "特斯拉"},
]

# 新闻 RSS 源（简体中文）
NEWS_FEEDS = [
    {"url": "https://www.ithome.com/rss/", "take": 2},
    {"url": "http://www.xinhuanet.com/politics/news_politics.xml", "take": 1},
]
NEWS_COUNT = 6
NEWS_SUMMARY_LEN = 90  # 摘要最大字符数

HISTORY_COUNT = 2  # 历史上的今天条数

# WMO 天气代码 -> 中文
WMO_CN = {
    0: "晴", 1: "大致晴朗", 2: "局部多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨",
    56: "冻毛毛雨", 57: "冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "冻雨",
    71: "小雪", 73: "中雪", 75: "大雪",
    77: "雪粒",
    80: "阵雨", 81: "阵雨", 82: "强阵雨",
    85: "阵雪", 86: "阵雪",
    95: "雷暴", 96: "雷暴伴冰雹", 99: "雷暴伴冰雹",
}

WEEKDAYS_CN = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def http_get(url, timeout=20, decode="utf-8", headers=None):
    """发起 GET 请求并返回解码后的文本。失败返回 None。"""
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except Exception as e:
        print(f"[warn] 请求失败 {url}: {e}", file=sys.stderr)
        return None
    for enc in (decode, "utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="ignore")


def strip_html(s):
    """去 HTML 标签、反转义实体、压缩空白。"""
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


# ---------------------------------------------------------------------------
# 天气
# ---------------------------------------------------------------------------

def fetch_weather():
    results = []
    for city in CITIES:
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={city['lat']}&longitude={city['lon']}"
            "&current=temperature_2m,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min"
            "&timezone=auto&forecast_days=2"
        )
        text = http_get(url)
        if not text:
            results.append({**city, "temp": "--", "condition": "--",
                            "range": "--", "local_time": "--"})
            continue
        try:
            d = json.loads(text)
            cur = d.get("current", {})
            daily = d.get("daily", {})
            temp = round(cur.get("temperature_2m", 0))
            code = cur.get("weather_code", 0)
            tmax = daily.get("temperature_2m_max", [0])[0]
            tmin = daily.get("temperature_2m_min", [0])[0]
            tmax_list = daily.get("temperature_2m_max", [0])
            tmin_list = daily.get("temperature_2m_min", [0])
            forecast = ""
            if len(tmax_list) > 1 and len(tmin_list) > 1:
                forecast = f"明日 {round(tmin_list[1])}° / {round(tmax_list[1])}°"
            # 当地时间：取 current.time 的 HH:MM
            t = cur.get("time", "")  # 形如 2026-12-12T14:00
            local_time = t[11:16] if len(t) >= 16 else "--"
            results.append({
                "name": city["name"],
                "subtitle": city["subtitle"],
                "temp": f"{temp}°C",
                "condition": WMO_CN.get(code, "多云"),
                "range": f"{round(tmin)}° / {round(tmax)}°",
                "forecast": forecast,
                "local_time": local_time,
            })
        except Exception as e:
            print(f"[warn] 天气解析失败 {city['name']}: {e}", file=sys.stderr)
            results.append({**city, "temp": "--", "condition": "--",
                            "range": "--", "local_time": "--"})
    return results


# ---------------------------------------------------------------------------
# 美股行情
# ---------------------------------------------------------------------------

def fetch_stocks():
    codes = ",".join(s["code"] for s in STOCKS)
    text = http_get(f"https://qt.gtimg.cn/q={codes}", decode="gbk")
    if not text:
        return []
    lines = text.strip().split(";")
    # code -> 字段列表
    data = {}
    for line in lines:
        line = line.strip()
        if not line or "=" not in line:
            continue
        # 形如 v_usNVDA="200~英伟达~NVDA.OQ~...";
        m = re.match(r'v_([A-Za-z0-9.]+)="(.*)"', line)
        if m:
            data[m.group(1).lower()] = m.group(2).split("~")

    results = []
    for s in STOCKS:
        fields = data.get(s["code"].lower())
        if not fields or len(fields) < 33:
            results.append({"symbol": s["symbol"], "name": s["name"],
                            "price": "--", "change_pct": "--", "up": False})
            continue
        try:
            price = float(fields[3])
            pct = float(fields[32])
            prev = float(fields[4])
            price_str = f"{price:,.2f}"
            results.append({
                "symbol": s["symbol"],
                "name": s["name"],
                "price": price_str,
                "change_pct": f"{pct:+.2f}%",
                "up": pct >= 0,
                "prev_close": f"{prev:,.2f}",
            })
        except (ValueError, IndexError) as e:
            print(f"[warn] 行情解析失败 {s['symbol']}: {e}", file=sys.stderr)
            results.append({"symbol": s["symbol"], "name": s["name"],
                            "price": "--", "change_pct": "--", "up": False})
    return results


# ---------------------------------------------------------------------------
# 新闻
# ---------------------------------------------------------------------------

def _clean_news_title(t):
    return strip_html(t)

def _clean_news_summary(d):
    s = strip_html(d)
    if len(s) > NEWS_SUMMARY_LEN:
        s = s[:NEWS_SUMMARY_LEN].rstrip() + "…"
    return s

def fetch_news():
    items = []
    for feed in NEWS_FEEDS:
        text = http_get(feed["url"])
        if not text:
            continue
        try:
            root = ET.fromstring(text)
            feed_items = []
            for item in root.iter("item"):
                title = item.findtext("title") or ""
                desc = item.findtext("description") or ""
                title = _clean_news_title(title)
                desc = _clean_news_summary(desc)
                if title:
                    feed_items.append({"title": title, "summary": desc})
            items.extend(feed_items[:feed["take"]])
        except ET.ParseError as e:
            print(f"[warn] RSS 解析失败 {feed['url']}: {e}", file=sys.stderr)
            continue
    return items[:NEWS_COUNT]


# ---------------------------------------------------------------------------
# 历史上的今天
# ---------------------------------------------------------------------------

def fetch_history():
    now = datetime.now(TZ)
    month = now.month
    day_key = f"{month:02d}{now.day:02d}"
    url = f"https://baike.baidu.com/cms/home/eventsOnHistory/{month}.json"
    text = http_get(url)
    if not text:
        return []
    try:
        d = json.loads(text)
        events = d.get(str(month), {}).get(day_key, [])
    except Exception as e:
        print(f"[warn] 历史上的今天解析失败: {e}", file=sys.stderr)
        return []

    results = []
    for ev in events:
        year = ev.get("year", "")
        title = strip_html(ev.get("title", ""))
        if not title:
            title = strip_html(ev.get("desc", ""))
        if title and year:
            results.append({"year": year, "text": title})
    return results[:HISTORY_COUNT]


# ---------------------------------------------------------------------------
# 待办 / 倒数日（从仓库内可选的 todos.json 读取，便于用户直接编辑）
# ---------------------------------------------------------------------------

def fetch_todos():
    import os
    if not os.path.exists("todos.json"):
        return []
    try:
        with open("todos.json", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        out = []
        for item in data:
            if isinstance(item, dict) and item.get("label"):
                out.append({
                    "label": str(item.get("label")),
                    "date": str(item.get("date", "")),
                })
        return out
    except Exception as e:
        print(f"[warn] todos.json 解析失败: {e}", file=sys.stderr)
        return []


def _fetch_schedule_from_json():
    if not os.path.exists("schedule.json"):
        return []
    try:
        with open("schedule.json", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        out = []
        for item in data:
            if isinstance(item, dict) and item.get("title"):
                out.append({
                    "time": str(item.get("time", "")),
                    "title": str(item.get("title")),
                    "location": str(item.get("location", "")),
                    "prep": str(item.get("prep", "")),
                    "note": str(item.get("note", "")),
                })
        return out
    except Exception as e:
        print(f"[warn] schedule.json 解析失败: {e}", file=sys.stderr)
        return []


def _unfold_ics_lines(text):
    """按 RFC 5545 展开折行（CRLF/LF 后跟空格或制表符）。"""
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = []
    for line in raw_lines:
        if (line.startswith(" ") or line.startswith("\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _unescape_ics_text(val):
    if not val:
        return ""
    return (
        val.replace("\\n", " ")
        .replace("\\N", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _resolve_tz(tzid):
    if not tzid:
        return TZ
    tzid_clean = tzid.strip().strip('"')
    # 常见 Windows / Google 时区别名兜底
    aliases = {
        "China Standard Time": "Asia/Shanghai",
        "Pacific Standard Time": "America/Los_Angeles",
        "Eastern Standard Time": "America/New_York",
        "UTC": "UTC",
        "GMT": "UTC",
    }
    tz_name = aliases.get(tzid_clean, tzid_clean)
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    if tz_name in ("Asia/Shanghai", "Asia/Hong_Kong", "Asia/Taipei"):
        return TZ
    return TZ


def _parse_ics_dt(raw_val, params):
    """
    解析 ICS 日期时间：
    返回 (dt_or_date, is_all_day)。
    - 全天事件（VALUE=DATE 或 8 位 YYYYMMDD）：返回 (datetime(y,m,d,0,0,tzinfo=TZ), True)
    - 带时间事件：转换为 TZ（Asia/Shanghai），返回 (dt_in_tz, False)
    """
    val = raw_val.strip()
    is_date_param = params.get("VALUE", "").upper() == "DATE"
    if is_date_param or re.fullmatch(r"\d{8}", val):
        try:
            d = datetime.strptime(val[:8], "%Y%m%d")
            return d.replace(tzinfo=TZ), True
        except ValueError:
            return None, False

    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", val)
    if not m:
        return None, False
    dt_naive = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    if m.group(3) == "Z":
        dt = dt_naive.replace(tzinfo=timezone.utc).astimezone(TZ)
    else:
        tz = _resolve_tz(params.get("TZID"))
        dt = dt_naive.replace(tzinfo=tz).astimezone(TZ)
    return dt, False


def _parse_ics_duration(dur_str):
    """解析简单 ISO 8601 DURATION（如 PT1H30M, P1D）。"""
    m = re.fullmatch(
        r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
        (dur_str or "").strip(),
    )
    if not m:
        return None
    weeks = int(m.group(1) or 0)
    days = int(m.group(2) or 0)
    hours = int(m.group(3) or 0)
    minutes = int(m.group(4) or 0)
    seconds = int(m.group(5) or 0)
    return timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)


def _rrule_matches_today(rrule_str, start_dt, target_date, exdates):
    """
    轻量 RRULE 判断（纯标准库，支持常见 DAILY / WEEKLY；
    MONTHLY/YEARLY 或复杂 BYMONTHDAY/BYSETPOS 规则暂仅支持基础匹配，其余跳过）。
    """
    if target_date < start_dt.date() or target_date in exdates:
        return False
    parts = {}
    for seg in rrule_str.split(";"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts[k.upper()] = v.upper()

    freq = parts.get("FREQ")
    if freq not in ("DAILY", "WEEKLY"):
        return False

    interval = max(1, int(parts.get("INTERVAL", "1") or "1"))
    until_raw = parts.get("UNTIL")
    if until_raw:
        until_dt, _ = _parse_ics_dt(until_raw, {})
        if until_dt and target_date > until_dt.date():
            return False

    count_raw = parts.get("COUNT")
    max_count = int(count_raw) if count_raw and count_raw.isdigit() else None

    if freq == "DAILY":
        delta_days = (target_date - start_dt.date()).days
        if delta_days % interval != 0:
            return False
        if max_count is not None and (delta_days // interval) >= max_count:
            return False
        return True

    # WEEKLY
    ical_days = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
    byday_raw = parts.get("BYDAY")
    if byday_raw:
        allowed_wd = [ical_days[d] for d in byday_raw.split(",") if d in ical_days]
    else:
        allowed_wd = [start_dt.weekday()]
    if target_date.weekday() not in allowed_wd:
        return False

    start_week_mon = start_dt.date() - timedelta(days=start_dt.weekday())
    target_week_mon = target_date - timedelta(days=target_date.weekday())
    week_diff = (target_week_mon - start_week_mon).days // 7
    if week_diff < 0 or week_diff % interval != 0:
        return False

    if max_count is not None:
        # 估算到 target_date 为止的发生次数（含 start_dt 当天起）
        occ = 0
        for w in range(0, week_diff + 1, interval):
            wk_mon = start_week_mon + timedelta(days=w * 7)
            for wd in sorted(set(allowed_wd)):
                cand = wk_mon + timedelta(days=wd)
                if cand < start_dt.date() or cand > target_date:
                    continue
                occ += 1
        if occ > max_count:
            return False
    return True


def parse_ics_today(ics_text, target_date=None):
    """
    从 ICS 文本中解析目标日期（Asia/Shanghai，默认今天）的日程，
    按开始时间排序返回 [{"time", "title", "location", "prep", "note"}, ...]。
    """
    if target_date is None:
        target_date = datetime.now(TZ).date()

    day_start = datetime(target_date.year, target_date.month, target_date.day, 0, 0, tzinfo=TZ)
    day_end = day_start + timedelta(days=1)

    events = []
    cur = None
    in_alarm = False
    for line in _unfold_ics_lines(ics_text):
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            cur = {"exdates": set()}
            in_alarm = False
            continue
        if upper == "END:VEVENT":
            if cur is not None:
                events.append(cur)
            cur = None
            in_alarm = False
            continue
        if cur is None:
            continue
        if upper == "BEGIN:VALARM":
            in_alarm = True
            continue
        if upper == "END:VALARM":
            in_alarm = False
            continue
        if in_alarm or ":" not in line:
            continue

        key_part, val = line.split(":", 1)
        seg = key_part.split(";")
        prop = seg[0].upper()
        params = {}
        for p in seg[1:]:
            if "=" in p:
                pk, pv = p.split("=", 1)
                params[pk.upper()] = pv

        if prop == "DTSTART":
            cur["dtstart_raw"] = (val, params)
        elif prop == "DTEND":
            cur["dtend_raw"] = (val, params)
        elif prop == "DURATION":
            cur["duration"] = val
        elif prop == "SUMMARY":
            cur["summary"] = _unescape_ics_text(val)
        elif prop == "LOCATION":
            cur["location"] = _unescape_ics_text(val)
        elif prop == "RRULE":
            cur["rrule"] = val.strip()
        elif prop == "STATUS":
            cur["status"] = val.strip().upper()
        elif prop == "EXDATE":
            for item in val.split(","):
                ex_dt, _ = _parse_ics_dt(item, params)
                if ex_dt:
                    cur["exdates"].add(ex_dt.date())

    items = []
    for ev in events:
        if ev.get("status") == "CANCELLED":
            continue
        title = ev.get("summary", "").strip()
        if not title or "dtstart_raw" not in ev:
            continue
        start_dt, is_all_day = _parse_ics_dt(*ev["dtstart_raw"])
        if start_dt is None:
            continue

        end_dt = None
        if "dtend_raw" in ev:
            end_dt, _ = _parse_ics_dt(*ev["dtend_raw"])
        elif "duration" in ev:
            dur = _parse_ics_duration(ev["duration"])
            if dur is not None:
                end_dt = start_dt + dur
        if end_dt is None:
            end_dt = start_dt + (timedelta(days=1) if is_all_day else timedelta(hours=1))

        # 判断事件是否落在 target_date
        matched_start = None
        if "rrule" in ev:
            if _rrule_matches_today(ev["rrule"], start_dt, target_date, ev["exdates"]):
                duration = end_dt - start_dt
                matched_start = datetime(
                    target_date.year, target_date.month, target_date.day,
                    start_dt.hour, start_dt.minute, start_dt.second, tzinfo=TZ,
                )
                matched_end = matched_start + duration
            else:
                continue
        else:
            # 非重复事件：区间 [start_dt, end_dt) 与 [day_start, day_end) 有交集
            if end_dt <= start_dt:
                # 零时长瞬时事件
                if start_dt.date() != target_date:
                    continue
            elif not (start_dt < day_end and end_dt > day_start):
                continue
            matched_start = start_dt
            matched_end = end_dt

        if is_all_day:
            sort_key = (0, 0, 0)
            time_str = "全天"
        else:
            if matched_start < day_start:
                sort_key = (1, 0, 0)
                time_str = "00:00"
            else:
                sort_key = (1, matched_start.hour, matched_start.minute)
                time_str = matched_start.strftime("%H:%M")

        items.append((sort_key, {
            "time": time_str,
            "title": title,
            "location": ev.get("location", ""),
            "prep": "",
            "note": "",
        }))

    items.sort(key=lambda x: x[0])
    return [x[1] for x in items]


def fetch_schedule():
    ics_url = os.environ.get("GCAL_ICS_URL", "").strip()
    if ics_url:
        ics_text = http_get(ics_url, timeout=20)
        if ics_text and "BEGIN:VCALENDAR" in ics_text:
            try:
                return parse_ics_today(ics_text)
            except Exception as e:
                print(f"[warn] ICS 解析失败，回退 schedule.json: {e}", file=sys.stderr)
        else:
            print("[warn] GCAL_ICS_URL 拉取失败或内容无效，回退 schedule.json", file=sys.stderr)
    return _fetch_schedule_from_json()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main():
    now = datetime.now(TZ)
    data = {
        "schema_version": 1,
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "date_label": f"{now.year}年{now.month}月{now.day}日",
        "weekday": WEEKDAYS_CN[now.weekday()],
        "weather": fetch_weather(),
        "stocks": fetch_stocks(),
        "news": fetch_news(),
        "history": fetch_history(),
        "todos": fetch_todos(),
        "schedule": fetch_schedule(),
    }
    out = json.dumps(data, ensure_ascii=False, indent=2)

    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as f:
            f.write(out + "\n")
        print(f"[ok] 已写入 {sys.argv[1]}", file=sys.stderr)
    else:
        print(out)


if __name__ == "__main__":
    main()
