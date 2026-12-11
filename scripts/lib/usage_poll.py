"""定期在背景執行某個 CLI 的用量指令、保存最新結果的共用骨架（claude_usage／agy_usage 共用）。

子類別實作：
  NAME          顯示在錯誤訊息裡的程式名稱
  EXECUTABLE    要找的執行檔名稱
  EXTRA_PATHS   PATH 之外要多找的資料夾
  ARGS          執行參數
  VERSION_ARGS  查版本的參數；解析失敗時把版本附在錯誤訊息裡，方便判斷是哪一版改了格式
  env()         子程序的環境變數（預設沿用目前的）
  parse(text)   回傳 (groups, report)；解析失敗丟 UsageError

groups 的格式（面板直接拿去畫）：
  [{"name": 分組名稱或 None, "meters": [{"label": str, "pct": 已用百分比, "reset": str}]}]
"""

import asyncio
import os
import shutil
import time

# 背景重新整理間隔（秒）
REFRESH_SECONDS = int(os.environ.get("ITERMCRAFT_USAGE_REFRESH", "300"))
# 單次執行用量指令的逾時（秒）
RUN_TIMEOUT = 90
# 解析失敗時查版本的逾時（秒）
VERSION_TIMEOUT = 10
# 超過這麼久沒有成功更新，就視為過期
STALE_SECONDS = REFRESH_SECONDS * 3

# AutoLaunch 腳本的 PATH 通常不含使用者自己的 bin，補上常見的安裝位置
COMMON_PATHS = (
    "~/.local/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
)


class UsageError(Exception):
    pass


class PolledUsage:
    NAME = ""
    EXECUTABLE = ""
    EXTRA_PATHS = ()
    ARGS = ()
    VERSION_ARGS = ("--version",)

    def __init__(self):
        self.groups = []
        self.report = ""
        self.error = ""
        self.updated_at = 0.0
        self.lock = asyncio.Lock()

    def env(self):
        return dict(os.environ)

    def parse(self, text):
        raise NotImplementedError

    def search_paths(self):
        return tuple(self.EXTRA_PATHS) + COMMON_PATHS

    def find_executable(self):
        extra = os.pathsep.join(os.path.expanduser(p) for p in self.search_paths())
        return shutil.which(self.EXECUTABLE, path=os.environ.get("PATH", "") + os.pathsep + extra)

    def snapshot(self):
        return {
            "groups": self.groups,
            "report": self.report,
            "error": self.error,
            "updated_at": self.updated_at,
            "stale": bool(self.updated_at) and time.time() - self.updated_at > STALE_SECONDS,
            "refreshing": self.lock.locked(),
            "refresh_seconds": REFRESH_SECONDS,
        }

    async def refresh(self):
        # 背景輪詢與手動更新同時觸發時，只跑一次
        if self.lock.locked():
            async with self.lock:
                return
        async with self.lock:
            try:
                text = await self._run()
                try:
                    groups, report = self.parse(text)
                except UsageError as error:
                    raise UsageError("{}\n（{} 版本：{}）".format(error, self.NAME, await self._version()))
                self.groups, self.report = groups, report
            except UsageError as error:
                self.error = str(error)
                print(self.error)
                return
            self.error = ""
            self.updated_at = time.time()

    async def _run(self):
        executable = self.find_executable()
        if not executable:
            raise UsageError("找不到 {} 執行檔（已找過 PATH 與 {}）".format(
                self.EXECUTABLE, ", ".join(self.search_paths())))
        command = "{} {}".format(self.EXECUTABLE, " ".join(self.ARGS))
        try:
            proc = await asyncio.create_subprocess_exec(
                executable, *self.ARGS,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=os.path.expanduser("~"),
                env=self.env(),
            )
        except OSError as error:
            raise UsageError("無法執行 {}：{!r}".format(self.NAME, error))
        try:
            out, err = await asyncio.wait_for(proc.communicate(), RUN_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise UsageError("{} 超過 {} 秒沒有回應".format(command, RUN_TIMEOUT))

        text = out.decode("utf-8", "replace")
        if proc.returncode != 0 and not text.strip():
            raise UsageError("{} 失敗（exit {}）：{}".format(
                command, proc.returncode, err.decode("utf-8", "replace").strip()))
        return text

    async def _version(self):
        """回傳 CLI 版本字串的第一行；查不到就回傳「未知」，不讓查版本本身再丟錯。"""
        executable = self.find_executable()
        if not executable:
            return "未知"
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                executable, *self.VERSION_ARGS,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=self.env(),
            )
            out, _ = await asyncio.wait_for(proc.communicate(), VERSION_TIMEOUT)
        except (OSError, asyncio.TimeoutError):
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()
            return "未知"
        lines = out.decode("utf-8", "replace").strip().splitlines()
        return lines[0] if lines else "未知"

    async def poll_forever(self):
        while True:
            try:
                await self.refresh()
            except Exception as error:  # 背景迴圈不能因為單次失敗就停掉
                self.error = "更新失敗：{!r}".format(error)
                print(self.error)
            await asyncio.sleep(REFRESH_SECONDS)
