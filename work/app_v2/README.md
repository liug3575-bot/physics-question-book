# 物理题集识别编辑版

v2.3 新增“框选识别范围”“恢复整图”“识别当前范围”。默认整图；橙色范围外不识别，识别后配图映射回原图坐标。范围随.pbook保存，旧项目缺省整图。已有内容重新识别会先确认；更改选区不自动删除编辑内容。本地和联网模式均只处理选中区域。框选时应包含该题的题干、选项和全部示意图。

v2.2 新增“路径设置”：分别固定添加图片和导出Word的默认文件夹，设置保存至用户AppData/PhysicsQuestionEditor/paths.json。留空时各自跟随最近目录；失效目录回退至图片/文档或用户文件夹。API密钥不写入此设置。

本地识别修复了电路被版面模型误判为公式而产生乱码、丢图的问题；加入纸边框排除与配图留白收紧、偏暗纸张的保守增强重试、短数字/公式保留及异常公式检查。高置信度简单单行公式使用OCR文字直接创建可编辑公式。不可靠的复杂公式保留为独立图片并提示核对。界面的模型置信度不是实测准确率；小样本评测见便携包，不能保证所有拍摄条件。

v2.1 新增配图背景净白：默认将照片纸张的灰底、轻微偏色和不均匀照明归一化为白底，题目预览、导出配图、Word导出共用同一处理流程。在配图下方取消“背景净白”可恢复原图；开关随每张配图保存到项目，旧项目默认开启。处理不改变原图文件或裁剪区域。

适合纸面线条示意图；浓重阴影、极浅标注、照片型插图或复杂灰度填充可能受影响，遇到这类配图可关闭净白。净白不会自动移除原图边框。

正常使用只需双击EXE。Python源码供修改和重新构建。

Windows x64、Python 3.12，建议PowerShell 7：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe ../prepare_v2_models.py
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m compileall -q .
.\build.ps1 -Python .\.venv\Scripts\python.exe
```

prepare_models.py从已安装的RapidOCR/RapidLayout复制ONNX模型，并从RapidAI官方GitHub发布页下载公式模型。普通EXE用户无需运行它或下载模型。模型清单与SHA256见assets/models/manifest.json。构建脚本使用干净系统PATH，避免其他工具的同名ICU组件污染Qt。

组件许可证在assets/licenses。核心来源：

- https://github.com/RapidAI/RapidOCR
- https://github.com/RapidAI/RapidLayout
- https://github.com/RapidAI/RapidLaTeXOCR

本地识别通过明确的本地模型路径运行；联网模式只有显式选择、配置视觉API并开始识别时才发送题图，密钥不保存在项目中。没有真实API账号时，联网接口只能验证请求/解析边界，无法验证某个具体服务商的识别结果。

可选批处理：

```powershell
.\物理题集_框选识别版.exe --recognize-export "题集.docx" --project "题集.pbook" --result "结果.json" "题1.png" "题2.png"
```

输出的题文是Word文字，公式是OMML，表格为Word表格，图形为独立内嵌图片。原图不作为整题图片导出。

