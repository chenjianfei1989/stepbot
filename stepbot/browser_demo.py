"""在终端中打开、点击并读取项目自带的浏览器测试页面。"""

import sys
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page


DEMO_PAGE = Path(__file__).with_suffix(".html")
HELP = "命令：open 打开或重置页面，click 点击「加一」，read 读取正文，exit 退出。"


def _run_commands(page: "Page") -> None:
    """在同一个页面中执行命令，让按钮点击状态延续到下一条命令。"""
    html = DEMO_PAGE.read_text(encoding="utf-8")
    opened = False
    prompt = "browser> " if sys.stdin.isatty() else ""
    print(HELP, flush=True)
    while True:
        try:
            command = input(prompt).strip()
        except EOFError:
            return
        if not command:
            continue
        if command == "exit":
            return
        if command == "open":
            page.set_content(html, wait_until="domcontentloaded")
            opened = True
            print(f"已打开：{page.title()}", flush=True)
        elif command in ("click", "read"):
            if not opened:
                print("请先输入 open 打开测试页。", flush=True)
            elif command == "click":
                page.get_by_role("button", name="加一", exact=True).click()
                print("已点击「加一」。输入 read 查看页面变化。", flush=True)
            else:
                print(page.get_by_role("main").inner_text(), flush=True)
        else:
            print(HELP, flush=True)


def run_browser_demo(browser_name: str) -> int:
    """启动独立的浏览器及页面，退出命令行时释放资源。"""
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ModuleNotFoundError as error:
        if error.name != "playwright":
            raise
        print("请使用 uv run --extra browser python main.py --browser 安装并加载浏览器依赖。", file=sys.stderr)
        return 2

    # Chromium 使用 Playwright 安装的版本，Edge 和 Chrome 则通过浏览器通道使用本机版本。
    channel = None if browser_name == "chromium" else browser_name
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=channel, timeout=10_000)
            with closing(browser):
                page = browser.new_page()
                page.set_default_timeout(5_000)
                _run_commands(page)
    except KeyboardInterrupt:
        print("\n已关闭浏览器。")
        return 130
    except PlaywrightError as error:
        print(f"浏览器操作失败：{str(error).splitlines()[0]}", file=sys.stderr)
        if channel is None and "Executable doesn't exist" in str(error):
            print("请先运行 uv run --extra browser playwright install --only-shell chromium。", file=sys.stderr)
        return 1
    except OSError:
        print("无法启动浏览器组件或读取项目自带的测试页。", file=sys.stderr)
        return 1
    return 0
