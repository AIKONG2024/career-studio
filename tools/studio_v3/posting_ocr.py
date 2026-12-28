#!/usr/bin/env python3
"""macOS Vision(한국어·영어) 기반 로컬 채용 공고 이미지 글자 읽기 도우미.

외부 전송이나 추가 패키지 설치 없이 macOS 기본 도구(`/usr/bin/osascript` + Vision/ImageIO/CoreImage)만
사용해 첨부되거나 수집된 채용 공고 이미지에서 글자를 읽는다.
"""
from difflib import SequenceMatcher
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MiB
MIN_DIMENSION = 16
MAX_SHORT_EDGE = 16384
MAX_LONG_EDGE = 40000
MAX_PIXELS = 40_000_000

MAX_SINGLE_EDGE = 3200
TILE_TRIGGER_HEIGHT = 2400
TILE_TRIGGER_ASPECT = 2.4
TILE_MIN_HEIGHT_FOR_ASPECT = 1400
TILE_MAX_WIDTH = 2400
MAX_TILES = 24

OCR_TIMEOUT_SECONDS = 30.0
CONCURRENCY_WAIT_SECONDS = 15.0
MAX_CONCURRENT_OCR = 2
MAX_STDOUT_BYTES = 4 * 1024 * 1024
MAX_OUTPUT_CHARS = 80_000

_OCR_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_OCR)

_SOF_MARKERS = frozenset({
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
})
_STANDALONE_JPEG_MARKERS = frozenset({0x00, 0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9})

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_JUNK_GLYPH_RE = re.compile(r"[\ue000-\uf8ff\ufffd]")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_NORM_COMPARE_RE = re.compile(r"[\s·•|:/\-_,.;()\[\]{}<>'\"`~!@#$%^&*+=?\\]+")

