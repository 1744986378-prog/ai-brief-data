import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
import math
import os
import pathlib
import re
import sys
import time
import traceback
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
UTC = dt.timezone.utc
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

INTL_RSS = [
    ("OpenAI 官方博客", "https://openai.com/news/rss.xml", 3.2),
    ("Google DeepMind", "https://deepmind.google/blog/rss.xml", 3.2),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/", 2.2),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/", 2.4),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", 2.2),
    ("MIT Tech Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed", 2.3),
]
CN_RSS = [
    ("量子位", "https://www.qbitai.com/feed", 2.7, True),
    ("钛媒体", "https://www.tmtpost.com/rss.xml", 1.9, True),
    ("开源中国", "https://www.oschina.net/news/rss", 1.9, True),
    ("InfoQ 中文", "https://www.infoq.cn/feed", 1.8, True),
]
INTL_HN = ["OpenAI", "Anthropic", "Gemini", "Claude", "LLM", "AI agent", "reasoning model"]
CN_HN = ["DeepSeek", "Qwen", "GLM", "Kimi", "Moonshot", "MiniMax"]

AI_FILTER_RE = re.compile(
    r"(?<![A-Za-z0-9])(AI|LLM|LLMs|GPT|Claude|Gemini|DeepSeek|Qwen|OpenAI|Anthropic|Agent|Agents|Agentic|Copilot|Sora|Llama|Mistral|Grok|ChatGPT|Hugging\s?Face|RAG)(?![A-Za-z0-9])"
    r"|人工智能|大模型|通义|千问|豆包|文心|智谱|月之暗面|Kimi|MiniMax|阶跃星辰|智能体|多模态|具身|机器人|机器学习|深度学习|神经网络|算力|推理模型|模型训练|微调|大语言模型", re.I)
CN_LAB_RE = re.compile(r"deepseek|qwen|glm-\d|zhipu|moonshot|\bkimi\b|minimax|ernie|文心|通义|千问|豆包|doubao|智谱|月之暗面|阶跃|百川|混元|hunyuan|字节跳动|国产(?:大模型|模型|ai)", re.I)
FLUFF_RE = re.compile(r"coupon|discount code|deals?\b|gift guide|holiday gift|black friday|cyber monday|prime day|电视|海信|手机壳|优惠券|促销|预售|汽车导购", re.I)
STOPWORDS = {"the","a","an","to","of","in","for","on","and","with","how","why","is","are","by","from","as","at","it","its","that","this","be","or","can","will","has","have"}

TOPICS = [
    ("开源生态", re.compile(r"open[- ]source|open[- ]weight|weights released|open weights|hugging ?face|github\.com|开源|开放权重|本地部署|私有化部署", re.I),
     "开放权重或开源方案能降低私有化部署门槛与长期推理成本，也为数据敏感团队提供了不绑定单一闭源 API 的可控路线。"),
    ("算力成本", re.compile(r"\bprice\b|\bpricing\b|\bcost\b|cheaper|inference cost|\bgpus?\b|chip\b|hbm|\btpu\b|datacenter|data center|降价|价格|推理成本|芯片|算力|数据中心", re.I),
     "算力供给与 Token 定价直接决定 AI 应用的经济账；价格或硬件效率变化会改变推理成本结构、毛利空间与规模化部署节奏。"),
    ("模型发布", re.compile(r"\bgpt[- ]?\d|\bclaude\b|\bgemini\b|deepseek[- ]?\w*|qwen\s?\d*|glm-\d|llama\s?\d|mistral|grok\s?\d|\bkimi\b|minimax|ernie|nemotron|new model|model release|releases? (?:its |a |new )?model|推出.{0,8}模型|发布.{0,8}模型|新模型|旗舰模型|模型.{0,6}(?:上线|开源|发布)", re.I),
     "直接影响可用模型的能力上限与选型格局；如果你在使用 API 或自部署模型，值得对照基准与实测看是否需要调整模型组合。"),
    ("智能体", re.compile(r"\bagent(s|ic)?\b|reasoning model|tool[- ]use|coding assistant|vibe cod|智能体|自主推理|工具调用|编程助手", re.I),
     "行业重心正从“对话问答”转向“自主执行多步任务”；这类进展决定代码开发和自动化工作流能否稳定接管真实业务环节。"),
    ("多模态", re.compile(r"\bvideo\b|image generation|multimodal|\bsora\b|\brobots?\b|robotics|embodied|多模态|视频生成|图像生成|具身|机器人", re.I),
     "文本之外的多模态与具身能力决定 AI 能否进入内容生产、工业和物理世界场景，是观察下一波应用形态的关键信号。"),
    ("安全治理", re.compile(r"\bsafety\b|regulation|regulatory|policy|\bbill\b|copyright|lawsuit|\bsue[ds]?\b|antitrust|安全|监管|法案|版权|诉讼|对齐|护栏", re.I),
     "安全规范与监管动向会影响模型上线门槛、合规边界与企业采购标准，提前跟踪可减少业务落地的政策与法律不确定性。"),
    ("商业动态", re.compile(r"funding|valuation|\bbillion\b|\bmillion\b|\braise[ds]?\b|revenue|acquir|ipo\b|融资|估值|收购|营收|上市|投资|年化收入", re.I),
     "资本与商业化数据反映头部厂商的资源集中度与变现压力，往往会提前透露产品定价、算力扩张和生态整合的方向。"),
]
DEFAULT_TOPIC = ("前沿进展", "属于 AI 技术或产品演进的一线信号，建议结合下方原文来源判断它对现有技术栈、工具链或竞品格局的实际影响。")


