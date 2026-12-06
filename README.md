# EchoTown · 回声小镇

济客松 Track 03「类脑交互与智能游戏」参赛作品。两名玩家分别扮演居民和教师，共同完成五轮主线选择。选择改变角色性格，并随角色进入档案馆支线。玩家通过 AI 透视镜回看角色接收到的信息、转述时的失真概率，以及作出行动时使用的证据。

## 从源码运行

需要 Python 3.12 和 Node.js 22。首次运行时，在仓库根目录打开 PowerShell，安装依赖并构建网页。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r EchoTown/server/requirements.txt
npm.cmd --prefix EchoTown/web ci
npm.cmd --prefix EchoTown/web run build
node extension/stage/build.cjs
```

启动后打开终端打印的地址。默认端口为 8766。

```powershell
.\.venv\Scripts\python.exe extension/launch.py --no-browser
```

- **双人游戏**（`/`）在普通窗口和 InPrivate 窗口打开同一个地址，一人选居民、一人选教师。完成主线后按剧情提示进入支线。
- **单人体验**（`/branch/`）直接进入支线，使用初始性格体验 AI 透视镜。三幕结束后可以查看小镇回响。

未设置模型 Key 时使用规则模式。要启用模型，在启动前设置游戏专用环境变量 `ECHO_LLM_BASE_URL` 和 `ECHO_LLM_MODEL`，并给启动命令加上 `--ask-key`。启动器会在终端隐式读取 Key，也支持已有的 `ECHO_LLM_KEY` 环境变量。居民和教师共用这套模型配置。

模型请求默认直连网关。网络需要使用系统代理时，在启动前执行 `$env:ECHO_LLM_USE_SYSTEM_PROXY = '1'`。发生短暂网络故障或上游服务异常时，每幕最多发起三次请求。模型决策失败后由规则执行，透视镜会标明行动来源。

## 代码结构

- `EchoTown/` 包含主线前端、服务、引擎、剧情配置、接口 Schema 和自检。
- `extension/` 包含整合启动入口、档案馆支线服务、透视镜和结局。
- `EchoTown/licenses/` 保留项目所用第三方组件的许可证。
