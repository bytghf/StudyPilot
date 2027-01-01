# StudyPilot

StudyPilot 是面向考研数学和计算机 408 的 Windows 本地复习工具。可以边看课件边追问，在同一科目的不同聊天之间延续学习记录，也可以组卷自测、打印和复盘。

**本版只使用 DeepSeek。** 用户自行填写 [DeepSeek API Key](https://platform.deepseek.com/api_keys)。答疑、知识点识别和长期记忆整理都使用 `deepseek-flash`，费用由使用者的 DeepSeek 账户承担。没有内置密钥或其他模型回退。

## 在 Windows 上运行

建议使用 Windows x64、Python 3.13、Git、Node.js 22 和 npm。首次安装需要联网。请选较短的路径，例如 `C:\code`。在 PowerShell 中执行以下命令。

```powershell
git clone https://github.com/bytghf/StudyPilot.git
cd StudyPilot
python -X utf8 prepare.py
python -X utf8 install.py
& ".\runtime\启动StudyPilot.cmd"
```

1. 打开 [本机 DeepSeek 设置页](http://127.0.0.1:3783/settings/quick-setup)，粘贴自己的 API Key 并保存。密钥由当前 Windows 用户加密保存在本机。保存时只检查格式，首次提问时才会发出请求。
2. 回到 [聊天页](http://127.0.0.1:3783/chat)，新建科目专栏。可以试着问“分页之后，为什么页内偏移量不变？”，再追问“那如果页大小变了呢？”。
3. 在聊天框上方展开「专栏记忆」，按需开启。可以查看待整理轮数、编辑记忆或停用。若页面仍显示未配置，刷新后再试。
4. 运行 `runtime\check.cmd` 检查服务。退出时双击 `runtime\关闭StudyPilot.cmd`。应用使用本机端口 3783 和 8002，请勿与其他实例同时启动。

`prepare.py` 下载并校验 [DeepTutor v1.7.7](https://github.com/HKUDS/DeepTutor/tree/v1.7.7)，还原补丁后装入新增源码。若已持有未修改的上游 ZIP，第一步准备命令可改用 `python -X utf8 prepare.py --archive "D:\downloads\DeepTutor-1.7.7.zip"`。已有 `runtime` 时准备脚本会停止，升级前请备份并在新目录验证。

## 专栏记忆如何工作

| 时机 | 发送给 DeepSeek 的信息 | 本机处理 |
| --- | --- | --- |
| 提问时 | 当前问题、当前分支的近期对话、按需提供的课件背景，以及已开启的本科目摘要 | 流式显示回答，限定对话与课件范围 |
| 主问答完成后 | 开启记忆时，另发本轮提问和回答开头 | 保存模型识别的知识点和提问性质。无可靠结果时不猜测 |
| 每科满 4 轮 | 本科目当前记忆和 4 轮问答节选 | 校验并更新一份 `长期记忆.md`，格式异常时保留旧版 |

同一科目的不同聊天合并计数，普通主对话和课件问答都参与。侧栏讨论不进入自动整理。记忆区分掌握情况、理解偏差和学习特点。追问次数本身不能证明答错。

开启后，4 轮普通主问答通常产生 4 次答疑、4 次识别、1 次整理。查阅课件可能增加模型请求。用量面板仅提供估算，实际费用以 [DeepSeek 账单和计价说明](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 为准。

## 让模型参考课件

导入有权使用的 PDF 或 PPTX 后，按知识库名和文件版本单独授权。默认没有任何课件许可。以下命令需在仓库根目录运行。

```powershell
python -X utf8 course_access.py allow "我的课程" "D:\books\示例.pdf" --confirm-excerpts
```

选定单份课件后，模型会拿到导航信息，可根据当轮问题自行选择要查阅的页段。只有选定的课件能被页码工具读取。长范围只提供摘录。扫描件、图表和公式的文字提取可能不完整。

若文件位于知识库子目录，在授权和撤销命令中都加上 `--relative-name "第一章/示例.pdf"`。更换原件后需重新授权。撤销可用以下命令。

```powershell
python -X utf8 course_access.py revoke "我的课程" "示例.pdf"
```

## 数据边界与开发

- 请在全新目录安装。仅使用启动脚本打开的本机页面，端口为 3783 和 8002。旧版请关闭后重新部署，旧的运行目录不会自动升级。请勿复制其他实例的密钥、运行目录或配置。
- 安装、构建和启动脚本只向子进程传递必要的系统变量与本版设置。已禁用本机助手发现、外部账户导入和模型登录。请使用单独签发的 DeepSeek Key，不要粘贴其他服务的密钥。
- Windows 加密保护静态密钥。同一 Windows 用户下的其他程序仍可能访问它。需要更强隔离时，请使用没有个人登录资料的独立 Windows 用户或虚拟机。
- 移除或更换密钥后，进行中的课件问答会在下一次发送前检查密钥并停止。已发出的请求可能继续完成并计费。如怀疑密钥泄露，请在 DeepSeek 控制台撤销它。

- 仅面向本机单用户使用。答疑时相关材料会发往 DeepSeek 官方接口。不要在对话、课件或记忆中填写密钥和敏感信息。撤销授权不会收回此前发出的内容。
- 生成的程序、密钥、学习记录和资料位于已忽略的 `runtime/`。记忆文件位于 `runtime/data/学习记忆/<专栏目录>/长期记忆.md`。请勿上传运行目录、备份或个人课件。
- `src/` 是新增代码和测试，`patches/` 是相对上游的修改和校验清单，`windows/` 是本机启动和备份脚本。上游保留多种兼容接口的通用实现，本发行版只启用 DeepSeek 模型设置。模型名称和官方端点位于 [study_deepseek.py](src/deeptutor/services/study_deepseek.py)。
- [验证步骤](VERIFY.md) 使用临时样例和模拟网络响应，无需真实密钥。模型输出需结合实际作答核对。

## 来源与许可

基于 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor/commit/1961fbe95a16f03c9e0b79834c4b9344454e42a0) 修改。主要改动包括流式答疑、课件阅读、专栏记忆、练习复盘和 Windows 本机运行流程。保留 [Apache-2.0 许可证](LICENSE) 与 [第三方声明](THIRD_PARTY_NOTICES.md)。模型服务与个人课件不随源码提供。
