# 开发与验证

1. 在项目根目录使用 Python 3.10 或更高版本。运行和单元测试只用标准库。
2. 先准备合成 JSONL 样例，说明预期与实际诊断。不要提交真实查询日志、文档或密钥。
3. 标注指标位于 raglens/core.py，无标注规则位于 diagnostics.py，采集逻辑位于 sdk.py 和 integrations.py。CLI 和工作台共用 analyze 与 diagnose。离线报告通过 report.py 把模板、CSS、JavaScript 和报告数据打包到同一个 HTML 文件。
4. 修改指标时同步更新 README、工作台中的指标说明和单元测试。确认空列表与省略字段、输入乱序、重复片段和基线不匹配时的表现。
5. 运行以下命令。浏览器测试需要本机安装 Chrome。Ruff 和 Playwright 仅在开发时使用。

```powershell
python -m unittest discover -s tests
python -m pip install ".[langchain,llamaindex]" ruff playwright
python -m ruff check .
python -m ruff format --check .
python -m tests.browser_smoke
python -m raglens demo
python -m raglens diagnose
```

浏览器检查会用临时端口启动服务，验证 Top-K 切换、筛选、上传、非法输入、导出、离线查看和窄屏布局，并在 reports/workbench.png 保留预览。