# macOS 기본 내장 osascript(JXA)로 실행하는 로컬 Vision OCR 스크립트.
# 인자는 셸 보간 없이 argv 로만 전달한다: [imagePath, maxTiles, softDeadlineMs]
_VISION_OCR_JXA = r"""
ObjC.import("Foundation");
ObjC.import("ImageIO");
ObjC.import("CoreGraphics");
ObjC.import("CoreImage");
ObjC.import("Vision");

var MIN_DIM = 16;
var MAX_SHORT = 16384;
var MAX_LONG = 40000;
var MAX_PIXELS = 40000000;
var MAX_SINGLE_EDGE = 3200;
var TILE_TRIGGER_H = 2400;
var TILE_TRIGGER_ASPECT = 2.4;
var TILE_MIN_H_ASPECT = 1400;
var TILE_MAX_W = 2400;

function hasAlphaInfo(alphaInfo) {
  // 1: PremultipliedLast, 2: PremultipliedFirst, 3: Last, 4: First
  return alphaInfo === 1 || alphaInfo === 2 || alphaInfo === 3 || alphaInfo === 4;
}

function selectLanguages(req) {
  var err = Ref();
  var langsObj = req.supportedRecognitionLanguagesAndReturnError(err);
  if (!langsObj || langsObj.isNil()) {
    return null;
  }
  var supported = [];
  for (var i = 0; i < langsObj.count; i++) {
    supported.push(ObjC.unwrap(langsObj.objectAtIndex(i)));
  }
  var ko = null;
  var en = null;
  for (var j = 0; j < supported.length; j++) {
    var code = supported[j];
    if (!ko && (code === "ko-KR" || code.indexOf("ko") === 0)) {
      ko = code;
    }
    if (!en && (code === "en-US" || code.indexOf("en") === 0)) {
      en = code;
    }
  }
  if (!ko) {
    return null;
  }
  return en ? [ko, en] : [ko];
}

function recognizeCGImage(cgImg, langs) {
  var req = $.VNRecognizeTextRequest.alloc.init;
  req.recognitionLevel = $.VNRequestTextRecognitionLevelAccurate;
  req.usesLanguageCorrection = true;
  req.recognitionLanguages = $(langs);

  var handler = $.VNImageRequestHandler.alloc.initWithCGImageOrientationOptions(cgImg, 1, $({}));
  var err = Ref();
  var ok = handler.performRequestsError($([req]), err);
  if (!ok) {
    return { ok: false, items: [] };
  }
  var items = [];
  var results = req.results;
  if (results && !results.isNil()) {
    for (var i = 0; i < results.count; i++) {
      var obs = results.objectAtIndex(i);
      var cands = obs.topCandidates(1);
      if (cands && !cands.isNil() && cands.count > 0) {
        var top = cands.objectAtIndex(0);
        var text = ObjC.unwrap(top.string);
        if (text && text.length > 0) {
          var bb = obs.boundingBox;
          items.push({
            text: text,
            conf: Number(top.confidence),
            x: Number(bb.origin.x),
            y: Number(bb.origin.y),
            w: Number(bb.size.width),
            h: Number(bb.size.height)
          });
        }
      }
    }
  }
  return { ok: true, items: items };
}

function compositeCI(ciImg, r, g, b) {
  var ext = ciImg.extent;
  var bgColor = $.CIColor.colorWithRedGreenBlueAlpha(r, g, b, 1.0);
  var bg = $.CIImage.imageWithColor(bgColor).imageByCroppingToRect(ext);
  return ciImg.imageByCompositingOverImage(bg);
}

function run(argv) {
  try {
    if (!argv || argv.length < 1) {
      return JSON.stringify({ ok: false, error_code: "bad_args" });
    }
    var imgPath = argv[0];
    var maxTiles = argv.length >= 2 ? parseInt(argv[1], 10) : 24;
    if (!(maxTiles >= 1 && maxTiles <= 64)) maxTiles = 24;
    var softBudgetMs = argv.length >= 3 ? parseInt(argv[2], 10) : 27000;
    if (!(softBudgetMs >= 1000)) softBudgetMs = 27000;
    var deadlineMs = Date.now() + softBudgetMs;

    var probeReq = $.VNRecognizeTextRequest.alloc.init;
    probeReq.recognitionLevel = $.VNRequestTextRecognitionLevelAccurate;
    var langs = selectLanguages(probeReq);
    if (!langs) {
      return JSON.stringify({ ok: false, error_code: "no_korean" });
    }

    var url = $.NSURL.fileURLWithPath(imgPath);
    var src = $.CGImageSourceCreateWithURL(url, null);
    if (!src) {
      return JSON.stringify({ ok: false, error_code: "decode_failed" });
    }
    var count = Number($.CGImageSourceGetCount(src));
    if (!(count >= 1)) {
      return JSON.stringify({ ok: false, error_code: "decode_failed" });
    }

    var propsRef = $.CGImageSourceCopyPropertiesAtIndex(src, 0, null);
    if (!propsRef) {
      return JSON.stringify({ ok: false, error_code: "decode_failed" });
    }
    var props = ObjC.deepUnwrap(ObjC.castRefToObject(propsRef));
    var rawW = Number((props && props.PixelWidth) || 0);
    var rawH = Number((props && props.PixelHeight) || 0);
    var rawOri = Number(
      (props && props.Orientation) ||
      (props && props["{TIFF}"] && props["{TIFF}"].Orientation) ||
      1
    );
    var ori = (rawOri >= 1 && rawOri <= 8) ? Math.floor(rawOri) : 1;

    if (!(rawW > 0 && rawH > 0)) {
      return JSON.stringify({ ok: false, error_code: "decode_failed" });
    }
    if (rawW < MIN_DIM || rawH < MIN_DIM) {
      return JSON.stringify({ ok: false, error_code: "dims_too_small" });
    }
    var shortEdge = Math.min(rawW, rawH);
    var longEdge = Math.max(rawW, rawH);
    if (shortEdge > MAX_SHORT || longEdge > MAX_LONG || (rawW * rawH) > MAX_PIXELS) {
      return JSON.stringify({ ok: false, error_code: "dims_exceeded" });
    }

    var swapped = (ori >= 5 && ori <= 8);
    var effW = swapped ? rawH : rawW;
    var effH = swapped ? rawW : rawH;

    var isTall = (effH > TILE_TRIGGER_H) || (effH > TILE_MIN_H_ASPECT && effH > effW * TILE_TRIGGER_ASPECT);
    var boxes = [];
    var tilesRun = 0;
    var failedTiles = 0;
    var truncated = "";
    var downscaled = false;

    if (!isTall) {
      var cgSingle = null;
      var alreadyOriented = false;
      if (Math.max(effW, effH) > MAX_SINGLE_EDGE) {
        var tOpts = $.NSMutableDictionary.dictionary;
        tOpts.setObjectForKey($(true), ObjC.castRefToObject($.kCGImageSourceCreateThumbnailFromImageAlways));
        tOpts.setObjectForKey($(true), ObjC.castRefToObject($.kCGImageSourceCreateThumbnailWithTransform));
        tOpts.setObjectForKey($(MAX_SINGLE_EDGE), ObjC.castRefToObject($.kCGImageSourceThumbnailMaxPixelSize));
        cgSingle = $.CGImageSourceCreateThumbnailAtIndex(src, 0, tOpts);
        alreadyOriented = true;
        downscaled = true;
      } else {
        cgSingle = $.CGImageSourceCreateImageAtIndex(src, 0, null);
      }
      if (!cgSingle) {
        return JSON.stringify({ ok: false, error_code: "decode_failed" });
      }
      var alphaSingle = hasAlphaInfo(Number($.CGImageGetAlphaInfo(cgSingle)));
      var workCG = cgSingle;
      var ciBaseSingle = null;
      var ciCtxSingle = null;
      if ((!alreadyOriented && ori !== 1) || alphaSingle) {
        ciBaseSingle = $.CIImage.imageWithCGImage(cgSingle);
        if (!alreadyOriented && ori !== 1) {
          ciBaseSingle = ciBaseSingle.imageByApplyingOrientation(ori);
        }
        ciCtxSingle = $.CIContext.contextWithOptions($({}));
        var prepared = alphaSingle ? compositeCI(ciBaseSingle, 1.0, 1.0, 1.0) : ciBaseSingle;
        workCG = ciCtxSingle.createCGImageFromRect(prepared, prepared.extent);
      }
      if (!workCG) {
        return JSON.stringify({ ok: false, error_code: "decode_failed" });
      }
      tilesRun = 1;
      var rec = recognizeCGImage(workCG, langs);
      if (rec.ok && rec.items.length === 0 && alphaSingle && ciBaseSingle && ciCtxSingle) {
        var darkPrep = compositeCI(ciBaseSingle, 0.12, 0.12, 0.12);
        var darkCG = ciCtxSingle.createCGImageFromRect(darkPrep, darkPrep.extent);
        if (darkCG) {
          var recDark = recognizeCGImage(darkCG, langs);
          if (recDark.ok && recDark.items.length > 0) {
            rec = recDark;
          }
        }
      }
      if (!rec.ok) {
        return JSON.stringify({ ok: false, error_code: "ocr_failed" });
      }
      for (var k = 0; k < rec.items.length; k++) {
        var it = rec.items[k];
        boxes.push({
          text: it.text,
          conf: it.conf,
          x0: it.x * effW,
          x1: (it.x + it.w) * effW,
          y0: (1.0 - (it.y + it.h)) * effH,
          y1: (1.0 - it.y) * effH,
          tile: 0,
          clipped: false
        });
      }
    } else {
      var cgFull = $.CGImageSourceCreateImageAtIndex(src, 0, null);
      if (!cgFull) {
        return JSON.stringify({ ok: false, error_code: "decode_failed" });
      }
      var hasAlpha = hasAlphaInfo(Number($.CGImageGetAlphaInfo(cgFull)));
      var scale = effW > TILE_MAX_W ? (TILE_MAX_W / effW) : 1.0;
      if (scale < 1.0) downscaled = true;

      var useDirectCG = (ori === 1 && !hasAlpha && scale === 1.0);
      var ciBase = null;
      var ciExt = null;
      var ciCtx = null;
      if (!useDirectCG) {
        ciBase = $.CIImage.imageWithCGImage(cgFull);
        if (ori !== 1) {
          ciBase = ciBase.imageByApplyingOrientation(ori);
        }
        ciExt = ciBase.extent;
        ciCtx = $.CIContext.contextWithOptions($({}));
      }

      var tileH = Math.min(Math.max(Math.round(effW * 1.6), 1400), 2200);
      if (tileH > effH) tileH = effH;
      var overlap = Math.min(Math.max(Math.round(tileH * 0.14), 180), 320);
      if (overlap >= tileH) overlap = Math.floor(tileH / 4);
      var step = Math.max(tileH - overlap, 400);

      var yTop = 0;
      var tileIdx = 0;
      while (yTop < effH) {
        if (tileIdx >= maxTiles) {
          truncated = "max_tiles";
          break;
        }
        if (tileIdx > 0 && Date.now() >= deadlineMs) {
          truncated = "timeout";
          break;
        }
        var sh = Math.min(tileH, effH - yTop);
        var tileCG = null;
        if (useDirectCG) {
          tileCG = $.CGImageCreateWithImageInRect(cgFull, $.CGRectMake(0, yTop, effW, sh));
        } else {
          var ciY = Number(ciExt.origin.y) + Number(ciExt.size.height) - (yTop + sh);
          var cropRect = $.CGRectMake(Number(ciExt.origin.x), ciY, Number(ciExt.size.width), sh);
          var tileCI = ciBase.imageByCroppingToRect(cropRect);
          if (hasAlpha) {
            tileCI = compositeCI(tileCI, 1.0, 1.0, 1.0);
          }
          if (scale < 1.0) {
            tileCI = tileCI.imageByApplyingTransform($.CGAffineTransformMakeScale(scale, scale));
          }
          tileCG = ciCtx.createCGImageFromRect(tileCI, tileCI.extent);
        }
        tilesRun += 1;
        if (!tileCG) {
          failedTiles += 1;
        } else {
          var trec = recognizeCGImage(tileCG, langs);
          if (!trec.ok) {
            failedTiles += 1;
          } else {
            for (var m = 0; m < trec.items.length; m++) {
              var tit = trec.items[m];
              var localTop = (1.0 - (tit.y + tit.h)) * sh;
              var localBot = (1.0 - tit.y) * sh;
              var clipped = (yTop > 0 && localTop < 4.0) || ((yTop + sh) < effH && localBot > (sh - 4.0));
              boxes.push({
                text: tit.text,
                conf: tit.conf,
                x0: tit.x * effW,
                x1: (tit.x + tit.w) * effW,
                y0: yTop + localTop,
                y1: yTop + localBot,
                tile: tileIdx,
                clipped: clipped
              });
            }
          }
        }
        tileIdx += 1;
        if ((yTop + sh) >= effH) {
          break;
        }
        var nextY = yTop + step;
        if (nextY >= effH) {
          break;
        }
        if ((effH - nextY) < Math.min(overlap, Math.floor(tileH / 3))) {
          nextY = Math.max(yTop + 1, effH - tileH);
        }
        yTop = nextY;
      }
      if (tilesRun > 0 && failedTiles >= tilesRun) {
        return JSON.stringify({ ok: false, error_code: "ocr_failed" });
      }
    }

    return JSON.stringify({
      ok: true,
      width: effW,
      height: effH,
      orientation: ori,
      tiles: tilesRun,
      truncated: truncated,
      failed_tiles: failedTiles,
      downscaled: downscaled,
      boxes: boxes
    });
  } catch (e) {
    return JSON.stringify({ ok: false, error_code: "runtime_error" });
  }
}
"""


