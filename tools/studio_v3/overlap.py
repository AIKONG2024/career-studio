#!/usr/bin/env python3
"""커리어 스튜디오 v3: 낼 글이 로컬 합격 자소서와 글자 그대로 겹치는지 검사한다.

설계 원칙:
1. 100% 로컬 처리. 남의 합격 글 원문이나 사용자의 글을 이 Mac 밖으로 보내지 않는다.
2. 문턱과 고르기 규칙은 이 파일 상단의 이름 붙은 상수 한 곳에만 둔다.
   - OVERLAP_MIN_CHARS = 30 (겹침)
   - SHORT_OVERLAP_MIN_CHARS = 20 (짧게 겹침 · 참고)
   - ANCHOR_K = 13, ANCHOR_STRIDE = 8 (K + S - 1 == 20 → 20자 이상 모든 겹침을 빠짐없이 탐지)
   - COMMON_PHRASE_MIN_DOCS = 5 (서로 다른 합격 글 5편 이상에 공통으로 나오거나 공고·문항 원문에 있는 문구는
     숨기지 않고 '흔한 말' 표시를 붙여 보여 준다)
3. 찾아보기 파일(career_db/cache/overlap_index.bin · overlap_meta.json)에는 64비트 해시와
   파일 내 줄 위치·꼬리표(회사·연도·직무군·문항 유형)만 저장하며, 합격 글 문장을 담지 않는다.
4. 후보가 잡히면 해당 JSONL 줄만 직접 seek 해 실제 글과 견줘 확인한 뒤, 내 글의 원문 조각과
   원래 자리(빈칸·줄바꿈을 빼기 전)만 반환한다.
"""
import argparse
import atexit
import hashlib
import json
import mmap
import os
import pathlib
import re
import struct
import sys
import threading
import time
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QTYPE_DICT_PATH = ROOT / "방법" / "사전" / "문항유형.json"

# === 문턱 · 색인 상수 (한 곳에만 둔다) ===
OVERLAP_MIN_CHARS = 30
SHORT_OVERLAP_MIN_CHARS = 20
ANCHOR_K = 13
ANCHOR_STRIDE = 8  # ANCHOR_K + ANCHOR_STRIDE - 1 == 20 == SHORT_OVERLAP_MIN_CHARS
COMMON_PHRASE_MIN_DOCS = 5
SPAN_MERGE_OVERLAP_RATIO = 0.60
COMMON_COVER_RATIO = 0.85

CORPUS_REL_DIR = pathlib.Path("모범") / "정리"
INDEX_FILENAME = "overlap_index.bin"
META_FILENAME = "overlap_meta.json"
INDEX_MAGIC = b"JSOV0001"
INDEX_VERSION = 1
NORMALIZE_VERSION = 1

BUCKET_BITS = 16
NUM_BUCKETS = 1 << BUCKET_BITS  # 65,536 버킷
HEADER_STRUCT = struct.Struct("<8sIIIIQ")  # magic, ver, K, S, bucket_bits, num_records (32 bytes)
BUCKET_OFFSET_STRUCT = struct.Struct("<I")
RECORD_STRUCT = struct.Struct("<QI")  # 12 bytes: uint64 hash, uint32 entry_id
RECORD_SIZE = RECORD_STRUCT.size
BUCKETS_TABLE_OFFSET = HEADER_STRUCT.size
RECORDS_OFFSET = BUCKETS_TABLE_OFFSET + (NUM_BUCKETS + 1) * BUCKET_OFFSET_STRUCT.size

_ZERO_WIDTH_CHARS = frozenset("\u200b\u200c\u200d\ufeff\u2060")
_LOCK = threading.RLock()
_QTYPE_CACHE = None
_INDEX_HANDLE_CACHE = {}


