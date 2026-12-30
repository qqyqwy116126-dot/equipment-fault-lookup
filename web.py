"""设备故障速查表网页版：用标准库提供搜索、分类浏览和详情页面。"""

import argparse
import html
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import app

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8001
FOOTER = (
    "本工具仅供学习参考，实际检修请遵循设备厂家手册和现场安全规定。"
    "涉及电气、气动、液压和机械维修时，应由具备资质或经过授权的人员执行断电挂牌、验电、泄压和支撑负载等安全措施。"
)


def escape(value):
    return html.escape("" if value is None else str(value), quote=True)


def as_list(value):
    if isinstance(value, list):
        return value
    if value:
        return [value]
    return []


def lan_ip():
    """尽量获取可供同一局域网访问的本机地址。"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.3)
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return None


def layout(title, body):
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    :root {{
      --bg: #f3f5f8;
      --card: #ffffff;
      --text: #1f2933;
      --muted: #5c6b7a;
      --line: #d9e2ec;
      --accent: #0b6e4f;
      --accent-dark: #08543c;
      --warn-bg: #fff6e8;
      --warn-line: #e0a100;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "PingFang SC", "Noto Sans SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
    }}
    header, main, footer {{
      width: min(920px, calc(100% - 24px));
      margin: 0 auto;
    }}
    header {{
      padding: 20px 0 8px;
    }}
    header h1 {{
      margin: 0 0 6px;
      font-size: 1.5rem;
    }}
    header p, .muted {{ color: var(--muted); }}
    nav {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin: 12px 0 4px;
    }}
    nav a, .btn {{
      display: inline-block;
      padding: 8px 12px;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      text-decoration: none;
    }}
    nav a.secondary {{
      background: #e4e7eb;
      color: var(--text);
    }}
    form.search {{
      display: flex;
      gap: 8px;
      margin: 16px 0;
    }}
    form.search input[type="search"] {{
      flex: 1;
      min-width: 0;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      font-size: 1rem;
    }}
    form.search button {{
      padding: 12px 16px;
      border: 0;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      font-size: 1rem;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 16px;
      margin: 12px 0;
    }}
    .card h2, .card h3 {{ margin-top: 0; }}
    ul.plain, ol.plain {{ padding-left: 1.2rem; }}
    .cats {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
      gap: 10px;
    }}
    .cats a {{
      display: block;
      padding: 12px;
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      color: var(--text);
      text-decoration: none;
    }}
    .result a {{
      color: var(--accent-dark);
      font-weight: 600;
      text-decoration: none;
    }}
    .safety {{
      background: var(--warn-bg);
      border-left: 4px solid var(--warn-line);
      padding: 10px 12px;
    }}
    footer {{
      padding: 20px 0 32px;
      color: var(--muted);
      font-size: 0.92rem;
    }}
    @media (max-width: 640px) {{
      header h1 {{ font-size: 1.3rem; }}
      form.search {{ flex-direction: column; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>设备故障速查表</h1>
    <p>输入故障现象或关键词，查看可能原因、排查步骤和安全提醒。</p>
    <nav>
      <a href="/">首页</a>
      <a class="secondary" href="/#categories">按类别浏览</a>
    </nav>
  </header>
  <main>
    {body}
  </main>
  <footer>
    <p>{footer}</p>
  </footer>
</body>
</html>
""".format(title=escape(title), body=body, footer=escape(FOOTER))


def search_form(query=""):
    return """
    <form class="search" action="/search" method="get">
      <input type="search" name="q" value="{query}" placeholder="例如：马达不转、气缸不动作" maxlength="80">
      <button type="submit">搜索</button>
    </form>
    """.format(query=escape(query))


def category_cards(faults):
    grouped = app.categories(faults)
    items = []
    for name, indices in grouped.items():
        items.append(
            '<a href="/category?name={name}"><strong>{label}</strong><br><span class="muted">{count} 条</span></a>'.format(
                name=escape(quote(name, safe="")),
                label=escape(name),
                count=len(indices),
            )
        )
    return '<section id="categories"><h2>故障类别</h2><div class="cats">{}</div></section>'.format(
        "".join(items)
    )


