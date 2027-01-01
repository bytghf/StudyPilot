# 验证 StudyPilot

使用全新目录和合成材料。执行完根目录的 `prepare.py` 与 `install.py` 后，可在 PowerShell 中运行以下离线检查。

```powershell
Set-Location ".\runtime\DeepTutor-1.7.7"
$env:DEEPTUTOR_HOME = (Get-Location).Path
$py = ".\.venv\Scripts\python.exe"
& $py -B -X utf8 -m unittest tests/api/test_deepseek_study.py tests/api/test_study_isolation.py tests/api/test_study_reading.py tests/api/test_question_memory.py tests/api/test_question_memory_files.py tests/api/test_question_memory_recall.py tests/services/test_question_signals.py tests/agents/chat/test_beginner_lesson.py
& $py -I -B -X utf8 .vscode/test_studypilot_backup.py
Set-Location web
node --max-old-space-size=4200 node_modules/typescript/bin/tsc --noEmit --incremental false
```

- `test_deepseek_study.py` 将 HTTP 请求交给本地模拟接口，检查请求地址、密钥保护、鉴权错误、流式回答、按需取页和跨聊天的 4 轮记忆更新。
- `test_study_isolation.py` 使用随机生成的假密钥模拟其他实例、环境变量和本机登录。检查空密钥、损坏和移除后的行为，验证子进程环境、缓存、跨站访问及外部助手均受到限制。
- 发布前请扫描全部分支与标签、历史提交及生成目录，检查压缩包只含 Git 跟踪的源码。不要上传测试日志或扫描报告。
- `test_study_reading.py` 检查资料范围、版本变化、中断后的提问和记忆积压处理。
- `study_legacy.py` 只为测试生成历史学情记录，应用运行时不使用这套本地识别逻辑。
- 备份与恢复测试使用临时文件和数据库。不要把测试指向个人学习目录。

## 可选的真实联测

实际提问会消耗自己账户的 API 额度。请使用自编问题和有权发送的材料。

1. 未配置密钥时，尝试发起对话并检查提示。保存自己的密钥后刷新页面，检查流式回答。
2. 在同一科目开启记忆，分别在两个聊天中各完成两轮主问答。观察进度，并检查另一科目是否保持独立。
3. 选定一份自制 PDF，分别检查未授权、授权和更换版本后的行为。授权后可要求“从第二节讲到末尾”，再追问“按知识点解释”。
4. 手动改正薄弱点，检查下一轮是否使用更新后的记忆。关闭记忆后确认新问题不再进入该批次。

若准备失败，先核对原始上游版本与归档摘要。若路径过长，换到较短的新目录。请保留原实例和数据。