def _load_qtype_rules() -> tuple:
    """방법/사전/문항유형.json 한 곳에서 문항 유형 규칙을 읽는다."""
    global _QTYPE_CACHE
    if _QTYPE_CACHE is not None:
        return _QTYPE_CACHE
    default_name = "기타"
    compiled = []
    try:
        data = json.loads(QTYPE_DICT_PATH.read_text(encoding="utf-8"))
        default_name = str(data.get("default") or "기타")
        for item in data.get("types") or []:
            name = str(item.get("name") or "").strip()
            pats = item.get("patterns") or []
            if not name or not pats:
                continue
            regexes = []
            for pat in pats:
                try:
                    regexes.append(re.compile(pat, re.I))
                except re.error:
                    continue
            if regexes:
                compiled.append((name, regexes))
    except (OSError, ValueError):
        pass
    _QTYPE_CACHE = (default_name, compiled)
    return _QTYPE_CACHE


def classify_qtype(question_text: str) -> str:
    default_name, rules = _load_qtype_rules()
    q = (question_text or "").strip()
    if not q:
        return default_name
    for name, regexes in rules:
        for rgx in regexes:
            if rgx.search(q):
                return name
    return default_name


def normalize_text(text: str) -> str:
    """고르기 규칙: 유니코드 NFC → 공백·줄바꿈·폭없는 공백 제거 → ASCII 영문 소문자화."""
    if not text:
        return ""
    s = text if unicodedata.is_normalized("NFC", text) else unicodedata.normalize("NFC", text)
    out = []
    for ch in s:
        if ch.isspace() or ch in _ZERO_WIDTH_CHARS:
            continue
        if "A" <= ch <= "Z":
            out.append(chr(ord(ch) + 32))
        else:
            out.append(ch)
    return "".join(out)


def normalize_with_map(text: str) -> tuple:
    """고르기 규칙을 적용하면서, 고른 글자마다 원문(빈칸 제거 전)에서의 [시작, 끝) 자리를 함께 반환한다."""
    if not text:
        return "", []
    if unicodedata.is_normalized("NFC", text):
        out = []
        spans = []
        for idx, ch in enumerate(text):
            if ch.isspace() or ch in _ZERO_WIDTH_CHARS:
                continue
            out.append(chr(ord(ch) + 32) if "A" <= ch <= "Z" else ch)
            spans.append((idx, idx + 1))
        return "".join(out), spans

    # NFD 등 비정규화 입력도 원문 슬라이스 text[start:end] 가 정확히 맞도록 클러스터 단위로 NFC 정규화한다
    n = len(text)
    out = []
    spans = []
    i = 0
    while i < n:
        j = i + 1
        while j < n:
            ch = text[j]
            cp = ord(ch)
            if unicodedata.combining(ch) != 0 or (0x1160 <= cp <= 0x11FF):
                j += 1
            else:
                break
        seg_nfc = unicodedata.normalize("NFC", text[i:j])
        for ch in seg_nfc:
            if ch.isspace() or ch in _ZERO_WIDTH_CHARS:
                continue
            out.append(chr(ord(ch) + 32) if "A" <= ch <= "Z" else ch)
            spans.append((i, j))
        i = j
    return "".join(out), spans


def _hash64(sub: str) -> int:
    digest = hashlib.blake2b(sub.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "little", signed=False)


def _edge_hash(fp: pathlib.Path) -> str:
    """파일 앞 4KB와 뒤 4KB를 해시해 작은 파일의 동일 크기·동일 시각 수정도 확실히 감지한다."""
    h = hashlib.blake2b(digest_size=16)
    size = fp.stat().st_size
    with fp.open("rb") as f:
        h.update(f.read(4096))
        if size > 4096:
            f.seek(max(0, size - 4096))
            h.update(f.read(4096))
    return h.hexdigest()