def result_list(faults, results):
    rows = []
    for index, _fuzzy in results:
        entry = faults[index - 1]
        rows.append(
            '<li class="result"><a href="/fault?id={id}">[{id}] {title}</a> <span class="muted">（{category}）</span></li>'.format(
                id=index,
                title=escape(entry["故障现象"]),
                category=escape(entry["类别"]),
            )
        )
    return '<ol class="plain">{}</ol>'.format("".join(rows))


def render_home(faults):
    body = """
    <section class="card">
      <h2>搜索故障</h2>
      <p>已加载 {count} 条故障记录。可搜索故障现象、同义词或类别。</p>
      {form}
    </section>
    {cats}
    """.format(count=len(faults), form=search_form(), cats=category_cards(faults))
    return layout("设备故障速查表", body)


def render_search(faults, query):
    query = (query or "").strip()
    if not query or not app.normalize(query):
        body = """
        <section class="card">
          <h2>搜索故障</h2>
          <p>请输入包含文字或数字的关键词。</p>
          {form}
        </section>
        {cats}
        """.format(form=search_form(query), cats=category_cards(faults))
        return layout("搜索故障", body)

    results = app.search_faults(faults, query)
    if not results:
        body = """
        <section class="card">
          <h2>搜索结果</h2>
          {form}
          <p>没有找到与「{query}」相关的故障。</p>
          <p>可以换一个更短的词，例如「电机」「气缸」「漏油」，或按类别浏览。</p>
        </section>
        {cats}
        """.format(form=search_form(query), query=escape(query), cats=category_cards(faults))
        return layout("没有找到结果", body)

    heading = "「{}」共找到 {} 条结果（按匹配程度排序）".format(query, len(results))
    if results[0][1]:
        heading = "没有直接对应的结果，以下是与「{}」相近的故障".format(query)
    body = """
    <section class="card">
      <h2>搜索结果</h2>
      {form}
      <p>{heading}</p>
      {listing}
    </section>
    """.format(form=search_form(query), heading=escape(heading), listing=result_list(faults, results))
    return layout("搜索结果", body)


def render_category(faults, name):
    grouped = app.categories(faults)
    if name not in grouped:
        body = """
        <section class="card">
          <h2>未找到该类别</h2>
          <p>请从首页重新选择类别。</p>
        </section>
        {cats}
        """.format(cats=category_cards(faults))
        return layout("未找到该类别", body), 404

    indices = grouped[name]
    results = [(index, False) for index in indices]
    body = """
    <section class="card">
      <h2>{name}</h2>
      <p>共 {count} 条故障。</p>
      {listing}
    </section>
    """.format(name=escape(name), count=len(indices), listing=result_list(faults, results))
    return layout(name, body), 200


def render_detail(faults, index):
    if index is None or index < 1 or index > len(faults):
        body = """
        <section class="card">
          <h2>未找到该故障</h2>
          <p>请返回首页重新搜索或按类别浏览。</p>
          {form}
        </section>
        """.format(form=search_form())
        return layout("未找到该故障", body), 404

    entry = faults[index - 1]
    safety = "".join("<li>{}</li>".format(escape(item)) for item in as_list(entry["安全提醒"]))
    causes = "".join("<li>{}</li>".format(escape(item)) for item in entry["可能原因"])
    steps = "".join("<li>{}</li>".format(escape(item)) for item in entry["排查步骤"])
    tools = entry.get("常用工具") or []
    tools_html = ""
    if tools:
        tools_html = "<h3>常用工具</h3><p>{}</p>".format(escape("、".join(tools)))
    body = """
    <article class="card">
      <p class="muted">[{id}] {category}</p>
      <h2>{title}</h2>
      <p><strong>关键词：</strong>{keywords}</p>
      <div class="safety">
        <h3>安全提醒</h3>
        <ul class="plain">{safety}</ul>
      </div>
      <h3>可能原因（按常见程度排列）</h3>
      <ol class="plain">{causes}</ol>
      <h3>排查步骤</h3>
      <ol class="plain">{steps}</ol>
      {tools}
      <p><a href="/category?name={cat_q}">返回「{category}」类别</a></p>
    </article>
    """.format(
        id=index,
        category=escape(entry["类别"]),
        title=escape(entry["故障现象"]),
        keywords=escape("、".join(entry["关键词"])),
        safety=safety,
        causes=causes,
        steps=steps,
        tools=tools_html,
        cat_q=escape(quote(entry["类别"], safe="")),
    )
    return layout(entry["故障现象"], body), 200


