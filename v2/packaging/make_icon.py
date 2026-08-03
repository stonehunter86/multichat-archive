# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
r"""
make_icon.py · app-icon.svg → app.ico(B3,.ico 派生,拍板甲案)
================================================================================
零新依赖零联网:栅格化交给项目自己的 WebView2(隐窗 canvas 绘制,SVG 经
data: URI 喂入——data: 不污染 canvas,file:// 才会),ICO 容器纯标准库手包
(Vista+ 支持 PNG 条目;容器头是二进制结构非自由文本,不在「官方序列化器」
纪律射程内,逐字段按 ICONDIR/ICONDIRENTRY 规格写)。
产物(本目录):app-icon-256/48/32/16.png + app.ico。
★ 留人工闸(Stone 2026-07-11):256 档 PNG 须肉眼过一眼(无糊边/截断)再算收货;
  不合格改参重跑,本脚本可重跑幂等(整文件覆写)。
"""
import base64
import json
import struct
import sys
import time
from pathlib import Path

import webview

HERE = Path(__file__).resolve().parent
SVG = HERE.parent / "web" / "assets" / "app-icon.svg"
SIZES = [256, 48, 32, 16]
OUT_ICO = HERE / "app.ico"


def rasterize():
    svg_b64 = base64.b64encode(SVG.read_bytes()).decode("ascii")
    win = webview.create_window("make-icon", html="<html><body></body></html>",
                                width=320, height=200, hidden=True)
    result = {}

    def worker(w):
        try:
            w.evaluate_js(
                "window.__ICONS=null;"
                "(function(){var img=new Image();"
                "img.onload=function(){var o={};"
                + json.dumps(SIZES) +
                ".forEach(function(s){var c=document.createElement('canvas');"
                "c.width=s;c.height=s;var x=c.getContext('2d');"
                "x.imageSmoothingEnabled=true;x.imageSmoothingQuality='high';"
                "x.drawImage(img,0,0,s,s);o[s]=c.toDataURL('image/png');});"
                "window.__ICONS=o;};"
                "img.onerror=function(){window.__ICONS={error:1};};"
                "img.src='data:image/svg+xml;base64," + svg_b64 + "';})()")
            deadline = time.time() + 20
            raw = None
            while time.time() < deadline:
                raw = w.evaluate_js("window.__ICONS&&JSON.stringify(window.__ICONS)")
                if raw:
                    break
                time.sleep(0.05)
            result["icons"] = json.loads(raw) if raw else None
        finally:
            w.destroy()

    webview.start(worker, win, http_server=False)
    icons = result.get("icons")
    if not icons or icons.get("error"):
        raise RuntimeError("SVG 栅格化失败: " + repr(icons))
    pngs = {}
    for s in SIZES:
        data_url = icons[str(s)]
        assert data_url.startswith("data:image/png;base64,"), data_url[:40]
        pngs[s] = base64.b64decode(data_url.split(",", 1)[1])
    return pngs


def pack_ico(pngs):
    """ICO 容器:ICONDIR(6B) + N×ICONDIRENTRY(16B) + PNG 原始字节串接。"""
    entries, blobs = b"", b""
    offset = 6 + 16 * len(pngs)
    for s in SIZES:
        data = pngs[s]
        entries += struct.pack("<BBBBHHII",
                               0 if s >= 256 else s,   # 宽(0 表 256)
                               0 if s >= 256 else s,   # 高
                               0, 0,                   # 色数(PNG 置 0)/保留
                               1, 32,                  # 平面/位深(惯例值)
                               len(data), offset)
        blobs += data
        offset += len(data)
    return struct.pack("<HHH", 0, 1, len(pngs)) + entries + blobs


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pngs = rasterize()
    for s, data in pngs.items():
        p = HERE / f"app-icon-{s}.png"
        p.write_bytes(data)
        print(f"PNG {s}px -> {p.name} ({len(data)} bytes)")
    OUT_ICO.write_bytes(pack_ico(pngs))
    print(f"ICO -> {OUT_ICO.name} ({OUT_ICO.stat().st_size} bytes, "
          f"{len(SIZES)} entries)")
    print("★ 留人工:app-icon-256.png 肉眼过一眼(糊边/截断)再算收货")


if __name__ == "__main__":
    main()
