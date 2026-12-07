<a id="readme-top"></a>

<div align="center">
  <h1>EchoTown · 回声小镇</h1>
  <p><a href="https://raw.githubusercontent.com/GeneralQin/EchoTown/main/docs/media/echotown-demo.mp4"><img src="docs/images/title-screen.webp" alt="EchoTown 游戏标题页，月下小镇与五位角色" width="820"></a></p>
  <p>两个人在主线里塑造角色，再从 AI 透视镜追踪一条消息如何被听到、改口，并成为行动依据。</p>
  <p>济客松 Track 03「类脑交互与智能游戏」参赛作品</p>
  <p>
    <a href="https://raw.githubusercontent.com/GeneralQin/EchoTown/main/docs/media/echotown-demo.mp4"><strong>40 秒实机演示（MP4）</strong></a>
    · <a href="#快速开始">本地体验</a>
    · <a href="#信息失真系统">信息失真系统</a>
    · <a href="https://github.com/GeneralQin/EchoTown/issues">反馈与讨论</a>
  </p>
  <p><a href="https://github.com/GeneralQin/EchoTown/actions/workflows/verify.yml"><img src="https://github.com/GeneralQin/EchoTown/actions/workflows/verify.yml/badge.svg?branch=main" alt="构建与测试状态"></a></p>
</div>

<details>
  <summary>目录</summary>
  <ul>
    <li><a href="#项目介绍">项目介绍</a></li>
    <li><a href="#信息失真系统">信息失真系统</a></li>
    <li><a href="#快速开始">快速开始</a></li>
    <li><a href="#游玩方式">游玩方式</a></li>
    <li><a href="#代码结构与验证">代码结构与验证</a></li>
    <li><a href="#路线图">路线图</a></li>
    <li><a href="#反馈与贡献">反馈与贡献</a></li>
    <li><a href="#许可与致谢">许可与致谢</a></li>
  </ul>
</details>

## 项目介绍

EchoTown 是一款双人叙事游戏。两名玩家分别扮演居民和教师。主线有五轮，每轮四个选项，系统等双方选完再推进。选择会改变角色的六维性格。进入档案馆支线后，居民和教师由系统接管，两名玩家可以切换角色视角，观察各自收到什么消息、依据什么行动。

### 技术栈

- **前端**采用 React、TypeScript、Vite 和 Phaser，支线透视镜使用原生 JavaScript。
- **后端**使用 Python 3.12、FastAPI 和 WebSocket 同步双人主线。
- **决策**支持本地规则和可选的模型网关。游戏后端校验模型选择，并记录实际执行的行动。

## 信息失真系统

**主线选择改变角色性格，性格影响转述失真，听者再拿自己收到的版本作判断。** 玩家可以沿着这条链回查每一步。

1. **消息逐跳传递。** 档案馆支线先给出原始消息和固定引用，再抽取一个剧情传闻。最后一跳以说话人收到的版本为输入。
2. **性格进入概率计算。** 最后一跳根据转述者当下的激进倾向（R）、理性倾向（D）和消息本身的特征，给保留原话或各类失真分配概率。满足相应条件时，转述可能省略细节、弱化不确定性、补入推断、夸大，或者带上评价色彩。
3. **收到的版本参与后续行动。** 转述会作为「未经核实」的消息写入该听者的已知信息。模型模式下，居民和教师根据各自的性格、已知证据和候选行动作出选择。透视镜会显示原话、转述前后差异、性格对失真概率的贡献、抽样结果和行动引用的证据。

![AI 透视镜中的消息来源、性格倍率和候选概率](docs/images/ai-lens.png)

图为单人规则模式的一次转述记录。

在一组固定种子的双人验收中，两局听到的都是「听说管理员已经办完离职手续了」，抽签值也相同。双方五轮均选 A 或均选 B，居民把消息转给教师时的性格和候选概率发生了变化。

| 主线选择 | 居民的激进倾向 R | 居民的理性倾向 D | 抽到保留原话 | 抽到弱化不确定性 |
| --- | ---: | ---: | ---: | ---: |
| 双方每轮选 A | 47% | 56% | 49.1% | 12.6% |
| 双方每轮选 B | 62% | 65% | 47.2% | 13.0% |

