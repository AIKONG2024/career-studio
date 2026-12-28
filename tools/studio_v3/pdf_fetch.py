#!/usr/bin/env python3
"""PDF 주소는 브라우저 대신 바로 받아 pdf_text 로 읽는다.

브라우저는 PDF 를 글 0자로 읽고 한 건에 30초를 썼다. 받는 곳은 검색에 걸린 그 주소 그대로이고(사이트를 더하지 않는다),
옮겨 가는 주소마다 내부망 검사를 다시 한다. 쿠키와 로그인 정보는 보내지 않는다.
"""
import http.client
import time
import urllib.error
import urllib.parse
import urllib.request

import exp as legacy_exp
import exp_company
import exp_fetch
import pdf_text

LIMIT = 20 * 1024 * 1024
SECONDS = 15.0
USER_AGENT = "JasoStudio/2.0"   # OpenDART 등 서버가 직접 받을 때 쓰는 것과 같다
_PDF_TYPES = ("application/pdf", "application/x-pdf")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        exp_fetch.check_url(newurl)
        skip = exp_company.no_auto_read(newurl)
        if skip:
            raise legacy_exp.ExpError("no_auto_read", skip["reason"])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _ascii(url: str) -> str:
    return urllib.parse.quote(url, safe=":/?&=%#-_.~+;,@!$'()*[]")


def read(url: str):
    """PDF 가 아니면 None(브라우저가 읽는다). PDF 면 {"url": 마지막 주소, "text": 글, "reason": 못 읽은 까닭}."""
    named = urllib.parse.urlsplit(url).path.lower().endswith(".pdf")
    deadline = time.monotonic() + SECONDS

    def fail(reason):
        return {"url": url, "text": "", "reason": reason}

    slow = "PDF 를 받는 데 15초가 넘게 걸려 멈췄어요."
    big = "PDF 가 20MB 를 넘어 읽지 않았어요."
    try:
        exp_fetch.check_url(url)
        request = urllib.request.Request(_ascii(url), headers={"User-Agent": USER_AGENT})
        with urllib.request.build_opener(_CheckedRedirect()).open(request, timeout=SECONDS) as response:
            headers = response.headers
            filename = (headers.get_filename() or "").lower()
            if not (named or headers.get_content_type() in _PDF_TYPES or filename.endswith(".pdf")):
                return None
            length = headers.get("Content-Length") or ""
            if length.isdigit() and int(length) > LIMIT:
                return fail(big)
            raw = bytearray()
            while True:
                if time.monotonic() > deadline:
                    return fail(slow)
                chunk = response.read1(65536)
                if not chunk:
                    break
                raw += chunk
                if len(raw) > LIMIT:
                    return fail(big)
            final = response.geturl()
    except legacy_exp.ExpError as e:
        if e.code == "no_auto_read":
            raise                   # 여기서 멈춰야 브라우저도 그 곳을 열지 않는다
        return fail("이 컴퓨터나 내부망 주소로 이어져 읽지 않았어요.")
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        # 끝이 .pdf 가 아니면 PDF 인지 모른다. 브라우저에게 맡긴다
        if not named:
            return None
        return fail(slow if time.monotonic() > deadline else "PDF 를 받지 못했어요.")
    if not raw.startswith(b"%PDF"):
        return fail("받은 것이 PDF 가 아니라 버렸어요.")
    text = pdf_text.extract(bytes(raw)).strip()
    if not text:
        return fail("PDF 에서 글자를 뽑지 못했어요(그림으로 된 글이거나 암호가 걸린 파일일 수 있어요).")
    return {"url": final, "text": text[:60000], "reason": ""}
