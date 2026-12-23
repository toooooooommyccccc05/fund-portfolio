"""HTTP 請求：隨機延遲、合理的 User-Agent、429/5xx 指數退避重試。

預設用 requests。若網站的防機器人機制擋下 requests（常見為 403 或 "Access Denied" 頁），
可加 --engine playwright 改用真的瀏覽器發請求（需另外安裝 playwright）。
"""
from __future__ import annotations

import logging
import random
import time
from urllib.parse import urljoin

import requests

import config

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class BlockedError(RuntimeError):
    """網站拒絕存取（防機器人機制），重試也沒用。"""


class FetchError(RuntimeError):
    pass


def _looks_blocked(status: int, text: str) -> bool:
    if status == 403:
        return True
    head = text[:3000]
    return "Access Denied" in head and "Reference #" in head


class Fetcher:
    def __init__(self, delay_range=config.DELAY_RANGE, max_retries=config.MAX_RETRIES):
        self.delay_range = delay_range
        self.max_retries = max_retries
        self._last = 0.0
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.USER_AGENT,
            "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        })

    def _sleep(self):
        lo, hi = self.delay_range
        wait = random.uniform(lo, hi) - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)

    def _do(self, url: str) -> tuple[int, str, str]:
        r = self.session.get(url, timeout=config.TIMEOUT)
        r.encoding = "utf-8"
        return r.status_code, r.text, r.headers.get("content-type", "")

    def get(self, url: str) -> str:
        url = urljoin(config.BASE_URL, url)
        attempt = 0
        while True:
            self._sleep()
            try:
                status, text, _ = self._do(url)
                err = None
            except Exception as e:  # 連線錯誤、逾時
                status, text, err = None, "", e
            finally:
                self._last = time.monotonic()

            if status == 200:
                if _looks_blocked(status, text):
                    raise BlockedError(f"被網站擋下（Access Denied）：{url}")
                return text.lstrip("﻿")
            if status is not None and _looks_blocked(status, text):
                raise BlockedError(f"HTTP {status}，被網站擋下：{url}")
            retryable = err is not None or status in RETRY_STATUS
            if not retryable or attempt >= self.max_retries:
                raise FetchError(f"HTTP {status or err}：{url}")
            attempt += 1
            backoff = config.BACKOFF_BASE * 2 ** (attempt - 1) + random.random()
            log.warning("HTTP %s，%.1f 秒後重試（第 %d/%d 次）：%s",
                        status or err, backoff, attempt, self.max_retries, url)
            time.sleep(backoff)

    def close(self):
        self.session.close()


class PlaywrightFetcher(Fetcher):
    """用 Chromium 的 request context 發請求（與瀏覽器共用 cookie）。"""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from playwright.sync_api import sync_playwright  # 延遲匯入：沒用到就不必安裝

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._ctx = self._browser.new_context(user_agent=config.USER_AGENT, locale="zh-TW")
        page = self._ctx.new_page()
        # 先開一頁讓瀏覽器取得網站 cookie
        page.goto(config.BASE_URL + "/tw/products/products-list", wait_until="domcontentloaded",
                  timeout=config.TIMEOUT * 1000)
        page.wait_for_timeout(3000)
        page.close()

    def _do(self, url):
        r = self._ctx.request.get(url, timeout=config.TIMEOUT * 1000)
        body = r.body().decode("utf-8", errors="replace")
        return r.status, body, r.headers.get("content-type", "")

    def close(self):
        try:
            self._ctx.close()
            self._browser.close()
        finally:
            self._pw.stop()