def _is_macos() -> bool:
    return sys.platform == "darwin"


def _find_osascript() -> Optional[str]:
    builtin = "/usr/bin/osascript"
    if os.path.isfile(builtin) and os.access(builtin, os.X_OK):
        return builtin
    return shutil.which("osascript")


def _parse_png_dims(raw: bytes) -> Tuple[int, int]:
    if len(raw) < 26 or raw[8:12] != b"\x00\x00\x00\x0d" or raw[12:16] != b"IHDR":
        raise ValueError("손상되었거나 읽을 수 없는 PNG 이미지예요.")
    w, h = struct.unpack(">II", raw[16:24])
    bit_depth = raw[24]
    color_type = raw[25]
    if bit_depth not in (1, 2, 4, 8, 16) or color_type not in (0, 2, 3, 4, 6):
        raise ValueError("손상되었거나 읽을 수 없는 PNG 이미지예요.")
    return w, h


def _parse_gif_dims(raw: bytes) -> Tuple[int, int]:
    if len(raw) < 10:
        raise ValueError("손상되었거나 읽을 수 없는 GIF 이미지예요.")
    w, h = struct.unpack("<HH", raw[6:10])
    return w, h


def _parse_webp_dims(raw: bytes) -> Tuple[int, int]:
    if len(raw) < 25:
        raise ValueError("손상되었거나 읽을 수 없는 WEBP 이미지예요.")
    riff_size = struct.unpack("<I", raw[4:8])[0]
    if riff_size < 12:
        raise ValueError("손상되었거나 읽을 수 없는 WEBP 이미지예요.")
    chunk = raw[12:16]
    if chunk == b"VP8 ":
        # 손실 WebP 키프레임 동기 코드(0x9d 0x01 0x2a)
        if len(raw) < 30 or (raw[20] & 0x01) != 0 or raw[23:26] != b"\x9d\x01\x2a":
            raise ValueError("손상되었거나 읽을 수 없는 WEBP 이미지예요.")
        w = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
        return w, h
    if chunk == b"VP8L":
        if raw[20] != 0x2F:
            raise ValueError("손상되었거나 읽을 수 없는 WEBP 이미지예요.")
        bits = struct.unpack("<I", raw[21:25])[0]
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return w, h
    if chunk == b"VP8X":
        if len(raw) < 30:
            raise ValueError("손상되었거나 읽을 수 없는 WEBP 이미지예요.")
        w = 1 + int.from_bytes(raw[24:27], "little")
        h = 1 + int.from_bytes(raw[27:30], "little")
        return w, h
    raise ValueError("손상되었거나 지원하지 않는 WEBP 이미지예요.")


