"""读取公开 HTTP(S) 页面，校验每次请求的实际连接地址。"""

import ipaddress
import json
import re
import socket
import ssl
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread, Timer
from time import monotonic
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from .types import Tool, ToolContext, ToolError
from .web_text import extract_text


REQUEST_SECONDS = 12
MAX_BODY_BYTES = 256 * 1024
MAX_TEXT_CHARACTERS = 12_000
MAX_REDIRECTS = 3
_DNS_SLOTS = BoundedSemaphore(4)
_PUBLIC_V6 = ipaddress.ip_network("2000::/3")
_SPECIAL_V4 = ipaddress.ip_network("192.0.0.0/24")
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


@dataclass(frozen=True)
class _Destination:
    url: str
    scheme: str
    host: str
    port: int
    resource: str


def _destination(url: str) -> _Destination:
    """接受标准端口上的 HTTP(S) 页面，并规范化主机名和请求路径。"""
    bad_url = "请提供标准端口上的公开 HTTP(S) 页面地址。"
    if not isinstance(url, str) or not url or len(url) > 2048 or any(
        character == "\\" or character.isspace() or not character.isprintable() for character in url
    ):
        raise ToolError(bad_url)
    try:
        parsed = urlsplit(url)
        port = parsed.port
        host = (parsed.hostname or "").rstrip(".").encode("idna").decode("ascii")
        path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(parsed.query, safe="/?%:@!$&'()*+,;=-._~")
    except (ValueError, UnicodeError):
        raise ToolError(bad_url) from None
    default_port = {"http": 80, "https": 443}.get(parsed.scheme)
    if (default_port is None or (port is not None and port != default_port)
            or parsed.username is not None or path.startswith("//")):
        raise ToolError(bad_url)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or "." not in host or not all(_DNS_LABEL.fullmatch(part) for part in host.split(".")):
            raise ToolError(bad_url) from None
        authority = host
    else:
        if not _is_public(address):
            raise ToolError("网页读取仅允许访问公网地址。")
        authority = f"[{host}]" if address.version == 6 else host
    resource = path + ("?" + query if query else "")
    return _Destination(urlunsplit((parsed.scheme, authority, path, query, "")),
                        parsed.scheme, host, default_port, resource)


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断解析结果是否为允许建立连接的公网地址。"""
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        return (
            address.scope_id is None and address in _PUBLIC_V6
            and address.sixtofour is None and address.teredo is None
        )
    return address not in _SPECIAL_V4


def _remaining(deadline: float) -> float:
    """计算请求剩余秒数，超过总时限时抛出超时错误。"""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _resolve(
    target: _Destination, deadline: float, check_cancelled: Callable[[], None] | None
) -> list[tuple[int, tuple]]:
    """限定解析等待时间，并只返回已校验的公网地址。"""
    if not _DNS_SLOTS.acquire(blocking=False):
        raise ToolError("网页地址解析繁忙，请稍后再试。")
    answers = Queue(maxsize=1)

    def resolve() -> None:
        """在后台解析目标域名，将结果或错误送回等待队列。"""
        try:
            result = socket.getaddrinfo(target.host, target.port, type=socket.SOCK_STREAM)
        except OSError as error:
            answers.put(error)
        else:
            answers.put(result)
        finally:
            _DNS_SLOTS.release()

    try:
        Thread(target=resolve, daemon=True).start()
    except RuntimeError:
        _DNS_SLOTS.release()
        raise ToolError("无法启动网页地址解析。") from None
    while True:
        if check_cancelled is not None:
            check_cancelled()
        try:
            records = answers.get(timeout=min(_remaining(deadline), 0.1))
            break
        except Empty:
            continue
    if isinstance(records, OSError):
        raise records
    addresses = []
    for family, _, _, _, sockaddr in records:
        address = ipaddress.ip_address(sockaddr[0])
        if not _is_public(address) or (family == socket.AF_INET6 and sockaddr[3]):
            raise ToolError("网页地址解析到了非公网地址。")
        addresses.append((family, sockaddr))
    if not addresses:
        raise ToolError("找不到网页的公网地址。")
    # 优先尝试 IPv4，兼容本机只有 IPv4 出网的环境。
    return sorted(dict.fromkeys(addresses), key=lambda entry: entry[0] != socket.AF_INET)


class _PublicConnection(HTTPConnection):
    """连接已校验的地址，同时保留原域名的 Host 和 TLS 校验。"""

    def __init__(self, target: _Destination, addresses: list[tuple[int, tuple]], deadline: float) -> None:
        """保存已校验的连接地址、TLS 选项和整个请求的截止时间。"""
        super().__init__(target.host, target.port, timeout=_remaining(deadline))
        self._secure = target.scheme == "https"
        self._addresses = addresses
        self._deadline = deadline
        self._timer: Timer | None = None

    def connect(self) -> None:
        """从校验后的地址建立连接，并在需要时验证原域名的 TLS 证书。"""
        for index, (family, address) in enumerate(self._addresses):
            stream = socket.socket(family, socket.SOCK_STREAM)
            try:
                stream.settimeout(min(_remaining(self._deadline), 3))
                stream.connect(address)
            except OSError:
                stream.close()
                if index == len(self._addresses) - 1:
                    raise
                continue
            try:
                stream.settimeout(_remaining(self._deadline))
                if self._secure:
                    stream = ssl.create_default_context().wrap_socket(stream, server_hostname=self.host)
                self.sock = stream
                # 即使对端持续发送少量数据，总时限到了也会中断读取。
                self._timer = Timer(_remaining(self._deadline), self._interrupt, args=(stream,))
                self._timer.daemon = True
                self._timer.start()
                return
            except BaseException:
                stream.close()
                raise

    @staticmethod
    def _interrupt(stream: socket.socket) -> None:
        """在请求总时限到达时中断套接字读写。"""
        try:
            stream.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def finish(self) -> None:
        """取消总时限计时器，并关闭网页连接。"""
        if self._timer is not None:
            self._timer.cancel()
        self.close()


def fetch_public_document(
    url: str, check_cancelled: Callable[[], None] | None, *,
    media_types: tuple[str, ...], max_bytes: int, https_only: bool = False,
) -> tuple[str, str, str | None, bytes]:
    """读取公开文档，额外读取一个字节供调用方判断是否超限。"""
    deadline = monotonic() + REQUEST_SECONDS
    try:
        for hop in range(MAX_REDIRECTS + 1):
            target = _destination(url)
            if https_only and target.scheme != "https":
                raise ToolError("此操作只接受 HTTPS 地址。")
            addresses = _resolve(target, deadline, check_cancelled)
            connection = _PublicConnection(target, addresses, deadline)
            try:
                connection.request("GET", target.resource, headers={
                    "Accept": ", ".join(media_types), "Accept-Encoding": "identity",
                    "User-Agent": "StepBot/0.1",
                })
                with closing(connection.getresponse()) as response:
                    _remaining(deadline)
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.getheader("Location")
                        if not location or hop == MAX_REDIRECTS:
                            raise ToolError("网页跳转次数过多或缺少跳转地址。")
                        url = urljoin(target.url, location)
                        continue
                    if not 200 <= response.status < 300:
                        raise ToolError(f"网页服务返回 HTTP {response.status}。")
                    media_type = response.headers.get_content_type()
                    encoding = response.getheader("Content-Encoding", "identity").strip().lower()
                    if media_type not in media_types or encoding not in ("", "identity"):
                        raise ToolError("当前只支持指定的文本类型和未压缩响应。")
                    raw = bytearray()
                    while len(raw) <= max_bytes:
                        if check_cancelled is not None:
                            check_cancelled()
                        _remaining(deadline)
                        part = response.read1(min(8192, max_bytes + 1 - len(raw)))
                        if not part:
                            break
                        raw.extend(part)
                    _remaining(deadline)
                    return target.url, media_type, response.headers.get_content_charset(), bytes(raw)
            finally:
                connection.finish()
    except TimeoutError:
        raise ToolError("网页读取超时，请稍后再试。") from None
    except ssl.SSLCertVerificationError:
        raise ToolError("网页的 HTTPS 证书验证失败。") from None
    except (OSError, HTTPException, ValueError):
        if monotonic() >= deadline:
            raise ToolError("网页读取超时，请稍后再试。") from None
        raise ToolError("无法读取网页，请检查地址和网络。") from None
    raise ToolError("无法读取网页。")


def _fetch_page(url: str, check_cancelled: Callable[[], None] | None) -> dict[str, object]:
    """提取可读网页文本并标记超限的正文。"""
    final_url, media_type, charset, raw = fetch_public_document(
        url, check_cancelled, media_types=("text/html", "text/plain"), max_bytes=MAX_BODY_BYTES,
    )
    text = extract_text(raw[:MAX_BODY_BYTES], media_type, charset)
    if not text:
        raise ToolError("网页中没有可读取的文本。")
    return {
        "url": final_url, "text": text[:MAX_TEXT_CHARACTERS],
        "truncated": len(raw) > MAX_BODY_BYTES or len(text) > MAX_TEXT_CHARACTERS,
    }


def _read_web_page(arguments: dict[str, object], context: ToolContext) -> str:
    """返回公开网页的文本、最终地址和截断状态。"""
    url = arguments.get("url")
    if arguments.keys() != {"url"} or not isinstance(url, str):
        raise ToolError("请提供网页地址 url。")
    return json.dumps(_fetch_page(url, context.check_cancelled), ensure_ascii=False)


READ_WEB_PAGE = Tool(
    name="read_web_page",
    description="读取用户提供的公开 HTTP(S) 网页并提取文本。回答时注明最终网页地址。",
    properties={"url": {"type": "string", "description": "公开的 HTML 或纯文本网页地址。"}},
    handler=_read_web_page,
    max_argument_chars=12_800,
    external_output=True,
)