def _corpus_dir(root: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(root).resolve() / CORPUS_REL_DIR


def _cache_dir(root: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(root).resolve() / "career_db" / "cache"


def _discover_corpus_files(root: pathlib.Path) -> list:
    cdir = _corpus_dir(root)
    if not cdir.is_dir():
        return []
    return sorted(p for p in cdir.glob("*.jsonl") if p.is_file())


def _corpus_fingerprint(files: list) -> list:
    out = []
    for fp in files:
        st = fp.stat()
        out.append({
            "name": fp.name,
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "edge_hash": _edge_hash(fp),
        })
    return out


def _close_cached_handle(root_key: str) -> None:
    handle = _INDEX_HANDLE_CACHE.pop(root_key, None)
    if not handle:
        return
    try:
        handle["mm"].close()
    except Exception:
        pass
    try:
        handle["fp"].close()
    except Exception:
        pass


def close_cache(root=None) -> None:
    """열어 둔 색인 mmap·파일 핸들을 닫는다."""
    with _LOCK:
        if root is None:
            for k in list(_INDEX_HANDLE_CACHE.keys()):
                _close_cached_handle(k)
        else:
            _close_cached_handle(str(pathlib.Path(root).resolve()))


atexit.register(close_cache)


def _is_cache_valid(meta: dict, fingerprint: list) -> bool:
    if not isinstance(meta, dict):
        return False
    if meta.get("index_version") != INDEX_VERSION:
        return False
    if meta.get("normalize_version") != NORMALIZE_VERSION:
        return False
    if meta.get("k") != ANCHOR_K or meta.get("stride") != ANCHOR_STRIDE:
        return False
    return meta.get("sources") == fingerprint


def build_index(root, force: bool = False) -> dict:
    """모범/정리/*.jsonl 로부터 겹침 검사용 해시 색인(overlap_index.bin · overlap_meta.json)을 만든다."""
    root_p = pathlib.Path(root or ROOT).resolve()
    root_key = str(root_p)
    files = _discover_corpus_files(root_p)
    if not files:
        return {
            "corpus_available": False,
            "rebuilt": False,
            "message": "견줄 합격 글이 없어요.",
            "corpus_docs": 0,
            "corpus_entries": 0,
            "num_anchors": 0,
            "index_bytes": 0,
            "meta_bytes": 0,
            "elapsed_sec": 0.0,
        }

    fingerprint = _corpus_fingerprint(files)
    cdir = _cache_dir(root_p)
    idx_path = cdir / INDEX_FILENAME
    meta_path = cdir / META_FILENAME

    with _LOCK:
        if not force and idx_path.is_file() and meta_path.is_file():
            try:
                existing_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if _is_cache_valid(existing_meta, fingerprint):
                    return {
                        "corpus_available": True,
                        "rebuilt": False,
                        "message": "",
                        "corpus_docs": existing_meta.get("corpus_docs", 0),
                        "corpus_entries": len(existing_meta.get("entries") or []),
                        "num_anchors": existing_meta.get("num_anchors", 0),
                        "index_bytes": idx_path.stat().st_size,
                        "meta_bytes": meta_path.stat().st_size,
                        "elapsed_sec": 0.0,
                    }
            except (OSError, ValueError):
                pass

        t0 = time.perf_counter()
        cdir.mkdir(parents=True, exist_ok=True)
        _close_cached_handle(root_key)

        # 256개 상위 바이트 버킷(bytearray)으로 스트리밍 적재해 피크 메모리를 수십 MB대로 억제한다
        top_buckets = [bytearray() for _ in range(256)]
        entries = []
        corpus_docs = 0
        num_anchors = 0
        pack = RECORD_STRUCT.pack
        K = ANCHOR_K
        S = ANCHOR_STRIDE

        for file_idx, fp in enumerate(files):
            with fp.open("rb") as f:
                while True:
                    byte_offset = f.tell()
                    raw = f.readline()
                    if not raw:
                        break
                    raw_s = raw.strip()
                    if not raw_s:
                        continue
                    try:
                        obj = json.loads(raw_s.decode("utf-8"))
                    except (UnicodeDecodeError, ValueError):
                        continue
                    corpus_docs += 1
                    doc_id = str(obj.get("id") or ("%d:%d" % (file_idx, byte_offset)))
                    dup_key = str(obj.get("dup_key") or doc_id)
                    company = str(obj.get("company") or "").strip()
                    pass_year = obj.get("pass_year")
                    try:
                        pass_year = int(pass_year) if pass_year else 0
                    except (TypeError, ValueError):
                        pass_year = 0
                    role_group = str(obj.get("role_group") or "").strip()

                    for q_idx, q in enumerate(obj.get("questions") or []):
                        if not isinstance(q, dict):
                            continue
                        ans = q.get("answer") or ""
                        norm = normalize_text(ans)
                        nlen = len(norm)
                        if nlen < SHORT_OVERLAP_MIN_CHARS:
                            continue
                        entry_id = len(entries)
                        q_type = classify_qtype(q.get("question") or "")
                        entries.append([file_idx, byte_offset, q_idx, dup_key, company, pass_year, role_group, q_type])

                        seen_h = set()
                        for pos in range(0, nlen - K + 1, S):
                            h = _hash64(norm[pos : pos + K])
                            if h in seen_h:
                                continue
                            seen_h.add(h)
                            top_buckets[h >> 56].extend(pack(h, entry_id))
                            num_anchors += 1

        tmp_idx = cdir / (INDEX_FILENAME + ".tmp.%d" % os.getpid())
        tmp_meta = cdir / (META_FILENAME + ".tmp.%d" % os.getpid())

        bucket_counts = [0] * NUM_BUCKETS
        try:
            with tmp_idx.open("wb") as out_f:
                # 자리 확보: 헤더 + 65,537개 버킷 오프셋
                out_f.write(b"\x00" * RECORDS_OFFSET)
                iter_unpack = RECORD_STRUCT.iter_unpack
                for top in range(256):
                    buf = top_buckets[top]
                    top_buckets[top] = None
                    if not buf:
                        continue
                    recs = list(iter_unpack(buf))
                    del buf
                    recs.sort()
                    chunk = bytearray(len(recs) * RECORD_SIZE)
                    off = 0
                    pack_into = RECORD_STRUCT.pack_into
                    for h, eid in recs:
                        bucket_counts[h >> 48] += 1
                        pack_into(chunk, off, h, eid)
                        off += RECORD_SIZE
                    out_f.write(chunk)
                    del recs, chunk

                # 헤더 및 누적 버킷 오프셋 표 기록
                out_f.seek(0)
                out_f.write(HEADER_STRUCT.pack(INDEX_MAGIC, INDEX_VERSION, K, S, BUCKET_BITS, num_anchors))
                offsets_buf = bytearray((NUM_BUCKETS + 1) * 4)
                acc = 0
                off_pack = BUCKET_OFFSET_STRUCT.pack_into
                for b in range(NUM_BUCKETS):
                    off_pack(offsets_buf, b * 4, acc)
                    acc += bucket_counts[b]
                off_pack(offsets_buf, NUM_BUCKETS * 4, acc)
                out_f.write(offsets_buf)
                out_f.flush()

            meta_obj = {
                "index_version": INDEX_VERSION,
                "normalize_version": NORMALIZE_VERSION,
                "k": K,
                "stride": S,
                "corpus_docs": corpus_docs,
                "num_anchors": num_anchors,
                "sources": fingerprint,
                "entries": entries,
            }
            tmp_meta.write_text(json.dumps(meta_obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp_idx, idx_path)
            os.replace(tmp_meta, meta_path)
        finally:
            for tp in (tmp_idx, tmp_meta):
                if tp.exists():
                    try:
                        tp.unlink()
                    except OSError:
                        pass

        elapsed = time.perf_counter() - t0
        return {
            "corpus_available": True,
            "rebuilt": True,
            "message": "",
            "corpus_docs": corpus_docs,
            "corpus_entries": len(entries),
            "num_anchors": num_anchors,
            "index_bytes": idx_path.stat().st_size,
            "meta_bytes": meta_path.stat().st_size,
            "elapsed_sec": round(elapsed, 3),
        }


def _open_index_handle(root_p: pathlib.Path) -> dict:
    files = _discover_corpus_files(root_p)
    if not files:
        return None
    fingerprint = _corpus_fingerprint(files)
    root_key = str(root_p)
    with _LOCK:
        cached = _INDEX_HANDLE_CACHE.get(root_key)
        if cached and cached["fingerprint"] == fingerprint:
            return cached

        build_index(root_p, force=False)
        _close_cached_handle(root_key)

        cdir = _cache_dir(root_p)
        idx_path = cdir / INDEX_FILENAME
        meta_path = cdir / META_FILENAME
        if not idx_path.is_file() or not meta_path.is_file():
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        fp = idx_path.open("rb")
        mm = mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ)
        magic, ver, k, s, bbits, num_recs = HEADER_STRUCT.unpack_from(mm, 0)
        if magic != INDEX_MAGIC or ver != INDEX_VERSION or k != ANCHOR_K or s != ANCHOR_STRIDE or bbits != BUCKET_BITS:
            mm.close()
            fp.close()
            build_index(root_p, force=True)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fp = idx_path.open("rb")
            mm = mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ)
            _, _, _, _, _, num_recs = HEADER_STRUCT.unpack_from(mm, 0)

        handle = {
            "fingerprint": fingerprint,
            "files": files,
            "meta": meta,
            "fp": fp,
            "mm": mm,
            "num_records": num_recs,
        }
        while len(_INDEX_HANDLE_CACHE) >= 2:
            oldest = next(iter(_INDEX_HANDLE_CACHE))
            _close_cached_handle(oldest)
        _INDEX_HANDLE_CACHE[root_key] = handle
        return handle


def _lookup_hash_eids(mm: mmap.mmap, h: int) -> list:
    b = h >> 48
    lo, hi = struct.unpack_from("<II", mm, BUCKETS_TABLE_OFFSET + b * 4)
    if lo >= hi:
        return []
    # 이진 탐색으로 첫 번째 >= h 위치를 찾는다
    left, right = lo, hi
    unpack_h = struct.Struct("<Q").unpack_from
    while left < right:
        mid = (left + right) >> 1
        mh = unpack_h(mm, RECORDS_OFFSET + mid * RECORD_SIZE)[0]
        if mh < h:
            left = mid + 1
        else:
            right = mid
    eids = []
    unpack_rec = RECORD_STRUCT.unpack_from
    idx = left
    while idx < hi:
        rh, eid = unpack_rec(mm, RECORDS_OFFSET + idx * RECORD_SIZE)
        if rh != h:
            break
        eids.append(eid)
        idx += 1
    return eids


def _empty_result(corpus_available: bool, message: str = "", corpus_docs: int = 0, corpus_entries: int = 0, elapsed_ms: int = 0) -> dict:
    return {
        "corpus_available": corpus_available,
        "corpus_docs": corpus_docs,
        "corpus_entries": corpus_entries,
        "message": message,
        "thresholds": {
            "overlap": OVERLAP_MIN_CHARS,
            "short": SHORT_OVERLAP_MIN_CHARS,
            "common_min_docs": COMMON_PHRASE_MIN_DOCS,
        },
        "overlap_count": 0,
        "short_count": 0,
        "common_count": 0,
        "short_common_count": 0,
        "max_overlap_chars": 0,
        "elapsed_ms": elapsed_ms,
        "overlaps": [],
        "shorts": [],
    }


def check_text(root, text: str, context_texts=None) -> dict:
    """글 하나를 받아 로컬 합격 글 전부와 글자 그대로 겹치는 구간(20자 이상)을 찾아 반환한다."""
    t0 = time.perf_counter()
    root_p = pathlib.Path(root or ROOT).resolve()
    handle = _open_index_handle(root_p)
    if not handle:
        return _empty_result(False, "견줄 합격 글이 없어요.", elapsed_ms=int((time.perf_counter() - t0) * 1000))

    meta = handle["meta"]
    entries = meta.get("entries") or []
    corpus_docs = int(meta.get("corpus_docs") or 0)
    corpus_entries = len(entries)
    if corpus_entries == 0:
        return _empty_result(False, "견줄 합격 글이 없어요.", elapsed_ms=int((time.perf_counter() - t0) * 1000))

    raw_text = text or ""
    q_norm, q_spans = normalize_with_map(raw_text)
    q_len = len(q_norm)
    if q_len < SHORT_OVERLAP_MIN_CHARS:
        return _empty_result(True, "", corpus_docs=corpus_docs, corpus_entries=corpus_entries, elapsed_ms=int((time.perf_counter() - t0) * 1000))

    # 1단계: 쿼리의 모든 K-글자 창을 mmap 색인에서 조회해 후보 엔트리를 모은다
    mm = handle["mm"]
    candidates = {}
    K = ANCHOR_K
    for q_pos in range(0, q_len - K + 1):
        h = _hash64(q_norm[q_pos : q_pos + K])
        eids = _lookup_hash_eids(mm, h)
        for eid in eids:
            lst = candidates.get(eid)
            if lst is None:
                candidates[eid] = [q_pos]
            else:
                lst.append(q_pos)

    if not candidates:
        return _empty_result(True, "", corpus_docs=corpus_docs, corpus_entries=corpus_entries, elapsed_ms=int((time.perf_counter() - t0) * 1000))

    # 2단계: 후보 엔트리의 실제 JSONL 줄만 직접 seek 해 원문과 견줘 20자 이상 최대 일치 구간을 확인한다
    files = handle["files"]
    by_line = {}
    for eid, q_positions in candidates.items():
        if eid < 0 or eid >= corpus_entries:
            continue
        ent = entries[eid]
        line_key = (ent[0], ent[1])
        by_line.setdefault(line_key, []).append((eid, ent, q_positions))

    verified_hits = []  # (q_l, q_r, norm_len, eid)
    opened_files = {}
    try:
        for (file_idx, byte_offset), group_items in sorted(by_line.items()):
            fobj = opened_files.get(file_idx)
            if fobj is None:
                if file_idx < 0 or file_idx >= len(files):
                    continue
                fobj = files[file_idx].open("rb")
                opened_files[file_idx] = fobj
            fobj.seek(byte_offset)
            raw_line = fobj.readline()
            if not raw_line:
                continue
            try:
                doc = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            questions = doc.get("questions") or []
            for eid, ent, q_positions in group_items:
                q_idx = ent[2]
                if q_idx < 0 or q_idx >= len(questions):
                    continue
                ans = questions[q_idx].get("answer") or ""
                c_norm = normalize_text(ans)
                c_len = len(c_norm)
                if c_len < SHORT_OVERLAP_MIN_CHARS:
                    continue
                seen_spans = set()
                for q_pos in q_positions:
                    sub = q_norm[q_pos : q_pos + K]
                    start_at = 0
                    while True:
                        c_pos = c_norm.find(sub, start_at)
                        if c_pos < 0:
                            break
                        start_at = c_pos + 1
                        ql = q_pos
                        cl = c_pos
                        while ql > 0 and cl > 0 and q_norm[ql - 1] == c_norm[cl - 1]:
                            ql -= 1
                            cl -= 1
                        qr = q_pos + K
                        cr = c_pos + K
                        while qr < q_len and cr < c_len and q_norm[qr] == c_norm[cr]:
                            qr += 1
                            cr += 1
                        span_len = qr - ql
                        if span_len >= SHORT_OVERLAP_MIN_CHARS and (ql, qr) not in seen_spans:
                            seen_spans.add((ql, qr))
                            verified_hits.append((ql, qr, span_len, eid))
    finally:
        for fobj in opened_files.values():
            try:
                fobj.close()
            except Exception:
                pass

    if not verified_hits:
        return _empty_result(True, "", corpus_docs=corpus_docs, corpus_entries=corpus_entries, elapsed_ms=int((time.perf_counter() - t0) * 1000))

    # 3단계: 겹치는 구간 묶기(긴 구간 우선, 서로 다른 위치의 구간은 모두 유지) + '흔한 말' 판정
    # 대표 합격 글 선정 시 최신 연도·회사명 있는 글을 우선한다
    def _hit_sort_key(item):
        ql, qr, slen, eid = item
        ent = entries[eid]
        has_comp = 1 if ent[4] else 0
        yr = ent[5] or 0
        return (-slen, ql, -yr, -has_comp, eid)

    verified_hits.sort(key=_hit_sort_key)

    groups = []
    for ql, qr, slen, eid in verified_hits:
        ent = entries[eid]
        dup_key = ent[3]
        merged_idx = -1
        best_ov = 0
        for gi, g in enumerate(groups):
            ov = min(g["qr"], qr) - max(g["ql"], ql)
            if ov <= 0:
                continue
            contained = g["ql"] <= ql and qr <= g["qr"]
            ratio = ov / min(slen, g["norm_len"])
            if (contained or ratio >= SPAN_MERGE_OVERLAP_RATIO) and ov > best_ov:
                best_ov = ov
                merged_idx = gi
        if merged_idx >= 0:
            g = groups[merged_idx]
            g["all_dups"].add(dup_key)
            if best_ov >= int(g["norm_len"] * COMMON_COVER_RATIO):
                g["cover_dups"].add(dup_key)
        else:
            groups.append({
                "ql": ql,
                "qr": qr,
                "norm_len": slen,
                "rep_eid": eid,
                "all_dups": {dup_key},
                "cover_dups": {dup_key},
            })

    norm_contexts = [normalize_text(ct) for ct in (context_texts or []) if ct]
    norm_contexts = [nc for nc in norm_contexts if len(nc) >= SHORT_OVERLAP_MIN_CHARS]

    overlaps = []
    shorts = []
    groups.sort(key=lambda g: (g["ql"], -g["norm_len"]))

    for g in groups:
        ql, qr, nlen = g["ql"], g["qr"], g["norm_len"]
        ent = entries[g["rep_eid"]]
        orig_start = q_spans[ql][0]
        orig_end = q_spans[qr - 1][1]
        excerpt = raw_text[orig_start:orig_end]

        norm_sub = q_norm[ql:qr]
        norm_sub_core = norm_sub.strip(".,!?;:\"'()[]<>·-~")
        in_context = any(
            (norm_sub in nc) or (len(norm_sub_core) >= SHORT_OVERLAP_MIN_CHARS and norm_sub_core in nc)
            for nc in norm_contexts
        )
        exact_docs = len(g["cover_dups"])
        is_common = (exact_docs >= COMMON_PHRASE_MIN_DOCS) or in_context
        if in_context and exact_docs >= COMMON_PHRASE_MIN_DOCS:
            common_reason = "공고·문항 문구와 같고 여러 합격 글(%d편)에도 나오는 표현이에요" % exact_docs
        elif in_context:
            common_reason = "공고나 문항에 적힌 문구와 같아요"
        elif exact_docs >= COMMON_PHRASE_MIN_DOCS:
            common_reason = "여러 합격 글(%d편)에 공통으로 나오는 표현이에요" % exact_docs
        else:
            common_reason = ""

        level = "overlap" if nlen >= OVERLAP_MIN_CHARS else "short"
        item = {
            "start": orig_start,
            "end": orig_end,
            "norm_len": nlen,
            "raw_len": orig_end - orig_start,
            "level": level,
            "excerpt": excerpt,
            "is_common": is_common,
            "common_reason": common_reason,
            "match_count": exact_docs,
            "source": {
                "company": ent[4] or "회사 미상",
                "pass_year": ent[5] or None,
                "role_group": ent[6] or "",
                "q_type": ent[7] or "기타",
            },
        }
        if level == "overlap":
            overlaps.append(item)
        else:
            shorts.append(item)

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "corpus_available": True,
        "corpus_docs": corpus_docs,
        "corpus_entries": corpus_entries,
        "message": "",
        "thresholds": {
            "overlap": OVERLAP_MIN_CHARS,
            "short": SHORT_OVERLAP_MIN_CHARS,
            "common_min_docs": COMMON_PHRASE_MIN_DOCS,
        },
        "overlap_count": len(overlaps),
        "short_count": len(shorts),
        "common_count": sum(1 for m in overlaps if m["is_common"]),
        "short_common_count": sum(1 for m in shorts if m["is_common"]),
        "max_overlap_chars": max((m["norm_len"] for m in overlaps), default=0),
        "elapsed_ms": elapsed_ms,
        "overlaps": overlaps,
        "shorts": shorts,
    }


