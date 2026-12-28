"""주소 표: (방법, 무늬, 처리 함수).

`/api/v3/` 뒤의 조각을 '/' 로 이어 무늬 전체와 견주고, **앞에서부터 처음 맞는 것**을 쓴다.
그래서 차례가 뜻을 가진다(예: `sources/number-schema` 는 `sources/[^/]+` 보다 앞).
방법 "*" 는 어느 방법이든 받는다. 처리 함수는 `fn(req, method, segs, query)` 이고 req 는 요청 처리기다.

주소를 더하려면: 알맞은 모듈에 함수를 쓰고 그 모듈의 ROUTES 에 한 줄을 더한다.
바꾸는 요청의 문 지키기는 http_base.py 가 알아서 한다.
"""
import re

from http_base import ApiError
from routes import ai, documents, sources, style, system, targets

ROUTES = [(method, re.compile(pattern), fn)
          for module in (system, style, sources, targets, documents, ai)
          for method, pattern, fn in module.ROUTES]


def find(method: str, segs: list):
    path = "/".join(segs)
    for want, pattern, fn in ROUTES:
        if want in ("*", method) and pattern.fullmatch(path):
            return fn
    return None


def not_found():
    return ApiError(404, "not_found", "지원하지 않는 요청 경로예요.")