游戏里的消息传播和信念变化已有研究先例。EchoTown 的设计重点是把玩家塑造的性格、实际传出的版本和行动证据放进同一段可回查的双人玩法。 [《Talk of the Town》](https://expressiveintelligence.github.io/papers/ryanEtAl_TowardCharactersWhoObserveTellMisrememberLie.pdf) · [《Generative Agents》](https://arxiv.org/abs/2304.03442)

<p align="right"><a href="#readme-top">返回顶部</a></p>

## 快速开始

### 环境要求

- Windows PowerShell
- Git、Python 3.12、Node.js 22（含 npm）

### 安装、构建与启动

在 PowerShell 中依次运行。依赖安装和前端构建只需在第一次运行或相关源码更新后执行。

```powershell
git clone https://github.com/GeneralQin/EchoTown.git
Set-Location EchoTown
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r EchoTown/server/requirements.txt
npm.cmd --prefix EchoTown/web ci
npm.cmd --prefix EchoTown/web run build
node extension/stage/build.cjs
.\.venv\Scripts\python.exe extension/launch.py --no-browser
```

启动后打开终端打印的地址。默认是 `http://127.0.0.1:8766/`，端口已被占用时以终端显示为准。游玩期间保持终端开启，退出时按 `Ctrl+C`。

### 启用模型决策（可选）

直接启动即可玩规则模式。若要体验模型决策，请选用支持 OpenAI Chat Completions 接口的服务。在启动前设置服务商给出的完整 API 基础地址和模型标识，再加上 `--ask-key`。启动器会在基础地址后拼接 `/chat/completions`，下方的地址和模型需要替换为自己的配置。

```powershell
$env:ECHO_LLM_BASE_URL = 'https://your-provider.example/v1'
$env:ECHO_LLM_MODEL = 'your-model'
.\.venv\Scripts\python.exe extension/launch.py --no-browser --ask-key
```

终端会隐藏 Key 输入，直接回车可使用规则模式。如果已通过环境变量注入 `ECHO_LLM_KEY`，启动器会复用该值。居民和教师共用一套模型配置。需要通过系统代理连接网关时，在启动前设置 `$env:ECHO_LLM_USE_SYSTEM_PROXY = '1'`。请求失败时会回退到规则决策，透视镜会显示行动的实际来源。

## 游玩方式

| 想体验什么 | 怎么进入 |
| --- | --- |
| **完整双人流程** | 用普通窗口和无痕窗口打开同一个首页地址，分别选居民和教师，双方准备后开始。完成五轮主线，按剧情提示进入档案馆。 |
| **只看 AI 透视镜** | 在终端打印的地址后访问 `/branch/`。单人体验使用角色初始性格，三幕结束后可查看「小镇回响」。 |

在档案馆里，点 **查看本跳** 或消息旁的记录入口，可回看传递过程。用透视镜顶部的视角选择框，可对照两名角色收到的消息和各自的行动。

## 代码结构与验证

| 路径 | 内容 |
| --- | --- |
| [EchoTown/web](EchoTown/web) · [EchoTown/server](EchoTown/server) | 双人主线前端、实时同步和阶段服务 |
| [EchoTown/engine](EchoTown/engine) · [EchoTown/content](EchoTown/content) | 主线引擎、角色性格和剧情配置 |
| [extension/backend/transmission.py](extension/backend/transmission.py) · [extension/cognition/engine/quantified.py](extension/cognition/engine/quantified.py) | 消息链、失真类型、概率计算和抽样记录 |
| [extension/backend/branch_service.py](extension/backend/branch_service.py) · [extension/frontend](extension/frontend) | 档案馆支线、模型和规则决策、透视镜和结局 |
| [extension/launch.py](extension/launch.py) · [extension/tests](extension/tests) | 整合启动入口和支线验收脚本 |

安装依赖并完成构建后，在仓库根目录运行下面的检查。GitHub Actions 也会执行构建和这些测试，模型验收使用模拟网关。

```powershell
Push-Location EchoTown
..\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests
Pop-Location
.\.venv\Scripts\python.exe -B -X utf8 extension/tests/branch_acceptance.py
.\.venv\Scripts\python.exe -B -X utf8 extension/tests/branch_model_acceptance.py
```

固定种子验收会用不同的主线选项走完同一个故事，比较相同消息、相同随机抽样值下的失真概率。模型验收会检查收到的转述能否改变最终执行的合法行动。

## 路线图

- [x] 双人同步主线、选择更新性格、主线结果交接到支线
- [x] 档案馆三幕、性格驱动的转述、AI 透视镜和结局回顾
- [x] 可选模型决策与规则回退
- [ ] 扩展支线场景和角色之间的传播路径
- [ ] 支持完整回放和跨局对照

## 反馈与贡献

复现问题时，欢迎在 Issues 里附上入口（双人主线或单人支线）、角色、当前阶段和复现步骤。涉及失真结果时，附上透视镜里的原话和本次抽样结果会更容易定位。 [提交反馈](https://github.com/GeneralQin/EchoTown/issues/new)

提交代码修改可以从 fork 建分支，运行相关检查后发起 Pull Request。

## 许可与致谢

项目自身的许可证待团队确认。随项目保留的第三方组件许可证可在此查看。 [第三方许可证](EchoTown/licenses)

感谢济客松 Track 03 与 EchoTown 团队。README 的页面结构参考了 othneildrew 的模板。 [Best-README-Template](https://github.com/othneildrew/Best-README-Template)

<p align="right"><a href="#readme-top">返回顶部</a></p>
