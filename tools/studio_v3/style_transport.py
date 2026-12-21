"""지정된 문체 자료실에서 개인 학습용 ZIP 한 개만 받는다."""
import base64
import binascii
import hashlib
import http.client
import json
import ssl
import sys
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

_ENDPOINT = "https://script.google.com/macros/s/AKfycbwL6txNQgk_YZXNV0yd6pouFANZYIyDcRQprNCR0PA1jJbKyO8O_0rtm9oGYs9793sRQQ/exec"
# 배포한 문체 자료 묶음과 대조한다. 원문, 비밀번호와 Drive 파일 주소는 보관하지 않는다.
_SHA256 = "cdfff97e60220eb88d7266488f22df8ba478589ae925a67697232dbfb66858ff"
_MAX_TEXT = 35 * 1024 * 1024


class DownloadError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _ContentRedirect(urllib.request.HTTPRedirectHandler):
    """Google이 발급한 일회용 본문 주소로, 비밀번호를 제외한 GET만 허용한다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if (req.full_url != _ENDPOINT or req.get_method() != "POST" or code not in (302, 303)
                or u.scheme != "https" or u.netloc != "script.googleusercontent.com"
                or u.path != "/macros/echo" or not u.query or u.fragment):
            raise DownloadError("network")
        return urllib.request.Request(newurl, method="GET", headers={"Accept": "text/plain"})


def _decode(body):
    if body in (b"wrong", b"wait", b"off"):
        raise DownloadError(body.decode("ascii"))
    if not body or len(body) > _MAX_TEXT:
        raise DownloadError("damaged")
    try:
        package = base64.b64decode(body, validate=True)
    except binascii.Error:
        raise DownloadError("damaged") from None
    if not package.startswith(b"PK\x03\x04") or hashlib.sha256(package).hexdigest() != _SHA256:
        raise DownloadError("damaged")
    return package


def download(password):
    if not isinstance(password, str) or len(password) > 64 or not password.strip():
        raise DownloadError("wrong")
    body = json.dumps({"format": 1, "password": password.strip()}, separators=(",", ":")).encode()
    if len(body) > 256:
        raise DownloadError("wrong")
    request = urllib.request.Request(
        _ENDPOINT, data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "text/plain"},
    )
    try:
        context = ssl.create_default_context()
        if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
            context.load_verify_locations(cafile="/etc/ssl/cert.pem")
        opener = urllib.request.build_opener(_ContentRedirect(), urllib.request.HTTPSHandler(context=context))
        with opener.open(request, timeout=180) as response:
            if response.status != 200 or response.headers.get_content_type() != "text/plain":
                raise DownloadError("network")
            return _decode(response.read(_MAX_TEXT + 1))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        # 주소에 들어 있는 일회용 열쇠와 요청 본문은 오류나 기록에 남기지 않는다.
        raise DownloadError("network") from None
