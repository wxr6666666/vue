# Repo Development Agent

一个本地可运行的规则驱动 CLI 工具，用于自动部署、测试并在必要时自动修复 Vue 前端仓库（例如 `vue-element-admin`）。

## 功能覆盖

- 分析仓库配置：`README.md`、`package.json`、`package-lock.json`、`yarn.lock`、`vue.config.js`、`jest.config.js`
- 自动生成 `Dockerfile.agent`
- 构建镜像（默认名 `my-vue`）
- 运行容器并映射端口（默认 `9528`）
- 健康检查：`http://localhost:9528`
- 容器内测试：
  - `npx jest tests/unit/utils/validate.spec.js`
- 失败归因与自动修复（最多 3 轮）
- 输出结构化报告：`report.json`

## 目录结构

```text
repo-development-agent/
  agent/
    __init__.py
    __main__.py
    models.py
    logger_config.py
    repository_analyzer.py
    dockerfile_generator.py
    docker_executor.py
    health_checker.py
    test_runner.py
    error_analyzer.py
    auto_fixer.py
    reporter.py
    llm_client.py
    agent.py
  examples/
    report.sample.json
  requirements.txt
  README.md
```

## 环境要求

- Python 3.11+
- Docker Desktop / Docker Engine（本地可用，`docker --version` 正常）

## 安装

```bash
cd repo-development-agent
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 运行

```bash
python -m agent --repo C:/Users/86155/Desktop/msra/vue-element-admin
```

可选参数：

- `--max-retries`：最大修复轮数，默认 `3`
- `--port`：宿主机端口，默认 `9528`
- `--image-name`：镜像名，默认 `my-vue`
- `--keep-container`：保留容器用于调试
- `--verbose`：输出详细日志

示例：

```bash
python -m agent ^
  --repo C:/Users/86155/Desktop/msra/vue-element-admin ^
  --max-retries 3 ^
  --port 9528 ^
  --image-name my-vue ^
  --verbose
```

## 示例运行流程

1. 分析仓库配置，提取 Node/包管理器/启动命令/端口信息。
2. 生成 `Dockerfile.agent`。
3. `docker build -t my-vue -f Dockerfile.agent .`
4. `docker run -d --name my-vue-container -p 9528:<detected_port> my-vue`
5. 轮询 `http://localhost:9528` 健康检查。
6. `docker exec my-vue-container sh -lc "npx jest tests/unit/utils/validate.spec.js"`
7. 失败时日志归因并自动修复，再重试（最多 3 轮）。
8. 输出 `report.json` 和摘要。

## 日志格式设计

- 控制台日志：`LEVEL | message`
- 文件日志：`timestamp | LEVEL | logger_name | message`
- 每次运行目录：`runs/<timestamp>/`
- 每轮日志：
  - `runs/<timestamp>/attempt_<n>/build.log`
  - `runs/<timestamp>/attempt_<n>/run.log`
  - `runs/<timestamp>/attempt_<n>/container.log`
  - `runs/<timestamp>/attempt_<n>/test.log`

## 输出报告

- 当前目录输出：`report.json`
- 运行目录输出：`runs/<timestamp>/report.json`

关键字段：

- `dockerfile_generated`
- `image_built`
- `container_running`
- `url_accessible`
- `tests_passed`
- `fixes_applied`
- `failure_reason`

## 备注

- 默认实现是规则驱动，不依赖外部 LLM API。
- 如需接入模型，可实现 `agent/llm_client.py` 中的 `BaseLLMClient` 子类。