def fetch_bytes(url, timeout=14, max_bytes=4_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(max_bytes)


def clean_html_text(raw):
    if not raw:
        return ""
    s = str(raw).strip()
    if s.startswith("<![CDATA[") and s.endswith("]]>"):
        s = s[9:-3]
    s = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"The post .{0,120} appeared first on .+$", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def shorten(text, limit=300):
    text = clean_html_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    matches = list(re.finditer(r"[。.!?！?]\s", cut))
    if matches and matches[-1].end() >= 110:
        return cut[: matches[-1].end()].strip()
    last_space = cut.rfind(" ")
    if last_space >= 140:
        cut = cut[:last_space]
    return cut.rstrip(" ,;:，、；：") + "…"


def parse_date(s):
    if not s:
        return None
    s = str(s).strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d:
            return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception:
        pass
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception:
        return None


def is_valid_url(u):
    return isinstance(u, str) and u.startswith(("http://", "https://"))


def extract_feed_items(raw):
    txt = raw.decode("utf-8", "ignore")
    txt = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", txt)
    txt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", txt)
    out = []
    try:
        root = ET.fromstring(txt)
        nodes = root.findall(".//item") or root.findall("{http://www.w3.org/2005/Atom}entry")
        for it in nodes:
            d = {}
            for ch in it:
                tag = ch.tag.split("}")[-1]
                if tag == "link":
                    val = (ch.text or "").strip() or ch.attrib.get("href", "")
                    if val and ("href" not in d or ch.attrib.get("rel", "alternate") == "alternate"):
                        d["link"] = val
                elif tag in ("description", "summary") and "description" not in d:
                    d["description"] = ch.text or ""
                elif tag == "content" and "description" not in d:
                    d["description"] = ch.text or ""
                elif tag == "title" and "title" not in d:
                    d["title"] = ch.text or ""
                elif tag in ("pubDate", "published", "updated") and "date" not in d:
                    d["date"] = ch.text or ""
            out.append(d)
        if out:
            return out
    except Exception:
        pass
    blocks = re.findall(r"<item\b[^>]*>(.*?)</item>", txt, re.S | re.I)
    for blk in blocks:
        d = {}
        for tag, key in (("title", "title"), ("description", "description"), ("pubDate", "date"), ("link", "link")):
            m = re.search(r"<" + tag + r"\b[^>]*>(.*?)</" + tag + r">", blk, re.S | re.I)
            if m and key not in d:
                v = m.group(1).strip()
                if v.startswith("<![CDATA[") and v.endswith("]]>"):
                    v = v[9:-3]
                d[key] = html.unescape(v)
        out.append(d)
    return out


def fetch_rss_source(cfg, region, now_utc, hours_window):
    name, url, weight = cfg[:3]
    need_filter = cfg[3] if len(cfg) > 3 else False
    try:
        entries = extract_feed_items(fetch_bytes(url))
    except Exception:
        return []
    for relax in (hours_window, max(hours_window, 168)):
        batch = []
        for e in entries:
            title = clean_html_text(e.get("title", ""))
            link = clean_html_text(e.get("link", ""))
            if not title or not is_valid_url(link):
                continue
            if need_filter and not AI_FILTER_RE.search(title + " " + clean_html_text(e.get("description", ""))[:400]):
                continue
            if FLUFF_RE.search(title):
                continue
            published = parse_date(e.get("date", "")) or now_utc
            age_h = (now_utc - published).total_seconds() / 3600.0
            if age_h > relax or age_h < -12:
                continue
            batch.append({"region": region, "title": title, "summary": shorten(e.get("description", ""), 300),
                          "sourceName": name, "sourceUrl": link, "published": published, "weight": weight, "points": 0, "hnUrl": ""})
        if len(batch) >= 3 or relax >= 168:
            return batch
    return []


def fetch_hn_query(q, region, now_ts, hours_window):
    since = int(now_ts - max(hours_window, 96) * 3600)
    params = urllib.parse.urlencode({"query": q, "tags": "story", "numericFilters": f"created_at_i>{since},points>20", "hitsPerPage": 15})
    try:
        data = json.loads(fetch_bytes("https://hn.algolia.com/api/v1/search_by_date?" + params, timeout=12, max_bytes=2_000_000).decode("utf-8", "ignore"))
    except Exception:
        return []
    out = []
    for h in data.get("hits", []):
        title = clean_html_text(h.get("title", ""))
        if not title or re.match(r"^(ask hn|tell hn|poll):", title, re.I) or FLUFF_RE.search(title):
            continue
        if region == "cn":
            m_cn = CN_LAB_RE.search(title)
            m_us = re.search(r"openai|anthropic|google|gemini|claude|\bgpt|nvidia|meta|\bllama\b|microsoft|mistral", title, re.I)
            if not m_cn or (m_us and m_us.start() < m_cn.start()):
                continue
        obj_id = str(h.get("objectID", ""))
        hn_url = "https://news.ycombinator.com/item?id=" + obj_id
        ext_url = h.get("url") or hn_url
        if not is_valid_url(ext_url):
            continue
        published = parse_date(h.get("created_at", "")) or dt.datetime.fromtimestamp(now_ts, UTC)
        story_text = clean_html_text(h.get("story_text") or "")
        domain = urllib.parse.urlparse(ext_url).netloc.replace("www.", "")
        out.append({"region": region, "title": title, "summary": shorten(story_text, 280) if len(story_text) > 50 else "",
                    "sourceName": "Hacker News · " + domain, "sourceUrl": ext_url, "published": published, "weight": 1.9,
                    "points": int(h.get("points") or 0), "hnUrl": hn_url})
    return out


def enrich_summary(c):
    if len(c.get("summary", "")) >= 50:
        return c
    try:
        raw = fetch_bytes(c["sourceUrl"], timeout=8, max_bytes=450_000).decode("utf-8", "ignore")
        best = ""
        for tag in re.findall(r"(?is)<meta\b[^>]*>", raw):
            key_m = re.search(r"(?:property|name)\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            content_m = re.search(r'content\s*=\s*"([^"]+)"', tag, re.I | re.S) or re.search(r"content\s*=\s*'([^']+)'", tag, re.I | re.S)
            if key_m and content_m and key_m.group(1).lower() in ("og:description", "twitter:description", "description"):
                val = clean_html_text(html.unescape(content_m.group(1)))
                if len(val) > len(best):
                    best = val
        if best and len(best) >= 30:
            c["summary"] = shorten(best, 300)
    except Exception:
        pass
    return c


def tokenize_title(title):
    low = title.lower()
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9\-\.]{1,}", low) if w not in STOPWORDS]
    bigrams = []
    for seg in re.findall(r"[\u4e00-\u9fff]+", low):
        bigrams.extend(seg[i:i + 2] for i in range(len(seg) - 1)) if len(seg) > 1 else bigrams.append(seg)
    return set(words + bigrams)


def similar(a_t, b_t, a_s, b_s):
    if not a_t or not b_t:
        return False
    inter = len(a_t & b_t)
    union = len(a_t | b_t)
    j = inter / union if union else 0
    if j >= 0.42 or (inter >= 4 and j >= 0.3):
        return True
    na = re.sub(r"\W+", "", a_s.lower())
    nb = re.sub(r"\W+", "", b_s.lower())
    return bool(na and nb and (na in nb or nb in na))


def build_why(c, related_count):
    text = c["title"] + " " + c.get("summary", "")
    tag, base = DEFAULT_TOPIC[0], DEFAULT_TOPIC[1]
    for t_tag, pat, why in TOPICS:
        if pat.search(text):
            tag, base = t_tag, why
            break
    signals = []
    for p in (r"\$\s?\d+(?:\.\d+)?\s?(?:trillion|billion|million|B\b|M\b|亿|万亿|万)", r"\d+(?:\.\d+)?\s?%", r"\b\d{1,4}\s?(?:B|M)\s?(?:parameters?|参数|模型)?"):
        for m in re.findall(p, text, flags=re.I):
            s = m.strip()
            if s and s not in signals:
                signals.append(s)
    if signals:
        extra = "关键信号：" + "、".join(signals[:2]) + "，建议点开原文核对实测口径。"
    elif related_count >= 2:
        extra = f"共有 {related_count} 个来源交叉报道，说明这已是行业焦点而非单一渠道声音。"
    elif c["region"] == "cn" and CN_LAB_RE.search(text):
        extra = "国产模型/生态相关动向，直接关系到中文场景的可用选项与性价比对标。"
    else:
        extra = ""
    return tag, base + extra


def score_item(c, now_utc, related_count):
    s = c.get("weight", 2.0)
    age_h = max(0.0, (now_utc - c["published"]).total_seconds() / 3600.0)
    s += max(0.0, 2.2 - age_h / 36.0) + min(3.0, 0.9 * (related_count - 1))
    if c.get("points"):
        s += min(2.5, math.log10(max(c["points"], 1)) * 0.8)
    text = c["title"] + " " + c.get("summary", "")
    hits = sum(1 for kw in ("release", "launch", "open weight", "weights", "benchmark", "sota", "agent", "reasoning", "推理", "开源", "发布", "突破", "登顶") if re.search(re.escape(kw), text, re.I))
    s += min(2.0, hits * 0.35)
    if re.match(r"^show hn:", c["title"], re.I):
        s -= 0.4
    if "news.ycombinator.com/item" in c.get("sourceUrl", ""):
        s -= 4.0
    return s


def build_artifact(params):
    intl_count = max(2, min(10, int(params.get("intlCount", 5))))
    cn_count = max(1, min(8, int(params.get("cnCount", 3))))
    hours_window = max(24, min(168, int(params.get("hoursWindow", 72))))
    now_utc = dt.datetime.now(UTC)
    now_ts = time.time()
    all_raw, futs = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for cfg in INTL_RSS:
            futs.append(pool.submit(fetch_rss_source, cfg, "intl", now_utc, hours_window))
        for cfg in CN_RSS:
            futs.append(pool.submit(fetch_rss_source, cfg, "cn", now_utc, hours_window))
        for q in INTL_HN:
            futs.append(pool.submit(fetch_hn_query, q, "intl", now_ts, hours_window))
        for q in CN_HN:
            futs.append(pool.submit(fetch_hn_query, q, "cn", now_ts, hours_window))
        for f in futs:
            try:
                all_raw.extend(f.result(timeout=30))
            except Exception:
                pass

    us_re = re.compile(r"openai|anthropic|google|gemini|claude|\bgpt|nvidia|meta|\bllama\b|microsoft|mistral", re.I)
    for c in all_raw:
        if c["region"] == "intl":
            m_cn, m_us = CN_LAB_RE.search(c["title"]), us_re.search(c["title"])
            if m_cn and (not m_us or m_cn.start() < m_us.start()) and re.search(r"release|launch|weights|benchmark|open|price|模型|发布|开源", c["title"], re.I):
                c["region"] = "cn"

    clusters = []
    for c in all_raw:
        c["tokens"] = tokenize_title(c["title"])
        matched = None
        for cl in clusters:
            rep = cl["rep"]
            if rep["sourceUrl"].rstrip("/") == c["sourceUrl"].rstrip("/") or (rep["region"] == c["region"] and similar(rep["tokens"], c["tokens"], rep["title"], c["title"])):
                matched = cl
                break
        if matched is None:
            clusters.append({"rep": c, "members": [c]})
        else:
            matched["members"].append(c)
            q_new = (0 if "news.ycombinator.com/item" in c["sourceUrl"] else 2, min(len(c.get("summary", "")), 200), c.get("weight", 0))
            q_old = (0 if "news.ycombinator.com/item" in matched["rep"]["sourceUrl"] else 2, min(len(matched["rep"].get("summary", "")), 200), matched["rep"].get("weight", 0))
            if q_new > q_old:
                matched["rep"] = c

    for cl in clusters:
        rep = cl["rep"]
        related, seen_urls, seen_names, hn_n = [], {rep["sourceUrl"].rstrip("/")}, {rep["sourceName"]}, 0
        for m in cl["members"]:
            u = (m.get("hnUrl") or "").rstrip("/")
            if u and u not in seen_urls and hn_n < 2:
                seen_urls.add(u)
                hn_n += 1
                related.append({"name": f"HN 讨论（{m.get('points', 0)} 赞）", "url": m["hnUrl"]})
        for m in cl["members"]:
            mu = m["sourceUrl"].rstrip("/")
            if m["sourceName"] not in seen_names and mu not in seen_urls and is_valid_url(m["sourceUrl"]):
                seen_names.add(m["sourceName"])
                seen_urls.add(mu)
                related.append({"name": m["sourceName"], "url": m["sourceUrl"]})
        rep["relatedSources"] = related[:3]
        rep["topicTag"], rep["whyImportant"] = build_why(rep, len(cl["members"]))
        rep["score"] = score_item(rep, now_utc, len(cl["members"]))

    intl_pool = sorted([c["rep"] for c in clusters if c["rep"]["region"] == "intl"], key=lambda x: x["score"], reverse=True)
    cn_pool = sorted([c["rep"] for c in clusters if c["rep"]["region"] == "cn"], key=lambda x: x["score"], reverse=True)

    ex_urls = set(params.get("excludeUrls", set()))
    ex_titles = set(params.get("excludeTitles", set()))
    if ex_urls or ex_titles:
        def _keep(c):
            u = c["sourceUrl"].rstrip("/")
            t_norm = re.sub(r"\W+", "", c["title"].lower())
            return u not in ex_urls and t_norm not in ex_titles
        intl_pool = [c for c in intl_pool if _keep(c)]
        cn_pool = [c for c in cn_pool if _keep(c)]

    def pick_diverse(pool, target, hn_cap, src_cap=2):
        picked, src_cnt, hn_used = [], {}, 0
        for c in pool:
            is_hn = bool(c.get("hnUrl")) or c["sourceName"].startswith("Hacker News")
            base = "Hacker News" if is_hn else c["sourceName"]
            if (is_hn and hn_used >= hn_cap) or src_cnt.get(base, 0) >= src_cap:
                continue
            picked.append(c)
            src_cnt[base] = src_cnt.get(base, 0) + 1
            if is_hn:
                hn_used += 1
            if len(picked) >= target:
                break
        return picked

    ci, cc = pick_diverse(intl_pool, intl_count, 3), pick_diverse(cn_pool, cn_count, 2)
    deficit = (intl_count - len(ci)) + (cn_count - len(cc))
    if deficit > 0:
        ci.extend([x for x in intl_pool if x not in ci and x not in cc][:deficit])
    chosen = sorted(ci + cc, key=lambda x: x["score"], reverse=True)

    need = [c for c in chosen if len(c.get("summary", "")) < 50]
    if need:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(enrich_summary, need))

    items = []
    for c in chosen:
        summary = c.get("summary") or ""
        if len(summary) < 30 or re.sub(r"\W+", "", summary.lower()) == re.sub(r"\W+", "", c["title"].lower()):
            summary = f"聚焦「{c['topicTag']}」方向的最新动态，来自 {c['sourceName']} 一线发布；详细参数与实测可点开原文链接查看。"
        items.append({"region": c["region"], "title": c["title"], "summary": summary, "whyImportant": c["whyImportant"],
                      "topicTag": c["topicTag"], "sourceName": c["sourceName"], "sourceUrl": c["sourceUrl"], "relatedSources": c.get("relatedSources", [])})
    return {"date": now_utc.astimezone(TZ).strftime("%Y-%m-%d"), "items": items,
            "stats": {"intlCount": sum(1 for i in items if i["region"] == "intl"), "cnCount": sum(1 for i in items if i["region"] == "cn"), "sourcesScanned": 23, "candidatesFound": len(all_raw)}}


def extract_article_text(url):
    try:
        raw = fetch_bytes(url, timeout=10, max_bytes=2_500_000).decode("utf-8", "ignore")
        # 优先读结构化数据 articleBody（新闻站最完整的正文）
        for m in re.finditer(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>", raw):
            try:
                ld = json.loads(m.group(1).strip())
                items = ld if isinstance(ld, list) else [ld]
                for it in items:
                    if isinstance(it, dict):
                        body = it.get("articleBody") or (it.get("@graph") and next((g.get("articleBody") for g in it["@graph"] if isinstance(g, dict) and g.get("articleBody")), None))
                        if body and len(body) > 400:
                            return clean_html_text(body)[:3800]
            except Exception:
                pass
        # 无 articleBody 时抓正文段落与列表项
        raw2 = re.sub(r"(?is)<(script|style|nav|footer|header|aside|noscript)\b.*?>.*?</\1>", " ", raw)
        parts = re.findall(r"(?is)<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", raw2)
        clean, seen, total = [], set(), 0
        for p in parts:
            t = clean_html_text(p)
            if len(t) >= 45 and t not in seen and not re.match(r"^(登录|注册|首页|下一页|上一页|目录)", t):
                seen.add(t)
                clean.append(t)
                total += len(t)
                if total > 3400:
                    break
        out = "\n".join(clean)
        return out[:3800] if len(out) >= 180 else ""
    except Exception:
        return ""


def call_llm_batch(base_url, api_key, model, batch, region_label):
    payload_items = []
    for it in batch:
        body_text = it.get("fullText") or it.get("summary") or it["title"]
        payload_items.append({"originalTitle": it["title"], "source": it["sourceName"], "articleText": body_text[:3200]})
    sys_prompt = (
        "你是一位资深中文科技编辑，写给懂技术的读者看。下面是你已经读完原文的新闻素材，请用你自己的话、像给人讲故事一样重新讲清楚。"
        "硬性要求：1) 所有字段一律用自然中文撰写（专业名词和型号如 GPT-6.3、JSON、API 可保留英文，国内新闻严禁整段英文）；"
        "2) 严禁套用模板句式，每条开头和表达风格都要有变化；3) 必须写出原文里的具体数字、机制或细节，不能只复述标题；"
        "4) 只能陈述 articleText 中明确写到的事实，绝对禁止猜测参数、功能开关或价格；若 articleText 只是 FAQ 标题或导航目录而信息不足，summary 和 detail 如实说明原文公开信息有限，只写确定的内容（例如 FAQ 问句不代表答案）。5) 严格返回 JSON 数组，顺序和输入一致，不要任何多余文字或代码围栏。每条字段为："
        "title（有信息量的中文新闻标题，20-32字）、topicTag（2-5字标签）、summary（速览摘要：1-2句大白话讲清核心事实，50-90字，单独看就能明白）、"
        "detail（详细讲述：2段文字用\n\n分隔，共200-350字，讲清来龙去脉和关键细节数据）、whyImportant（为什么重要：2-3句针对开发者或行业的具体判断，80-160字，禁用通用套话）。"
    )
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"以下是{region_label}候选新闻，请逐条精读改写：\n" + json.dumps(payload_items, ensure_ascii=False)}
        ],
        "temperature": 0.6
    }
    url = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={
        "Content-Type": "application/json; charset=utf-8", "Authorization": "Bearer " + api_key, "User-Agent": UA
    })
    with urllib.request.urlopen(req, timeout=150) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    u = data.get("usage") or {}
    usage_rec = {"prompt": int(u.get("prompt_tokens") or 0), "completion": int(u.get("completion_tokens") or 0), "total": int(u.get("total_tokens") or 0), "cacheHit": int(u.get("prompt_cache_hit_tokens") or 0), "cacheMiss": int(u.get("prompt_cache_miss_tokens") or 0)}
    txt = data["choices"][0]["message"]["content"].strip()
    lb = txt.find("[")
    rb = txt.rfind("]")
    if lb >= 0 and rb > lb:
        txt = txt[lb:rb + 1]
    arr = json.loads(txt, strict=False)
    out = []
    for idx, c in enumerate(batch):
        j = arr[idx] if idx < len(arr) and isinstance(arr[idx], dict) else {}
        published = c.get("publishedAt", "")
        out.append({
            "id": hashlib.md5((c["sourceUrl"] + c["title"]).encode("utf-8")).hexdigest()[:12],
            "region": c["region"],
            "title": j.get("title") or c["title"],
            "originalTitle": c["title"] if c["title"] != j.get("title") else "",
            "topicTag": j.get("topicTag") or c.get("topicTag", "前沿"),
            "summary": j.get("summary") or c.get("summary") or c["title"],
            "detail": j.get("detail") or c.get("summary") or c["title"],
            "whyImportant": j.get("whyImportant") or c.get("whyImportant", ""),
            "sourceName": c["sourceName"],
            "sourceUrl": c["sourceUrl"],
            "publishedAt": published,
            "relatedSources": c.get("relatedSources", [])[:2]
        })
    return out, usage_rec


def get_balance_cny(api_key):
    try:
        req = urllib.request.Request("https://api.deepseek.com/user/balance", headers={"Authorization": "Bearer " + api_key, "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            j = json.loads(r.read().decode("utf-8"))
            arr = j.get("balance_infos") or []
            for b in arr:
                if b.get("currency") == "CNY":
                    return float(b.get("total_balance"))
            return float(arr[0]["total_balance"]) if arr else None
    except Exception as e:
        print("balance query failed:", e, flush=True)
        return None


def llm_deep_read(artifact, llm_cfg):
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        return None, "rss"
    base_url = llm_cfg.get("llmBaseUrl", "https://api.moonshot.cn/v1")
    model = llm_cfg.get("llmModel", "moonshot-v1-8k")
    chosen = artifact["items"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        texts = list(pool.map(lambda c: extract_article_text(c["sourceUrl"]), chosen))
    for c, t in zip(chosen, texts):
        c["fullText"] = t
    # 重建 published 字段（build_artifact 的 items 已转成 publishedAt 字符串，这里兼容处理）
    for c in chosen:
        if "published" not in c:
            c["published"] = now_utc_or_none()
    intl = [c for c in chosen if c["region"] == "intl"]
    cn = [c for c in chosen if c["region"] == "cn"]
    result = []
    if intl:
        result.extend(call_llm_batch(base_url, api_key, model, intl, "国外前沿"))
    if cn:
        result.extend(call_llm_batch(base_url, api_key, model, cn, "国内进展"))
    return result, "llm"


def now_utc_or_none():
    return None


def write_schedule_file(data_dir, now, anchor_str, interval, today_ready, intl_c, cn_c):
    import datetime as _dt
    today_d = now.date()
    anchor_d = _dt.date.fromisoformat(anchor_str)
    r = (today_d - anchor_d).days % interval
    next_upcoming = today_d if r == 0 else (today_d + dt.timedelta(days=interval - r))
    next_after_today = today_d + dt.timedelta(days=(interval if r == 0 else interval - r))
    next_d = next_after_today if today_ready else next_upcoming
    data_dir.mkdir(parents=True, exist_ok=True)
    sched_doc = {
        "intervalDays": interval,
        "anchorDate": anchor_str,
        "updatedAt": now.strftime("%Y-%m-%d %H:%M"),
        "nextIssueDate": next_d.isoformat(),
        "itemsTarget": intl_c + cn_c
    }
    (data_dir / "schedule.json").write_text(json.dumps(sched_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return next_d.isoformat()


def collect_recent_excludes(data_dir):
    ex_urls, ex_titles = set(), set()
    arch = data_dir / "archive"
    if not arch.exists():
        return ex_urls, ex_titles
    files = sorted(arch.glob("*.json"), reverse=True)[:12]
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            for it in d.get("items", []):
                u = (it.get("sourceUrl") or "").rstrip("/")
                if u:
                    ex_urls.add(u)
                for t in (it.get("title"), it.get("originalTitle")):
                    if t:
                        norm = re.sub(r"\W+", "", t.lower())
                        if len(norm) >= 8:
                            ex_titles.add(norm)
        except Exception:
            pass
    return ex_urls, ex_titles


def main():
    import pathlib as _pl
    import datetime as _dt
    now = dt.datetime.now(TZ)
    date_str = now.strftime("%Y-%m-%d")
    generated_at = now.strftime("%Y-%m-%d %H:%M")
    cfg_p = _pl.Path("config.json")
    llm_cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    intl_c = int(llm_cfg.get("intlCount", 7))
    cn_c = int(llm_cfg.get("cnCount", 5))
    interval = max(1, int(llm_cfg.get("intervalDays", 3)))
    anchor_str = str(llm_cfg.get("anchorDate", "2026-12-25"))
    anchor_d = _dt.date.fromisoformat(anchor_str)
    today_d = now.date()
    is_issue_day = ((today_d - anchor_d).days % interval == 0)
    force = os.environ.get("FORCE_RUN", "").strip().lower() in ("true", "1", "yes")

    data_dir = _pl.Path("data")
    latest_p = data_dir / "latest.json"
    existing = json.loads(latest_p.read_text(encoding="utf-8")) if latest_p.exists() else {}
    today_ready = (existing.get("date") == date_str and existing.get("mode") == "llm")

    # Always refresh schedule.json (tiny file, zero LLM cost) so phone knows cadence & next date
    write_schedule_file(data_dir, now, anchor_str, interval, today_ready, intl_c, cn_c)

    if not force and not is_issue_day:
        next_d = write_schedule_file(data_dir, now, anchor_str, interval, today_ready, intl_c, cn_c)
        print(f"Skip (not an issue day): today={date_str}, anchor={anchor_str}, interval={interval}d, nextIssueDate={next_d}. Zero LLM calls.")
        return

    if not force and today_ready:
        next_d = write_schedule_file(data_dir, now, anchor_str, interval, True, intl_c, cn_c)
        print(f"Skip (duplicate guard): today's llm issue already generated at {existing.get('generatedAt')}, skipping backup run to save tokens. Next issue: {next_d}.")
        return

    ex_urls, ex_titles = collect_recent_excludes(data_dir)
    print(f"Building {intl_c + cn_c}-item 3-day issue; excluding {len(ex_urls)} previously reported URLs/titles...")

    artifact = build_artifact({"intlCount": intl_c, "cnCount": cn_c, "hoursWindow": int(llm_cfg.get("hoursWindow", 90)), "excludeUrls": ex_urls, "excludeTitles": ex_titles})
    mode = "rss"
    token_stats = None
    items_out = []
    try:
        api_key = os.environ.get("LLM_API_KEY", "").strip()
        if api_key:
            chosen = artifact["items"]
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                texts = list(pool.map(lambda c: extract_article_text(c["sourceUrl"]), chosen))
            for c, t in zip(chosen, texts):
                c["fullText"] = t
            intl = [c for c in chosen if c["region"] == "intl"]
            cn = [c for c in chosen if c["region"] == "cn"]
            base_url = llm_cfg.get("llmBaseUrl", "https://api.deepseek.com")
            model = llm_cfg.get("llmModel", "deepseek-flash")
            bal_before = get_balance_cny(api_key)
            items_out = []
            usage_sum = {"prompt": 0, "completion": 0, "total": 0, "cacheHit": 0, "cacheMiss": 0}
            if intl:
                o1, u1 = call_llm_batch(base_url, api_key, model, intl, "国外前沿")
                items_out.extend(o1)
                for k in usage_sum:
                    usage_sum[k] += u1.get(k, 0)
            if cn:
                o2, u2 = call_llm_batch(base_url, api_key, model, cn, "国内进展")
                items_out.extend(o2)
                for k in usage_sum:
                    usage_sum[k] += u2.get(k, 0)
            bal_after = get_balance_cny(api_key)
            now_h = now.hour
            is_peak = (now.weekday() < 5) and ((9 <= now_h < 12) or (14 <= now_h < 18))
            p_hit = 0.04 if is_peak else 0.02
            p_in = 2.0 if is_peak else 1.0
            p_out = 8.0 if is_peak else 4.0
            miss_t = usage_sum["cacheMiss"] if usage_sum["cacheHit"] or usage_sum["cacheMiss"] else usage_sum["prompt"]
            hit_t = usage_sum["cacheHit"]
            est_cost = (hit_t / 1e6) * p_hit + (miss_t / 1e6) * p_in + (usage_sum["completion"] / 1e6) * p_out
            actual_cost = round(bal_before - bal_after, 4) if (bal_before is not None and bal_after is not None) else None
            token_stats = {
                "model": model,
                "promptTokens": usage_sum["prompt"],
                "completionTokens": usage_sum["completion"],
                "totalTokens": usage_sum["total"] or (usage_sum["prompt"] + usage_sum["completion"]),
                "cacheHitTokens": hit_t,
                "costEstimateCny": round(est_cost, 4),
                "costActualCny": actual_cost,
                "balanceAfterCny": round(bal_after, 2) if bal_after is not None else None,
                "period": "高峰" if is_peak else "空闲"
            }
            mode = "llm"
    except Exception as e:
        print("LLM deep read failed, fallback to RSS:", e)
        items_out = []
        mode = "rss"

    if not items_out:
        for it in artifact["items"]:
            items_out.append({
                "id": hashlib.md5((it["sourceUrl"] + it["title"]).encode("utf-8")).hexdigest()[:12],
                "region": it["region"], "title": it["title"], "originalTitle": "",
                "topicTag": it["topicTag"], "summary": it["summary"], "detail": it["summary"],
                "whyImportant": it["whyImportant"], "sourceName": it["sourceName"],
                "sourceUrl": it["sourceUrl"], "publishedAt": it.get("publishedAt", ""), "relatedSources": it.get("relatedSources", [])[:2]
            })
    editor_note = "AI 精读版 · 3天一期 · 已读原文全文后撰写" if mode == "llm" else "基础简版"
    next_issue_after = write_schedule_file(data_dir, now, anchor_str, interval, mode == "llm", intl_c, cn_c)

    out_doc = {
        "date": date_str, "generatedAt": generated_at, "timezone": "UTC+8", "mode": mode, "editorNote": editor_note,
        "intervalDays": interval, "nextIssueDate": next_issue_after,
        "digest": ("本期关注：" + "；".join(it["title"].split("：")[0] for it in items_out[:3])) if mode == "llm" else "",
        "stats": {"intlCount": sum(1 for i in items_out if i["region"] == "intl"), "cnCount": sum(1 for i in items_out if i["region"] == "cn"), "sourcesScanned": 23, "candidatesFound": artifact["stats"]["candidatesFound"]},
        "items": items_out
    }
    if token_stats is not None:
        out_doc["tokenStats"] = token_stats
    payload = json.dumps(out_doc, ensure_ascii=False, indent=2)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "latest.json").write_text(payload, encoding="utf-8")
    (data_dir / "archive").mkdir(parents=True, exist_ok=True)
    (data_dir / "archive" / f"{date_str}.json").write_text(payload, encoding="utf-8")
    hist_file = data_dir / "history.json"
    hist = json.loads(hist_file.read_text(encoding="utf-8")) if hist_file.exists() else []
    hist = [h for h in hist if h.get("date") != date_str]
    hist.insert(0, {"date": date_str, "generatedAt": generated_at, "count": len(items_out), "stats": out_doc["stats"]})
    hist = hist[:60]
    hist_file.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Published mode={mode} items={len(items_out)} nextIssue={next_issue_after}")


if __name__ == "__main__":
    main()