def extract_output_text(output: dict) -> str:
    """서류 1건(자소서 · 이력서 · 포트폴리오)의 현재 본문을 하나의 검사 문자열로 꺼낸다."""
    if not isinstance(output, dict):
        return ""
    kind = output.get("kind") or "cover"
    if kind in ("career", "project"):
        import records
        return records.render_record_text({}, output)
    content = output.get("content") or {}
    if not isinstance(content, dict):
        return ""
    if kind == "cover":
        return str(content.get("text") or "")
    if kind == "resume":
        parts = []
        if content.get("headline"):
            parts.append(str(content["headline"]))
        if content.get("summary"):
            parts.append(str(content["summary"]))
        bullets_map = content.get("bullets_by_source") or {}
        if isinstance(bullets_map, dict):
            for blts in bullets_map.values():
                if isinstance(blts, list):
                    for b in blts:
                        if str(b or "").strip():
                            parts.append(str(b))
        return "\n".join(parts)
    if kind == "portfolio":
        parts = []
        for sl in content.get("slides") or []:
            if not isinstance(sl, dict):
                continue
            for k in ("title", "subtitle", "metric", "decision"):
                if str(sl.get(k) or "").strip():
                    parts.append(str(sl[k]))
            for b in sl.get("bullets") or []:
                if str(b or "").strip():
                    parts.append(str(b))
        return "\n".join(parts)
    return str(content.get("text") or "")


