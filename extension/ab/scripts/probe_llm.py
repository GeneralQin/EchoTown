"""T2：只用标准库探测兼容 Chat Completions 的接口，不保存配置值或回答正文。

组长先在当前进程可继承的环境中配置 ECHO_LLM_BASE_URL、ECHO_LLM_KEY、
ECHO_LLM_MODEL。默认最多发出 62 次请求，不重试，硬上限 100 次。
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import socket
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


REQUIRED = ("ECHO_LLM_BASE_URL", "ECHO_LLM_KEY", "ECHO_LLM_MODEL")
PLANNED = 62  # 单次 1 + 并发 10 + 连续 30 + 流式 1 + 中文 JSON 20。
JSON_PROMPT = (
    '只输出一个 JSON 对象，不要 Markdown。字段必须且只能是：'
    '"事件"（字符串，值为"归还钱袋"）、"判断"（非空中文字符串）、'
    '"可信度"（0 到 1 之间的数字，不要字符串）。'
)


def request_headers(key: str, *, stream: bool = False) -> dict[str, str]:
    return {
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "User-Agent": "EchoTown/1.0",
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 不向重定向目标转发认证头。
        return None


def validate_json(text: str) -> tuple[bool, bool]:
    """分别返回严格 JSON 可解析、满足本次中文字段约束。"""
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return False, False
    valid = (
        isinstance(value, dict)
        and set(value) == {"事件", "判断", "可信度"}
        and value.get("事件") == "归还钱袋"
        and isinstance(value.get("判断"), str)
        and any("\u4e00" <= ch <= "\u9fff" for ch in value["判断"])
        and type(value.get("可信度")) in (int, float)
        and math.isfinite(value["可信度"])
        and 0 <= value["可信度"] <= 1
    )
    return True, valid


def endpoint_from_base(base: str) -> str:
    parsed = urllib.parse.urlsplit(base.strip())
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("invalid_base_url")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("credentials_or_query_in_base_url")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("https_required")
    path = parsed.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    # 不自行猜测或补上 /v1；BASE_URL 应由组长给出完整 API 根路径。
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


class Probe:
    def __init__(self, endpoint: str, key: str, model: str, timeout: float, max_calls: int):
        self.endpoint, self.key, self.model = endpoint, key, model
        self.timeout, self.max_calls = timeout, min(max_calls, 100)
        self.count = 0
        self.lock = threading.Lock()

    def call(self, group: str, index: int, stream: bool = False) -> dict:
        row = {"group": group, "index": index, "ok": False, "category": "unknown", "http": None}
        with self.lock:
            if self.count >= self.max_calls:
                row.update(category="call_budget", elapsed=0.0)
                return row
            self.count += 1
        started = time.perf_counter()
        try:
            body = {
                "model": self.model,
                "messages": [{"role": "user", "content": JSON_PROMPT if group == "json" else "请只用中文回答：你好。"}],
                "max_tokens": 128,
                "stream": stream,
            }
            req = urllib.request.Request(
                self.endpoint,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=request_headers(self.key, stream=stream),
                method="POST",
            )
            # 每次独立 opener，默认不自动重试；不输出异常正文、请求头或回答。
            opener = urllib.request.build_opener(NoRedirect())
            with opener.open(req, timeout=self.timeout) as response:
                row["http"] = response.status
                if stream:
                    self._read_stream(response, row, started)
                else:
                    raw = response.read(1024 * 1024 + 1)
                    if len(raw) > 1024 * 1024:
                        raise ValueError("response_too_large")
                    payload = json.loads(raw)
                    content = payload["choices"][0]["message"]["content"]
                    if not isinstance(content, str) or not content.strip():
                        raise ValueError("empty_or_nontext_response")
                    row.update(ok=True, category="ok")
                    if group == "json":
                        row["json_parsed"], row["schema_valid"] = validate_json(content)
                        if not row["schema_valid"]:
                            row.update(ok=False, category="format")
        except urllib.error.HTTPError as exc:
            code = exc.code
            row.update(http=code, category=("authentication" if code in (401, 403) else
                       "rate_limit" if code == 429 else "server" if code >= 500 else
                       "redirect_refused" if 300 <= code < 400 else "http_error"))
            exc.close()
        except (TimeoutError, socket.timeout):
            row["category"] = "timeout"
        except urllib.error.URLError as exc:
            row["category"] = "timeout" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "network"
        except (ValueError, KeyError, IndexError, TypeError, UnicodeError):
            row["category"] = "format"
        except OSError:
            row["category"] = "network"
        except Exception:
            # 即使意外异常内含凭据，也不记录异常文本或 traceback。
            row["category"] = "unexpected"
        row["elapsed"] = round(time.perf_counter() - started, 4)
        return row

    def _read_stream(self, response, row: dict, started: float) -> None:
        if "text/event-stream" not in response.headers.get("Content-Type", "").lower():
            row["category"] = "stream_unsupported"
            return
        saw_content, finished, total_bytes = False, False, 0
        while True:
            if time.perf_counter() - started > self.timeout:
                raise TimeoutError()
            raw = response.readline(65537)
            if not raw:
                break
            total_bytes += len(raw)
            if len(raw) > 65536 or total_bytes > 1024 * 1024:
                raise ValueError("stream_too_large")
            line = raw.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            payload = json.loads(data)
            for choice in payload.get("choices", []):
                content = choice.get("delta", {}).get("content")
                if isinstance(content, str) and content:
                    if not saw_content:
                        row["first_token_seconds"] = round(time.perf_counter() - started, 4)
                    saw_content = True
                if choice.get("finish_reason") is not None:
                    finished = True
        row.update(ok=saw_content and finished, category="ok" if saw_content and finished else "stream_incomplete")


def metrics(rows: list[dict]) -> str:
    if not rows:
        return "未执行（不把未执行算作 0% 失败）"
    success = [r for r in rows if r["ok"]]
    result = f"成功 {len(success)}/{len(rows)}；失败率 {(1 - len(success) / len(rows)):.1%}"
    if success:
        values = sorted(r["elapsed"] for r in success)
        p95 = values[max(0, math.ceil(len(values) * 0.95) - 1)]
        result += f"；成功均值 {statistics.mean(values):.3f}s；P95 {p95:.3f}s"
    errors = Counter(r["category"] for r in rows if not r["ok"])
    if errors:
        result += "；错误分类 " + ", ".join(f"{k}={v}" for k, v in sorted(errors.items()))
    return result


def run(args: argparse.Namespace) -> int:
    # 只读取本任务明示的三个配置，不枚举环境、不读取文件或其他窗口的认证。
    config = {name: os.environ.get(name, "").strip() for name in REQUIRED}
    missing = [name for name in REQUIRED if not config[name]]
    rows: list[dict] = []
    blocker = ""
    probe = None
    if missing:
        blocker = "缺少配置：" + "、".join(missing)
    else:
        try:
            endpoint = endpoint_from_base(config["ECHO_LLM_BASE_URL"])
        except ValueError:
            blocker = "BASE_URL 格式不满足安全调用条件；未打印其值，未发请求。需提供不含凭据、查询参数的 HTTPS API 根路径。"
        else:
            probe = Probe(endpoint, config["ECHO_LLM_KEY"], config["ECHO_LLM_MODEL"], args.timeout, args.max_calls)
            first = probe.call("single", 1)
            rows.append(first)
            if not first["ok"]:
                blocker = "单次预检失败，停止后续批量调用，避免无效消耗。"
            else:
                with ThreadPoolExecutor(max_workers=10) as executor:
                    rows.extend(executor.map(lambda i: probe.call("concurrent", i), range(1, 11)))
                for i in range(1, 31):
                    rows.append(probe.call("sequential", i))
                rows.append(probe.call("stream", 1, stream=True))
                for i in range(1, 21):
                    rows.append(probe.call("json", i))
    actual_calls = probe.count if probe else 0
    now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    summaries = ["EchoTown T2 模型 API 探测", f"检查时间：{now}",
                 f"实际请求数：{actual_calls}；计划请求数：{PLANNED}；硬上限：{args.max_calls}；自动重试：0"]
    if blocker:
        summaries.append("阻塞：" + blocker)
    groups = {g: [r for r in rows if r["group"] == g] for g in ("single", "concurrent", "sequential", "stream", "json")}
    for group, label in (("single", "单次延迟"), ("concurrent", "10 并发"), ("sequential", "连续 30 次"), ("stream", "流式"), ("json", "中文 JSON 20 次")):
        summaries.append(label + "：" + metrics(groups[group]))
    if groups["json"]:
        parsed = sum(bool(r.get("json_parsed")) for r in groups["json"])
        valid = sum(bool(r.get("schema_valid")) for r in groups["json"])
        summaries.append(f"JSON 严格解析 {parsed}/20；字段约束通过 {valid}/20（分母包含调用失败）")
    if groups["stream"] and groups["stream"][0].get("first_token_seconds") is not None:
        summaries.append(f"流式首个内容到达：{groups['stream'][0]['first_token_seconds']:.3f}s")
    success_rows = [r for r in rows if r["ok"] and r["group"] != "stream"]
    if len(success_rows) >= 10:
        durations = sorted(r["elapsed"] for r in success_rows)
        p95 = durations[math.ceil(len(durations) * 0.95) - 1]
        suggestion = max(5, math.ceil(p95 * 1.5))
        recommendation = f"本次成功样本 P95 的 1.5 倍为参考，候选超时 {suggestion}s。它只是测量推导，尚未验证现场体验或更长输出。"
    else:
        recommendation = "样本不足，不能给出实测超时结论。本脚本 20 秒仅为探测默认值，不是项目最终配置。"
    lines = ["# 模型 API 实测（T2）", "", f"时间：{now}", "",
             "## 结论", "", "**" + ("受阻，未达到实测验收条件。" if blocker or not rows or any(not r["ok"] for r in rows) else "本次有限样本的探测均通过；不代表长期服务保证。") + "**", "",
             "## 运行命令", "", "```powershell", "python -B .\\scripts\\probe_llm.py", "```", "",
             "仅使用标准库。组长须在运行进程可继承的环境中设置三个 ECHO_LLM_* 配置；本脚本不配置密钥，不读取认证文件，不回显配置值，不保存模型回答。BASE_URL 不自动补 /v1。", "",
             "## 实际输出", "", "```text", *summaries, "```", "", "## 逐次记录（无请求头、提示词配置值或回答正文）", "",
             "| 阶段 | 序号 | 结果 | 错误分类 | HTTP | 耗时（秒） |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['group']} | {row['index']} | {'通过' if row['ok'] else '失败'} | {row['category']} | {row['http'] if row['http'] is not None else '无'} | {row['elapsed']:.4f} |")
    if not rows:
        lines.append("| 未执行 | — | 受阻 | missing_configuration | 无 | 未测 |")
    lines += ["", "## 超时与重试", "", "- " + recommendation,
              "- 本轮不自动重试；未开展重试策略对照实验。现场若采用网络错误/5xx 的有限退避重试，次数与等待需由总指挥依据体验预算决定。认证失败不重试，429 应尊重服务端等待要求；这些是候选规则，不是已验证参数。",
              "", "## 测试边界 / 未验证", "",
              "- 默认 62 次调用，允许的 --max-calls 必须在 62～100；并发阶段也通过锁统一计数。没有自动额外探测、自动重试或模型枚举。",
              "- 配置缺失时请求数为 0；单次失败时只请求 1 次，后续阶段未执行，不虚构成功率。",
              "- 10 并发使用 10 个工作线程。连续 30 次失败率只统计 sequential 阶段，不混入其他阶段。",
              "- 中文 JSON 用提示词约束，检查纯 JSON 解析及三个中文字段，不把代码围栏中的 JSON 当作严格通过；未验证专用 response_format/JSON Schema API。",
              "- 只验证环境中指定的模型。模型列表、套餐余额、价格、官方 RPM/TPM 上限均未验证；10 并发成功也不能推出官方限流数值。",
              "- 流式通过要求 SSE、实际内容和完成标记；记录首个内容延迟，不宣称它是模型内部生成时间。",
              "- 基于 urllib 的默认网络配置；不修改代理、系统执行策略或认证设置。遇到失败只输出分类，不打印可能包含密钥的响应错误正文。",
              "- 在缺配置情况下，本报告的实测验收仍受阻；离线语法和解析测试不能替代真实 API 数据。", ""]
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(summaries))
    print("报告已写入 docs/API实测.md（或指定的 --report 路径）。")
    return 2 if blocker else 1 if any(not row["ok"] for row in rows) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--max-calls", type=int, default=100)
    parser.add_argument("--report", default=str(Path(__file__).resolve().parents[1] / "docs" / "API实测.md"))
    args = parser.parse_args()
    if not 62 <= args.max_calls <= 100:
        parser.error("--max-calls 必须介于 62 与 100")
    if not 0 < args.timeout <= 60:
        parser.error("--timeout 必须大于 0 且不超过 60 秒")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
