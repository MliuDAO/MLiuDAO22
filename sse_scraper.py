"""
沪深300 ETF 实时监控面板
数据源：新浪财经实时行情接口
运行：streamlit run sse_scraper.py
"""
import pandas as pd
import requests
import streamlit as st

# ---------------- 配置 ----------------
DEFAULT_ETF_CODES = [
    "510320", "510380", "510370", "510360",
    "510350", "510330", "510310", "510300",
]

SINA_API = "https://hq.sinajs.cn/list="
HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
}
CACHE_TTL = 30  # 秒：避免频繁请求被接口限流


def to_symbol(code: str) -> str:
    """6 位 ETF 代码补全为新浪格式：51 开头沪市(sh)，其余深市(sz)。"""
    code = code.strip()
    if not code.isdigit() or len(code) != 6:
        raise ValueError(f"无效的 ETF 代码：{code}")
    return ("sh" if code.startswith("51") else "sz") + code


def safe_float(value: str, default: float = 0.0) -> float:
    """接口偶尔返回空串，转 float 前做保护。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def fetch_quotes(codes: tuple) -> pd.DataFrame | None:
    """抓取行情并返回规范化 DataFrame；失败返回 None。"""
    symbols = [to_symbol(c) for c in codes]
    url = SINA_API + ",".join(symbols)

    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.encoding = "gbk"  # 新浪接口返回 GBK 编码
        resp.raise_for_status()
    except requests.RequestException as exc:
        st.error(f"请求行情接口失败：{exc}")
        return None

    rows = []
    for line in resp.text.split(";"):
        if '="' not in line:
            continue
        head, payload = line.split('="', 1)
        code = head.rsplit("_", 1)[-1].upper()
        fields = payload.rstrip('";\n ').split(",")

        # 关键修复：接口字段可能不足 32 个，必须先校验再取索引，否则原代码会崩溃
        if len(fields) < 32:
            continue

        prev_close = safe_float(fields[2])
        current = safe_float(fields[3])
        change_pct = (current - prev_close) / prev_close * 100 if prev_close else 0.0

        rows.append({
            "代码": code,
            "名称": fields[0],
            "当前价": round(current, 3),
            "涨跌幅(%)": round(change_pct, 2),
            "今开": round(safe_float(fields[1]), 3),
            "昨收": round(prev_close, 3),
            "最高": round(safe_float(fields[4]), 3),
            "最低": round(safe_float(fields[5]), 3),
            "更新时间": f"{fields[30]} {fields[31]}",
        })

    if not rows:
        st.warning("接口已响应，但未解析出有效数据，请稍后重试。")
        return None

    return pd.DataFrame(rows)


def highlight_change(col):
    """中国市场习惯：涨红跌绿。"""
    if col.name == "涨跌幅(%)":
        return [
            "color: #c0392b; font-weight: 600" if v > 0
            else "color: #27ae60; font-weight: 600" if v < 0
            else ""
            for v in col
        ]
    return [""] * len(col)


def render_quotes(codes: tuple) -> None:
    """渲染行情表格与概览指标。"""
    df = fetch_quotes(codes)
    if df is None or df.empty:
        st.info("点击左侧「立即刷新数据」重试，或检查网络连接。")
        return

    up = int((df["涨跌幅(%)"] > 0).sum())
    down = int((df["涨跌幅(%)"] < 0).sum())
    flat = len(df) - up - down

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("监控数量", f"{len(df)} 只")
    c2.metric("上涨", f"{up} 只")
    c3.metric("下跌", f"{down} 只")
    c4.metric("平盘", f"{flat} 只")

    st.caption(f"数据更新时间：{df['更新时间'].iloc[0]}")
    st.dataframe(
        df.style.apply(highlight_change, axis=0),
        use_container_width=True,
        hide_index=True,
    )


@st.fragment(run_every="30s")
def render_live(codes: tuple) -> None:
    """自动刷新模式：每 30 秒重跑本片段。"""
    render_quotes(codes)


# ---------------- 界面 ----------------
st.set_page_config(page_title="沪深300 ETF 实时监控", page_icon="📈", layout="wide")
st.title("📈 沪深300 ETF 实时监控")

with st.sidebar:
    st.header("监控设置")
    raw = st.text_input(
        "ETF 代码（英文逗号分隔）",
        value=", ".join(DEFAULT_ETF_CODES),
        help="51 开头按沪市处理，其余按深市处理",
    )
    codes = tuple(c.strip() for c in raw.split(",") if c.strip())
    auto_refresh = st.toggle("每 30 秒自动刷新", value=False)
    if st.button("立即刷新数据"):
        st.cache_data.clear()

if not codes:
    st.warning("请至少填写一个 ETF 代码。")
    st.stop()

if auto_refresh:
    render_live(codes)
else:
    render_quotes(codes)