def _parse_jpeg_dims(raw: bytes) -> Tuple[int, int]:
    n = len(raw)
    if n < 12 or raw[:2] != b"\xff\xd8":
        raise ValueError("손상되었거나 읽을 수 없는 JPG 이미지예요.")
    i = 2
    steps = 0
    while i < n and steps < 4096:
        steps += 1
        if raw[i] != 0xFF:
            raise ValueError("손상되었거나 읽을 수 없는 JPG 이미지예요.")
        while i < n and raw[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = raw[i]
        i += 1
        if marker in _STANDALONE_JPEG_MARKERS:
            if marker == 0xD9:
                break
            continue
        if marker == 0xDA:  # SOS: 스캔 데이터 시작
            break
        if i + 2 > n:
            raise ValueError("손상되었거나 읽을 수 없는 JPG 이미지예요.")
        seg_len = struct.unpack(">H", raw[i:i + 2])[0]
        if seg_len < 2 or i + seg_len > n:
            raise ValueError("손상되었거나 읽을 수 없는 JPG 이미지예요.")
        if marker in _SOF_MARKERS:
            if seg_len < 7:
                raise ValueError("손상되었거나 읽을 수 없는 JPG 이미지예요.")
            h, w = struct.unpack(">HH", raw[i + 3:i + 7])
            return w, h
        i += seg_len
    raise ValueError("손상되었거나 크기 정보를 찾을 수 없는 JPG 이미지예요.")


def _validate_dimensions(width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise ValueError("이미지 크기 정보를 읽지 못했어요. 파일이 손상되었는지 확인해 주세요.")
    if width < MIN_DIMENSION or height < MIN_DIMENSION:
        raise ValueError("이미지 크기가 너무 작아 글자를 읽을 수 없어요.")
    short_edge = min(width, height)
    long_edge = max(width, height)
    if short_edge > MAX_SHORT_EDGE or long_edge > MAX_LONG_EDGE or (width * height) > MAX_PIXELS:
        raise ValueError("이미지 해상도가 너무 커서 처리할 수 없어요. 크기를 줄이거나 나눠서 올려 주세요.")


def inspect_image_bytes(raw: bytes) -> Dict[str, Any]:
    """실제 매직바이트, 용량, 헤더 해상도와 총 픽셀 수를 디코딩 전에 검증한다."""
    if isinstance(raw, (bytearray, memoryview)):
        raw = bytes(raw)
    if not isinstance(raw, bytes):
        raise ValueError("이미지 데이터를 확인하지 못했어요.")
    if not raw:
        raise ValueError("비어 있는 이미지예요. 공고 이미지를 다시 선택해 주세요.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("이미지 크기가 8MB를 넘어요. 용량을 줄이거나 나눠서 올려 주세요.")

    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, ext = "image/png", ".png"
        w, h = _parse_png_dims(raw)
    elif raw.startswith(b"\xff\xd8\xff"):
        mime, ext = "image/jpeg", ".jpg"
        w, h = _parse_jpeg_dims(raw)
    elif len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime, ext = "image/webp", ".webp"
        w, h = _parse_webp_dims(raw)
    elif raw.startswith((b"GIF87a", b"GIF89a")):
        mime, ext = "image/gif", ".gif"
        w, h = _parse_gif_dims(raw)
    else:
        raise ValueError("PNG, JPG, WEBP, GIF 형식의 이미지만 읽을 수 있어요.")

    _validate_dimensions(w, h)
    return {"mime": mime, "ext": ext, "width": w, "height": h, "size": len(raw)}


def _terminate_process_group(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        proc.wait(timeout=0.5)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        pass


def _run_vision_ocr(raw: bytes, ext: str, timeout: float = OCR_TIMEOUT_SECONDS) -> Dict[str, Any]:
    """macOS 기본 osascript(JXA)로 로컬 Vision OCR을 실행하고 임시 파일을 즉시 지운다."""
    osascript_bin = _find_osascript()
    if not osascript_bin:
        raise ValueError("이 Mac에서 이미지 글자 읽기 도구를 찾지 못했어요.")

    timeout_sec = max(1.0, float(timeout))
    soft_budget_ms = max(1000, int((timeout_sec - 2.0) * 1000))

    if not _OCR_SEMAPHORE.acquire(timeout=CONCURRENCY_WAIT_SECONDS):
        raise ValueError("지금 다른 이미지를 읽는 중이에요. 잠시 뒤 다시 시도해 주세요.")

    tmp_dir = None
    proc = None
    try:
        tmp_dir = tempfile.mkdtemp(prefix="studio-ocr-")
        try:
            os.chmod(tmp_dir, 0o700)
        except OSError:
            pass
        img_path = os.path.join(tmp_dir, "image" + ext)
        fd = os.open(img_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            fp = os.fdopen(fd, "wb")
        except Exception:
            os.close(fd)
            raise
        with fp:
            fp.write(raw)

        cmd = [osascript_bin, "-l", "JavaScript", "-", img_path, str(MAX_TILES), str(soft_budget_ms)]
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                close_fds=True,
            )
        except OSError:
            raise ValueError("이 Mac에서 이미지 글자 읽기 도구를 실행하지 못했어요.")

        try:
            stdout, _stderr = proc.communicate(
                input=_VISION_OCR_JXA.encode("utf-8"),
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            _terminate_process_group(proc)
            raise ValueError("이미지 글자를 읽는 데 시간이 너무 오래 걸렸어요. 이미지를 나누거나 해상도를 줄여 다시 올려 주세요.")
        except BaseException:
            _terminate_process_group(proc)
            raise

        if len(stdout or b"") > MAX_STDOUT_BYTES:
            raise ValueError("이미지에서 읽은 결과가 너무 커서 처리할 수 없어요. 이미지를 나눠서 올려 주세요.")

        raw_out = (stdout or b"").decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 or not raw_out:
            raise ValueError("이미지를 읽는 중 오류가 났어요. 파일이 손상되었는지 확인해 주세요.")

        try:
            payload = json.loads(raw_out)
        except json.JSONDecodeError:
            raise ValueError("이미지를 읽는 중 오류가 났어요. 다시 시도해 주세요.")

        if not isinstance(payload, dict):
            raise ValueError("이미지를 읽는 중 오류가 났어요. 다시 시도해 주세요.")
        return payload
    finally:
        if proc is not None and proc.poll() is None:
            _terminate_process_group(proc)
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        _OCR_SEMAPHORE.release()


def _clean_box_text(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or ""))
    s = _CONTROL_RE.sub(" ", s)
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    if not s:
        return ""
    if len(_JUNK_GLYPH_RE.findall(s)) > len(s) * 0.35:
        return ""
    return s


def _norm_compare(text: str) -> str:
    return _NORM_COMPARE_RE.sub("", text).lower()


def _overlap_ratio(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = min(a1, b1) - max(a0, b0)
    if inter <= 0.0:
        return 0.0
    denom = min(max(a1 - a0, 1e-6), max(b1 - b0, 1e-6))
    return inter / denom


def _is_duplicate_overlap(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    if a["tile"] == b["tile"]:
        return False
    y_ov = _overlap_ratio(a["y0"], a["y1"], b["y0"], b["y1"])
    yc_diff = abs(a["yc"] - b["yc"])
    max_h = max(a["h"], b["h"])
    if y_ov < 0.45 and yc_diff > max(max_h * 0.60, 6.0):
        return False

    x_ov = _overlap_ratio(a["x0"], a["x1"], b["x0"], b["x1"])
    xc_diff = abs(a["xc"] - b["xc"])
    max_w = max(a["w"], b["w"])
    if x_ov < 0.30 and xc_diff > max(max_w * 0.45, 16.0):
        return False

    na, nb = a["norm"], b["norm"]
    if not na or not nb:
        return a["text"] == b["text"]
    if na == nb:
        return True
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if shorter in longer and (len(shorter) / max(len(longer), 1)) >= 0.55:
        return True
    return SequenceMatcher(None, na, nb).ratio() >= 0.72


def _dedupe_tile_boxes(boxes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # 온전한(잘리지 않은) 긴 텍스트, 높은 신뢰도 순으로 우선 유지
    ranked = sorted(
        boxes,
        key=lambda b: (not b["clipped"], len(b["norm"]), b["conf"], -b["tile"]),
        reverse=True,
    )
    kept: List[Dict[str, Any]] = []
    for cand in ranked:
        if any(_is_duplicate_overlap(cand, prev) for prev in kept):
            continue
        kept.append(cand)
    return kept


def _group_into_rows(boxes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = sorted(boxes, key=lambda b: (b["yc"], b["x0"]))
    rows: List[Dict[str, Any]] = []

    for box in ordered:
        best_row = None
        best_dist = float("inf")
        for row in rows:
            ref_h = min(box["h"], row["h"])
            y_ov = _overlap_ratio(box["y0"], box["y1"], row["y0"], row["y1"])
            yc_diff = abs(box["yc"] - row["yc"])
            if y_ov < 0.45 and yc_diff > max(ref_h * 0.55, 6.0):
                continue
            # 같은 X 구간에 세로로 쌓인 두 줄은 한 표의 다른 줄로 유지
            if any(_overlap_ratio(box["x0"], box["x1"], other["x0"], other["x1"]) >= 0.45 for other in row["boxes"]):
                continue
            if yc_diff < best_dist:
                best_dist = yc_diff
                best_row = row

        if best_row is None:
            rows.append({
                "boxes": [box],
                "y0": box["y0"],
                "y1": box["y1"],
                "yc": box["yc"],
                "h": box["h"],
            })
        else:
            best_row["boxes"].append(box)
            bs = best_row["boxes"]
            hs = sorted(b["h"] for b in bs)
            best_row["h"] = hs[len(hs) // 2]
            best_row["yc"] = sum(b["yc"] for b in bs) / len(bs)
            best_row["y0"] = sum(b["y0"] for b in bs) / len(bs)
            best_row["y1"] = sum(b["y1"] for b in bs) / len(bs)

    rows.sort(key=lambda r: (r["yc"], min(b["x0"] for b in r["boxes"])))
    return rows


def _format_row(row_boxes: List[Dict[str, Any]], image_w: float) -> str:
    cells = sorted(row_boxes, key=lambda b: b["x0"])
    if not cells:
        return ""
    hs = sorted(c["h"] for c in cells)
    median_h = hs[len(hs) // 2]
    char_w = max(median_h * 0.65, 8.0)
    col_gap_threshold = max(char_w * 2.2, image_w * 0.045)

    parts = [cells[0]["text"]]
    for prev, curr in zip(cells, cells[1:]):
        gap = curr["x0"] - prev["x1"]
        sep = " | " if gap >= col_gap_threshold else " "
        parts.append(sep + curr["text"])
    return "".join(parts).strip()


def assemble_ocr_text(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Vision OCR 원시 박스 응답을 읽기 순서와 표 행 구조를 살린 텍스트와 경고 목록으로 정리한다."""
    if not payload.get("ok"):
        code = str(payload.get("error_code") or "")
        if code == "no_korean":
            raise ValueError("이 Mac의 시스템 버전에서는 한국어 이미지 글자 읽기를 지원하지 않아요. macOS 13 이상에서 다시 시도하거나 내용을 붙여 넣어 주세요.")
        if code == "dims_too_small":
            raise ValueError("이미지 크기가 너무 작아 글자를 읽을 수 없어요.")
        if code == "dims_exceeded":
            raise ValueError("이미지 해상도가 너무 커서 처리할 수 없어요. 크기를 줄이거나 나눠서 올려 주세요.")
        if code == "decode_failed":
            raise ValueError("이미지를 열지 못했어요. 파일이 손상되었는지 확인해 주세요.")
        raise ValueError("이미지에서 글자를 읽는 중 오류가 났어요. 다른 이미지로 다시 시도해 주세요.")

    image_w = max(float(payload.get("width") or 1.0), 1.0)
    raw_boxes = payload.get("boxes") or []
    cleaned: List[Dict[str, Any]] = []
    for item in raw_boxes:
        if not isinstance(item, dict):
            continue
        text = _clean_box_text(item.get("text", ""))
        if not text:
            continue
        try:
            x0 = float(item.get("x0", 0.0))
            x1 = float(item.get("x1", x0))
            y0 = float(item.get("y0", 0.0))
            y1 = float(item.get("y1", y0))
            conf = float(item.get("conf", 0.0))
            tile = int(item.get("tile", 0))
            clipped = bool(item.get("clipped", False))
        except (TypeError, ValueError):
            continue
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        w = max(x1 - x0, 1.0)
        h = max(y1 - y0, 1.0)
        cleaned.append({
            "text": text,
            "norm": _norm_compare(text),
            "conf": max(0.0, min(1.0, conf)),
            "x0": x0,
            "x1": x0 + w,
            "y0": y0,
            "y1": y0 + h,
            "w": w,
            "h": h,
            "xc": x0 + w * 0.5,
            "yc": y0 + h * 0.5,
            "tile": tile,
            "clipped": clipped,
        })

    tiles = int(payload.get("tiles") or 1)
    if tiles > 1 and len(cleaned) > 1:
        cleaned = _dedupe_tile_boxes(cleaned)

    if not cleaned:
        raise ValueError("이미지에서 읽을 수 있는 글자를 찾지 못했어요. 글자가 또렷한 이미지인지 확인해 주세요.")

    rows = _group_into_rows(cleaned)
    lines: List[str] = []
    prev_row = None
    for row in rows:
        line = _format_row(row["boxes"], image_w)
        if not line:
            continue
        if prev_row is not None:
            v_gap = row["y0"] - prev_row["y1"]
            ref_h = max(prev_row["h"], row["h"])
            if v_gap > max(ref_h * 1.35, 18.0) and lines and lines[-1] != "":
                lines.append("")
        lines.append(line)
        prev_row = row

    text = "\n".join(lines).strip()
    if not text:
        raise ValueError("이미지에서 읽을 수 있는 글자를 찾지 못했어요. 글자가 또렷한 이미지인지 확인해 주세요.")

    warnings: List[str] = []
    truncated = str(payload.get("truncated") or "")
    if truncated == "max_tiles":
        warnings.append("이미지가 매우 길어 앞부분 일부 구간만 읽었어요. 이미지를 나눠 올리면 전체를 읽을 수 있어요.")
    elif truncated == "timeout":
        warnings.append("이미지 처리 시간이 부족해 앞부분 일부 구간만 읽었어요.")

    failed_tiles = int(payload.get("failed_tiles") or 0)
    if failed_tiles > 0:
        warnings.append("이미지의 일부 구간을 읽지 못해 누락된 내용이 있을 수 있어요.")

    if len(cleaned) >= 3:
        avg_conf = sum(b["conf"] for b in cleaned) / len(cleaned)
        if avg_conf < 0.45:
            warnings.append("이미지 해상도나 글자 선명도가 낮아 오인식된 글자가 있을 수 있어요.")

    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS].rstrip()
        warnings.append("추출된 글자가 매우 많아 앞부분 일부만 담았어요.")

    return {"text": text, "warnings": warnings}


def read_image(raw: bytes) -> Dict[str, Any]:
    """채용 공고 이미지 바이트에서 로컬 macOS Vision OCR로 텍스트를 읽는다.

    성공 시 ``{"text": str, "warnings": list[str]}`` 를 돌려준다.
    잘못된 입력, 크기·해상도 초과, 미지원 OS, 손상·무텍스트 이미지, 시간 초과 시
    짧고 친절한 한국어 메시지와 함께 ``ValueError`` 를 발생시킨다.
    """
    info = inspect_image_bytes(raw)
    if not _is_macos():
        raise ValueError("이미지 글자 읽기는 현재 Mac에서만 지원해요. 공고 내용을 복사해 붙여 넣어 주세요.")
    payload = _run_vision_ocr(bytes(raw), info["ext"], timeout=OCR_TIMEOUT_SECONDS)
    return assemble_ocr_text(payload)