def parse_id(raw):
    if raw is None:
        return None
    text = str(raw).strip()
    if text.isascii() and text.isdigit() and len(text) <= 6:
        return int(text)
    return None


def make_handler(faults):
    class FaultHandler(BaseHTTPRequestHandler):
        server_version = "FaultLookup/1.0"

        def log_message(self, format, *args):
            sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

        def send_html(self, content, status=200):
            data = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query, keep_blank_values=True)
            path = parsed.path.rstrip("/") or "/"

            if path == "/":
                self.send_html(render_home(faults))
                return
            if path == "/search":
                q = query.get("q", [""])[0]
                self.send_html(render_search(faults, q))
                return
            if path == "/category":
                name = query.get("name", [""])[0]
                content, status = render_category(faults, name)
                self.send_html(content, status)
                return
            if path == "/fault":
                index = parse_id(query.get("id", [None])[0])
                content, status = render_detail(faults, index)
                self.send_html(content, status)
                return

            body = """
            <section class="card">
              <h2>页面不存在</h2>
              <p>请返回首页继续查询。</p>
            </section>
            """
            self.send_html(layout("页面不存在", body), 404)

        def do_POST(self):
            self.send_html(layout("不支持的请求", "<section class='card'><p>请使用页面上的搜索表单。</p></section>"), 405)

    return FaultHandler


def make_server(host, port, faults):
    return ThreadingHTTPServer((host, port), make_handler(faults))


def print_urls(host, port):
    print("网页版已启动。")
    print("本机访问：http://127.0.0.1:{}/".format(port))
    ip = lan_ip()
    if ip:
        print("局域网访问：http://{}:{}/".format(ip, port))
        print("手机请连接同一 Wi-Fi 后打开上述局域网地址。")
    else:
        print("未能自动检测局域网地址，请在本机查看网络设置中的 IP。")
    if host not in ("0.0.0.0", "::"):
        print("当前监听地址：{}:{}".format(host, port))
    print("按 Ctrl+C 停止服务。")
    sys.stdout.flush()


class ChineseParser(argparse.ArgumentParser):
    def format_help(self):
        return (
            "用法：python web.py [--port 端口]" + "\n" + "\n"
            + "启动设备故障速查表网页版，默认监听 0.0.0.0:8001。" + "\n" + "\n"
            + "可选参数：" + "\n"
            + "  -h, --help         显示帮助信息" + "\n"
            + "  --port 端口        指定监听端口，默认 8001" + "\n"
        )

    def format_usage(self):
        return "用法：python web.py [--port 端口]" + "\n"

    def error(self, message):
        self.exit(2, self.format_usage() + "参数错误。请使用 --port 端口，或输入 --help 查看帮助。\n")


def main(argv=None):
    parser = ChineseParser(add_help=False)
    parser.add_argument("-h", "--help", action="help")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    if args.port < 1 or args.port > 65535:
        print("错误：端口必须在 1 到 65535 之间。", file=sys.stderr)
        return 2

    try:
        faults = app.load_faults()
    except app.DataError as error:
        print("错误：" + str(error), file=sys.stderr)
        return 1

    try:
        server = make_server(DEFAULT_HOST, args.port, faults)
    except OSError as error:
        print("错误：无法启动网页服务：" + str(error), file=sys.stderr)
        return 1

    print_urls(DEFAULT_HOST, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
        print("已停止网页服务。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
