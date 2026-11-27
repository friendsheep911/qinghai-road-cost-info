"""Discover official notices and refresh the local catalog when requested."""
import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

HOST = "https://jtyst.qinghai.gov.cn"
SOURCE = HOST + "/jtyst/zwgk/zfxxgkml/xmjs/jsss/index.html"
SEARCH = HOST + "/search/pcRender?" + urlencode({
    "sr": "score desc",
    "pageId": "e1bc7434531746748cf996e712884aae",
    "ext": "siteId:3417b4dd6a7942b3b345a425a71a29f6",
    "pNo": 1,
    "q": "公路工程造价管理信息",
})
CATALOG = Path(__file__).with_name("catalog.js")
PREFIX = "window.roadCostCatalog = "
NOTICE = re.compile(r"/jtyst/(\d{4})-(\d{2})/(\d{2})/article_\d+\.html")
TITLE = re.compile(r"青海(?:省)?公路工程造价管理信息.*?第\s*(\d+)\s*期")
PDF = re.compile(r"/jtyst/[^?#]*\.pdf", re.I)


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.current = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = (dict(attrs), [])

    def handle_data(self, data):
        if self.current:
            self.current[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            attrs, parts = self.current
            self.links.append((attrs.get("href", ""), "".join(parts).strip()))
            self.current = None


def official_url(base, href, pattern):
    url = urljoin(base, href)
    parsed = urlparse(url)
    if parsed.scheme == "https" and parsed.netloc == urlparse(HOST).netloc and pattern.fullmatch(parsed.path):
        return parsed._replace(query="", fragment="").geturl()
    return None


def fetch(url):
    for attempt in range(2):
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(request, timeout=12) as response:
                if urlparse(response.geturl()).netloc != urlparse(HOST).netloc:
                    raise ValueError("官网请求跳转到其他域名")
                content = response.read(32 * 1024 * 1024 + 1)
                if len(content) > 32 * 1024 * 1024:
                    raise ValueError("响应超过 32 MiB")
                return content
        except OSError:
            if attempt:
                raise
            time.sleep(1)


def fetch_pdf(url):
    content = fetch(url)
    if not content.startswith(b"%PDF-"):
        raise ValueError("附件响应不是 PDF")
    return content


def discover_source(source):
    issues = {}
    for href, title in Links(fetch(source).decode("utf-8-sig")).links:
        title = "".join(title.split())
        match = TITLE.search(title)
        article = official_url(source, href, NOTICE)
        if not (match and article):
            continue
        date = NOTICE.fullmatch(urlparse(article).path)
        year = re.search(r"(\d{4})年", title)
        total = re.search(r"总第(\d+)期", title)
        issues[article] = {
            "title": title, "year": int(year[1]) if year else None,
            "number": int(match[1]), "total": int(total[1]) if total else None,
            "months": None, "signed": None, "posted": "-".join(date.groups()),
            "article": article, "pdf": None,
        }
    if not issues:
        raise ValueError("未匹配到期刊，请检查页面版式")
    return issues


def discover():
    issues = {}
    for name, source in (("发布栏目", SOURCE), ("站内搜索", SEARCH)):
        try:
            found = discover_source(source)
        except (OSError, ValueError) as exc:
            print(f"{name}检查失败：{exc}", file=sys.stderr)
        else:
            issues.update(found)
            print(f"{name}匹配 {len(found)} 条。")
    if not issues:
        raise RuntimeError("两个官网入口均未获得有效目录，保留当前版本")
    return issues


def refresh_issue(candidate, previous, hashes):
    issue = {**candidate, **previous}
    issue["title"] = candidate["title"]
    for key in ("year", "total"):
        if candidate[key] is not None:
            issue[key] = candidate[key]
    try:
        article = candidate["article"]
        links = Links(fetch(article).decode("utf-8")).links
        pdfs = list(dict.fromkeys(
            url for href, _ in links if (url := official_url(article, href, PDF))
        ))
        if len(pdfs) == 1:
            if issue["pdf"] != pdfs[0]:
                issue.pop("sha256", None)
            issue["pdf"] = pdfs[0]
        else:
            return issue, f"公告中找到 {len(pdfs)} 个 PDF 直链，附件待核验"
        if hashes:
            issue["sha256"] = hashlib.sha256(fetch_pdf(issue["pdf"])).hexdigest()
    except (OSError, ValueError) as exc:
        return issue, str(exc)
    return issue, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="更新目录文件")
    parser.add_argument("--hash", action="store_true", help="比对当前栏目内 PDF 的 SHA-256")
    args = parser.parse_args()
    old = json.loads(CATALOG.read_text(encoding="utf-8").removeprefix(PREFIX).strip().removesuffix(";"))
    issues = {issue["article"]: issue for issue in old["issues"]}
    candidates = discover()
    changes = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {url: pool.submit(refresh_issue, entry, issues.get(url, {}), args.hash)
                for url, entry in candidates.items()}
        for url, job in jobs.items():
            updated, warning = job.result()
            if warning:
                print(f"待核验 {updated['title']}：{warning}", file=sys.stderr)
            previous = issues.get(url)
            if previous != updated:
                print(f"{'新期' if previous is None else '变更'} {updated['title']} {url}")
                changes += 1
            issues[url] = updated
    print(f"官网去重后匹配 {len(candidates)} 条，目录累计 {len(issues)} 条，变更 {changes} 条。")
    if args.write and changes:
        ordered = sorted(issues.values(), key=lambda item: (item["posted"], item["number"]), reverse=True)
        content = PREFIX + json.dumps({"issues": ordered}, ensure_ascii=False, indent=2) + ";\n"
        temporary = CATALOG.with_suffix(".js.tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(CATALOG)


if __name__ == "__main__":
    main()
