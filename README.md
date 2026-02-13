# SMT Guardrails

基于 SMT 求解器的规则验证系统，用于验证 LLM 生成的回答是否符合预定义的策略规则。

## 功能特性

- **策略管理**: 创建和管理自动推理策略
- **文档解析**: 上传包含规则和变量定义的文档（支持 txt 和 markdown 格式）
- **规则验证**: 使用 SMT 求解器验证 LLM 回答是否符合策略规则
- **测试管理**: 创建和运行测试用例以验证策略配置
- **批量验证**: 支持并发批量验证多个回答
- **Web UI**: 提供可视化交互界面

## 快速开始

### 安装依赖

```bash
pip install -r requirements.txt
```

### 启动 REST API

```bash
python -m src.api.main
```

API 将在 http://localhost:8000 启动，访问 http://localhost:8000/docs 查看 API 文档。

### 启动 Web UI

```bash
python -m src.webui.app
```

Web UI 将在 http://localhost:7860 启动（Vue.js 前端 + FastAPI 后端）。

## 项目结构

```
smt-guardrails/
├── src/
│   ├── api/                    # REST API 层
│   │   ├── main.py            # FastAPI 应用入口
│   │   └── routes.py          # API 路由定义
│   ├── core/                   # 核心业务逻辑
│   │   ├── models.py          # 数据模型定义
│   │   ├── document_parser.py # 文档解析器
│   │   ├── rule_extractor.py  # 规则提取器
│   │   ├── variable_extractor.py # 变量提取器
│   │   ├── smt_converter.py   # SMT 转换器
│   │   ├── answer_analyzer.py # 回答分析器
│   │   ├── validation_engine.py # 验证引擎
│   │   ├── z3_solver.py       # Z3 求解器适配器
│   │   └── logging_config.py  # 日志配置
│   ├── services/               # 服务层
│   │   ├── policy_service.py  # 策略服务
│   │   ├── validation_service.py # 验证服务
│   │   └── test_service.py    # 测试服务
│   ├── storage/                # 存储层
│   │   ├── policy_store.py    # 策略存储
│   │   └── test_case_store.py # 测试用例存储
│   └── webui/                  # Web UI
│       ├── app.py             # FastAPI 后端
│       └── static/            # Vue.js 前端静态文件
├── tests/                      # 测试文件
├── data/                       # 数据存储目录
├── logs/                       # 日志目录
├── ARCHITECTURE.md            # 架构文档和时序图
├── README.md                  # 项目说明
├── requirements.txt           # Python 依赖
└── pyproject.toml            # 项目配置
```

## API 端点

### 策略管理
- `POST /api/v1/policies` - 创建策略
- `GET /api/v1/policies` - 列出所有策略
- `GET /api/v1/policies/{id}` - 获取策略详情
- `DELETE /api/v1/policies/{id}` - 删除策略

### 文档管理
- `POST /api/v1/policies/{id}/documents` - 添加文档
- `PUT /api/v1/policies/{id}/documents/{doc_id}` - 更新文档
- `DELETE /api/v1/policies/{id}/documents/{doc_id}` - 删除文档

### 验证
- `POST /api/v1/validate` - 单个验证
- `POST /api/v1/validate/batch` - 批量验证

### 测试管理
- `POST /api/v1/policies/{id}/tests` - 创建测试用例
- `GET /api/v1/policies/{id}/tests` - 列出测试用例
- `POST /api/v1/policies/{id}/tests/{test_id}/run` - 运行单个测试
- `POST /api/v1/policies/{id}/tests/run` - 运行所有测试

## 验证状态说明

| 状态 | 说明 |
|------|------|
| VALID | 回答与策略规则一致，数学上可证明 |
| INVALID | 回答与策略规则矛盾，数学上可证明 |
| SATISFIABLE | 回答满足某些规则解释，但置信度低于阈值 |
| IMPOSSIBLE | 无法翻译，前提或策略冲突 |
| TRANSLATION_AMBIGUOUS | 翻译模糊，需要更多上下文 |
| TOO_COMPLEX | 输入过于复杂，超出处理时间限制 |
| NO_TRANSLATIONS | 输入与策略无关，无法翻译 |

## 使用示例

### 1. 创建策略

```python
import httpx

# 创建策略
response = httpx.post(
    "http://localhost:8000/api/v1/policies",
    json={"name": "员工休假政策", "description": "公司员工休假规则"}
)
policy = response.json()
policy_id = policy["id"]
```

### 2. 添加规则文档

```python
# 添加包含规则的文档
document_content = """
只有正式员工才能享受10天以上的休假。
如果员工年龄大于60则必须退休。

employee_type: 员工类型，枚举值包括：正式员工、临时员工
vacation_days: 休假天数，整数类型
employee_age: 员工年龄，整数类型
"""

response = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/documents",
    json={"content": document_content, "filename": "rules.txt"}
)
```

### 3. 验证 LLM 回答

```python
# 验证回答
response = httpx.post(
    "http://localhost:8000/api/v1/validate",
    json={
        "policy_id": policy_id,
        "answer": "该员工是正式员工，可以享受15天的休假。"
    }
)
result = response.json()
print(f"验证状态: {result['status']}")
print(f"说明: {result['explanation']}")
```

## 架构文档

- [ARCHITECTURE.md](ARCHITECTURE.md) - 系统架构和组件说明
- [SEQUENCE_DIAGRAMS.md](SEQUENCE_DIAGRAMS.md) - 详细的时序交互图和业务流程说明

## 开发

### 运行测试

```bash
pytest tests/ -v
```

### 代码检查

```bash
ruff check src/
mypy src/
```

## 许可证

MIT License