def main(argv=None) -> int:
    if str(ROOT / "tools") not in sys.path:
        sys.path.insert(0, str(ROOT / "tools"))
    import osutil
    osutil.configure_utf8_stdio()
    ap = argparse.ArgumentParser(description="합격 자소서 겹침 검사 도구")
    ap.add_argument("--root", default=str(ROOT), help="작업 폴더(모범/정리/ 와 career_db/cache/ 자리)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build", help="합격 글 찾아보기 색인을 만든다")
    pb.add_argument("--force", action="store_true", help="이미 최신이어도 다시 만든다")
    pb.add_argument("--json", action="store_true", help="결과를 JSON으로 출력한다")

    pc = sub.add_parser("check", help="글 파일 하나를 합격 글 전부와 견줘 겹침을 찾는다")
    pc.add_argument("file", help="검사할 글 파일 경로(- 는 표준입력)")
    pc.add_argument("--json", action="store_true", help="결과를 JSON으로 출력한다")

    args = ap.parse_args(argv)
    root_p = pathlib.Path(args.root).resolve()

    if args.cmd == "build":
        info = build_index(root_p, force=bool(args.force))
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        elif not info["corpus_available"]:
            print(info["message"])
        else:
            state = "새로 만듦" if info["rebuilt"] else "이미 최신"
            print(
                "찾아보기 %s · 합격 글 %s건(문항 %s개) · 색인 %s개 · 크기 %.2fMB · %.2f초"
                % (
                    state,
                    format(info["corpus_docs"], ","),
                    format(info["corpus_entries"], ","),
                    format(info["num_anchors"], ","),
                    (info["index_bytes"] + info["meta_bytes"]) / (1024 * 1024),
                    info["elapsed_sec"],
                )
            )
        return 0

    if args.cmd == "check":
        if args.file == "-":
            text = sys.stdin.read()
        else:
            fp = pathlib.Path(args.file)
            if not fp.is_file():
                print("파일을 찾을 수 없어요: %s" % fp, file=sys.stderr)
                return 1
            text = fp.read_text(encoding="utf-8")
        res = check_text(root_p, text)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif not res["corpus_available"]:
            print(res["message"])
        else:
            print(
                "겹침(30자 이상): %d군데(최대 %d자, 흔한 말 %d) · 짧게 겹침 참고(20~29자): %d군데 · %dms"
                % (
                    res["overlap_count"],
                    res["max_overlap_chars"],
                    res["common_count"],
                    res["short_count"],
                    res["elapsed_ms"],
                )
            )
            for idx, m in enumerate(res["overlaps"], 1):
                src = m["source"]
                tag = " · ".join(str(x) for x in (src.get("company"), src.get("pass_year"), src.get("q_type")) if x)
                common = " [흔한 말]" if m["is_common"] else ""
                print("  %d) [%d:%d] %d자%s (%s)" % (idx, m["start"], m["end"], m["norm_len"], common, tag))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
