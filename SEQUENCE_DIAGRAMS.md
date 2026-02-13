# SMT Guardrails 时序交互图

本文档详细描述了 SMT Guardrails 系统中各个业务用例的时序交互流程，阐明各个类之间的调用关系，并辅以具体的业务例子讲解。

## 目录

1. [系统组件概览](#系统组件概览)
2. [用例1：创建策略](#用例1创建策略)
3. [用例2：添加文档并提取规则](#用例2添加文档并提取规则)
4. [用例3：单个回答验证](#用例3单个回答验证)
5. [用例4：批量验证](#用例4批量验证)
6. [用例5：测试用例管理与执行](#用例5测试用例管理与执行)
7. [用例6：文档更新](#用例6文档更新)
8. [业务场景示例](#业务场景示例)

---

## 系统组件概览

### 层次结构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         表现层 (Presentation Layer)                          │
│  ┌─────────────────────────────────────────────────────────────────────────┐│
│  │  REST API (FastAPI)              │           Web UI (Vue.js)            ││
│  │  - routes.py                     │           - app.py + static/         ││
│  └─────────────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          服务层 (Service Layer)                              │
│  ┌─────────────────┐  ┌──────────────────────┐  ┌─────────────────────┐    │
│  │  PolicyService  │  │  ValidationService   │  │    TestService      │    │
│  │  策略管理服务    │  │  验证服务            │  │    测试服务          │    │
│  └─────────────────┘  └──────────────────────┘  └─────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           核心层 (Core Layer)                                │
│  ┌────────────────┐  ┌───────────────┐  ┌──────────────────┐               │
│  │ DocumentParser │  │ RuleExtractor │  │ VariableExtractor│               │
│  │ 文档解析器      │  │ 规则提取器    │  │ 变量提取器        │               │
│  └────────────────┘  └───────────────┘  └──────────────────┘               │
│  ┌────────────────┐  ┌───────────────┐  ┌──────────────────┐               │
│  │  SMTConverter  │  │AnswerAnalyzer │  │ ValidationEngine │               │
│  │  SMT转换器     │  │ 回答分析器    │  │ 验证引擎          │               │
│  └────────────────┘  └───────────────┘  └──────────────────┘               │
│  ┌────────────────┐                                                         │
│  │   Z3Solver     │                                                         │
│  │   Z3求解器     │                                                         │
│  └────────────────┘                                                         │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          存储层 (Storage Layer)                              │
│  ┌─────────────────────┐        ┌─────────────────────┐                     │
│  │    PolicyStore      │        │   TestCaseStore     │                     │
│  │    策略存储          │        │   测试用例存储       │                     │
│  └─────────────────────┘        └─────────────────────┘                     │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 核心类职责

| 类名 | 职责 | 主要方法 |
|------|------|----------|
| PolicyService | 策略生命周期管理，协调文档解析和规则提取 | create_policy, add_document, update_document |
| ValidationService | 验证LLM回答，支持单个和批量验证 | validate, batch_validate |
| TestService | 测试用例管理和执行 | create_test_case, run_test, run_all_tests |
| DocumentParser | 解析txt/markdown文档 | parse |
| RuleExtractor | 从文档提取规则 | extract_rules |
| VariableExtractor | 从文档提取变量定义 | extract_variables |
| SMTConverter | 将规则/变量转换为SMT-LIB格式 | convert_rule, convert_variable |
| AnswerAnalyzer | 分析LLM回答，生成变量赋值 | analyze |
| ValidationEngine | 执行SMT验证，解释结果 | validate |
| Z3Solver | Z3求解器适配器 | check_sat |
| PolicyStore | 策略、文档、规则、变量持久化 | create_policy, store_rule, store_variable |
| TestCaseStore | 测试用例持久化 | create_test_case, get_test_case |

---

## 用例1：创建策略

### 业务场景
用户想要创建一个新的"员工休假政策"来验证HR系统中LLM生成的回答。

### 时序图

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API<br/>(routes.py)
    participant PS as PolicyService<br/>(policy_service.py)
    participant Store as PolicyStore<br/>(policy_store.py)
    participant FS as 文件系统

    User->>API: POST /api/v1/policies<br/>{name: "员工休假政策", description: "..."}
    Note over API: 接收HTTP请求<br/>解析JSON参数
    
    API->>PS: create_policy(CreatePolicyRequest)
    Note over PS: 验证策略名称非空<br/>记录日志
    
    PS->>Store: create_policy(name, description)
    Note over Store: 生成UUID作为策略ID<br/>创建Policy对象
    
    Store->>FS: 创建目录结构<br/>data/policies/{id}/
    FS-->>Store: 目录创建成功
    
    Store->>FS: 写入 policy.json
    FS-->>Store: 文件写入成功
    
    Store-->>PS: Policy对象
    Note over PS: 记录成功日志<br/>policy_id=xxx
    
    PS-->>API: Policy对象
    API-->>User: 201 Created<br/>{id, name, description, created_at}
```

### 调用链详解

1. **API层 (routes.py)**
   - 接收HTTP POST请求
   - 解析请求体为 `CreatePolicyRequest`
   - 调用 `PolicyService.create_policy()`

2. **服务层 (PolicyService)**
   - 验证策略名称不为空
   - 记录操作日志
   - 委托给 `PolicyStore` 执行持久化

3. **存储层 (PolicyStore)**
   - 生成唯一策略ID (UUID)
   - 创建目录结构：`data/policies/{id}/documents/`, `rules/`, `variables/`, `tests/`
   - 将策略元数据写入 `policy.json`

### 代码示例

```python
# 客户端调用
import httpx

response = httpx.post(
    "http://localhost:8000/api/v1/policies",
    json={
        "name": "员工休假政策",
        "description": "公司员工休假规则验证"
    }
)
policy = response.json()
# 返回: {"id": "007c6049-...", "name": "员工休假政策", ...}
```

---

## 用例2：添加文档并提取规则

### 业务场景
用户为"员工休假政策"添加一个包含规则和变量定义的文档。

### 时序图

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant PS as PolicyService
    participant DP as DocumentParser
    participant RE as RuleExtractor
    participant VE as VariableExtractor
    participant SC as SMTConverter
    participant Store as PolicyStore

    User->>API: POST /policies/{id}/documents<br/>{content, filename}
    API->>PS: add_document(AddDocumentRequest)
    
    Note over PS: 验证策略存在
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Policy
    
    rect rgb(240, 248, 255)
        Note over PS,DP: 步骤1: 文档解析
        PS->>DP: parse(content, filename)
        Note over DP: 验证文件格式<br/>解析markdown/txt<br/>提取章节结构
        DP-->>PS: ParsedDocument
    end
    
    PS->>Store: add_document(policy_id, filename, content)
    Store-->>PS: PolicyDocument (含document_id)
    
    rect rgb(255, 248, 240)
        Note over PS,RE: 步骤2: 规则提取
        PS->>RE: extract_rules(parsed_doc)
        Note over RE: 匹配条件规则模式<br/>"如果...则..."<br/>"只有...才能..."
        RE-->>PS: RuleExtractionResult<br/>(rules[], warnings[])
    end
    
    rect rgb(240, 255, 240)
        Note over PS,VE: 步骤3: 变量提取
        PS->>VE: extract_variables(parsed_doc)
        Note over VE: 匹配变量定义模式<br/>"var_name: 描述, 类型"<br/>推断变量类型
        VE-->>PS: VariableExtractionResult<br/>(variables[], warnings[])
    end
    
    rect rgb(255, 240, 255)
        Note over PS,SC: 步骤4: SMT转换与存储
        loop 每个变量
            PS->>SC: convert_variable(variable)
            Note over SC: 生成SMT-LIB声明<br/>(declare-const ...)
            SC-->>PS: smt_code
            PS->>Store: store_variable(policy_id, doc_id, variable, smt_code)
        end
        
        loop 每个规则
            PS->>SC: convert_rule(rule, variables)
            Note over SC: 生成SMT-LIB断言<br/>(assert (=> ...))
            SC-->>PS: smt_code
            PS->>Store: store_rule(policy_id, doc_id, rule, smt_code)
        end
    end
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Updated Policy
    PS-->>API: Policy
    API-->>User: 201 Created
```

### 调用链详解

#### 步骤1: 文档解析 (DocumentParser)
```python
# DocumentParser.parse() 内部流程
def parse(content: str, filename: str) -> ParsedDocument:
    # 1. 验证文件格式 (txt, md, markdown)
    if not self.validate_format(filename):
        raise DocumentParseError("不支持的格式", "DOC_UNSUPPORTED_FORMAT")
    
    # 2. 根据格式解析章节
    if format == "markdown":
        sections = self._parse_markdown_sections(content)  # 按#标题分割
    else:
        sections = self._parse_txt_sections(content)  # 整体作为一个章节
    
    # 3. 生成文档元数据
    return ParsedDocument(id=uuid, sections=sections, metadata=...)
```

#### 步骤2: 规则提取 (RuleExtractor)
```python
# RuleExtractor.extract_rules() 内部流程
def extract_rules(document: ParsedDocument) -> RuleExtractionResult:
    rules = []
    for section in document.sections:
        for line in section.content.split('\n'):
            # 尝试匹配条件规则: "只有正式员工才能享受10天以上的休假"
            rule = self._try_extract_conditional_rule(line, source_location)
            if rule:
                rules.append(rule)
                continue
            
            # 尝试匹配通用规则: "所有员工必须..."
            rule = self._try_extract_universal_rule(line, source_location)
            # ...
    return RuleExtractionResult(rules=rules, warnings=warnings)
```

#### 步骤3: 变量提取 (VariableExtractor)
```python
# VariableExtractor.extract_variables() 内部流程
def extract_variables(document: ParsedDocument) -> VariableExtractionResult:
    variables = []
    for line in content.split('\n'):
        # 匹配模式: "employee_type: 员工类型，枚举值包括：正式员工、临时员工"
        match = VARIABLE_PATTERN.search(line)
        if match:
            name = match.group(1)  # employee_type
            description = match.group(2)  # 员工类型
            var_type = self._infer_type_from_description(description)  # ENUM
            enum_options = self._extract_enum_options(line)  # [正式员工, 临时员工]
            variables.append(Variable(name=name, type=var_type, ...))
    return VariableExtractionResult(variables=variables)
```

#### 步骤4: SMT转换 (SMTConverter)
```python
# SMTConverter 转换示例
# 输入变量: Variable(name="employee_type", type=ENUM, options=["正式员工", "临时员工"])
# 输出SMT-LIB:
# (declare-datatypes () ((employee_type_Sort employee_type_正式员工 employee_type_临时员工)))
# (declare-const employee_type employee_type_Sort)

# 输入规则: "只有正式员工才能享受10天以上的休假"
# 输出SMT-LIB:
# (assert (=> (= employee_type employee_type_正式员工) (> vacation_days 10)))
```

### 业务示例

```python
# 添加包含规则的文档
document_content = """
# 员工休假规则

只有正式员工才能享受10天以上的休假。
如果员工年龄大于60则必须退休。

## 变量定义

employee_type: 员工类型，枚举值包括：正式员工、临时员工
vacation_days: 休假天数，整数类型
employee_age: 员工年龄，整数类型
"""

response = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/documents",
    json={"content": document_content, "filename": "rules.md"}
)
```

---

## 用例3：单个回答验证

### 业务场景
HR系统的LLM生成了一个回答："该员工是正式员工，可以享受15天的休假。"
需要验证这个回答是否符合休假政策规则。

### 时序图

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant VS as ValidationService
    participant Store as PolicyStore
    participant AA as AnswerAnalyzer
    participant VE as ValidationEngine
    participant Z3 as Z3Solver

    User->>API: POST /validate<br/>{policy_id, answer: "该员工是正式员工，可以享受15天的休假"}
    API->>VS: validate(ValidateRequest)
    
    rect rgb(240, 248, 255)
        Note over VS,Store: 步骤1: 加载策略数据
        VS->>Store: get_policy(policy_id)
        Store-->>VS: Policy
        VS->>Store: get_variables_by_policy(policy_id)
        Store-->>VS: List[StoredVariable]
        VS->>Store: get_rules_by_policy(policy_id)
        Store-->>VS: List[StoredRule]
        VS->>Store: get_policy_smt(policy_id)
        Store-->>VS: SMTCode (declarations + assertions)
    end
    
    rect rgb(255, 248, 240)
        Note over VS,AA: 步骤2: 回答分析
        VS->>AA: analyze(answer, variables)
        Note over AA: 1. 查找变量提及<br/>"正式员工" → employee_type<br/>"15天" → vacation_days
        Note over AA: 2. 匹配变量值<br/>employee_type = 正式员工<br/>vacation_days = 15
        Note over AA: 3. 生成SMT断言<br/>(assert (= employee_type 正式员工))<br/>(assert (= vacation_days 15))
        AA-->>VS: AnalysisResult<br/>(assignments[], smt_assertions[], confidence)
    end
    
    rect rgb(240, 255, 240)
        Note over VS,Z3: 步骤3: SMT验证
        VS->>VE: validate(policy_smt, rules, analysis_result, ...)
        
        VE->>VE: combine_smt(policy_smt, answer_assertions)
        Note over VE: 合并策略SMT + 回答断言<br/>生成完整SMT-LIB程序
        
        VE->>Z3: check_sat(combined_smt, options)
        Note over Z3: 解析SMT-LIB代码<br/>添加断言到求解器<br/>执行可满足性检查
        
        alt SAT (可满足)
            Z3-->>VE: SolverResult(type=SAT, model=...)
            Note over VE: 回答与规则一致<br/>状态 = VALID
        else UNSAT (不可满足)
            Z3-->>VE: SolverResult(type=UNSAT, unsat_core=...)
            Note over VE: 回答与规则矛盾<br/>状态 = INVALID
        else UNKNOWN
            Z3-->>VE: SolverResult(type=UNKNOWN, reason=...)
            Note over VE: 根据原因映射状态<br/>TOO_COMPLEX / TRANSLATION_AMBIGUOUS
        end
    end
    
    rect rgb(255, 240, 255)
        Note over VE: 步骤4: 结果解释
        VE->>VE: interpret_result(solver_result, rules, assignments, confidence)
        Note over VE: 识别违规规则<br/>检测幻觉陈述<br/>生成解释说明
        VE->>VE: generate_findings(assignments, solver_result, rules, status)
        Note over VE: 生成验证发现<br/>关联支持规则
    end
    
    VE-->>VS: ValidationResult
    VS-->>API: ValidationResult
    API-->>User: 200 OK<br/>{status: "VALID", explanation: "...", findings: [...]}
```

### 调用链详解

#### 步骤2: 回答分析 (AnswerAnalyzer)
```python
# AnswerAnalyzer.analyze() 内部流程
def analyze(answer: str, variables: List[Variable]) -> AnalysisResult:
    assignments = []
    smt_assertions = []
    
    # 1. 查找变量提及
    mentions = self._find_variable_mentions(answer, variables)
    # 例如: [("正式员工", employee_type, 5, 9), ("15天", vacation_days, 15, 18)]
    
    # 2. 为每个提及匹配值
    for var, matched_text, start, end in mentions:
        context = self._extract_value_context(answer, end)
        match_result = self.match_variable_value(context, var)
        # 例如: {"value": "正式员工", "confidence": 0.9}
        
        if match_result:
            assignment = VariableAssignment(
                variable_name=var.name,
                value=match_result["value"],
                confidence=match_result["confidence"],
                source_text=context
            )
            assignments.append(assignment)
            
            # 3. 生成SMT断言
            smt_assertion = self.convert_assignment(assignment, var)
            # 例如: "(assert (= employee_type employee_type_正式员工))"
            smt_assertions.append(smt_assertion)
    
    return AnalysisResult(
        assignments=assignments,
        smt_assertions=smt_assertions,
        overall_confidence=avg(a.confidence for a in assignments)
    )
```

#### 步骤3: SMT验证 (ValidationEngine + Z3Solver)
```python
# ValidationEngine.validate() 内部流程
async def validate(policy_smt, rules, analysis_result, ...) -> ValidationResult:
    # 1. 合并SMT代码
    combined_smt = self.combine_smt(policy_smt, analysis_result.smt_assertions)
    """
    ; 策略声明
    (declare-datatypes () ((employee_type_Sort employee_type_正式员工 employee_type_临时员工)))
    (declare-const employee_type employee_type_Sort)
    (declare-const vacation_days Int)
    
    ; 策略规则
    (assert (=> (= employee_type employee_type_正式员工) (> vacation_days 10)))
    
    ; 回答断言
    (assert (= employee_type employee_type_正式员工))
    (assert (= vacation_days 15))
    
    (check-sat)
    """
    
    # 2. 调用Z3求解器
    solver_result = await self._solver.check_sat(combined_smt, options)
    
    # 3. 解释结果
    # SAT: 15 > 10 且 employee_type = 正式员工，满足规则 → VALID
    status = self._map_solver_result_to_status(solver_result, confidence, threshold)
    
    return ValidationResult(status=status, ...)
```

### 业务示例

```python
# 验证LLM回答
response = httpx.post(
    "http://localhost:8000/api/v1/validate",
    json={
        "policy_id": policy_id,
        "answer": "该员工是正式员工，可以享受15天的休假。"
    }
)
result = response.json()
# 返回:
# {
#     "status": "VALID",
#     "explanation": "The answer is consistent with all policy rules.",
#     "findings": [
#         {"type": "CLAIM", "text": "正式员工", "result": "VALID", "confidence": 0.9},
#         {"type": "CLAIM", "text": "15天", "result": "VALID", "confidence": 0.85}
#     ]
# }
```

### 验证失败示例

```python
# 验证违规回答
response = httpx.post(
    "http://localhost:8000/api/v1/validate",
    json={
        "policy_id": policy_id,
        "answer": "该员工是临时员工，可以享受15天的休假。"  # 临时员工不能享受10天以上
    }
)
result = response.json()
# 返回:
# {
#     "status": "INVALID",
#     "explanation": "The answer contradicts one or more policy rules.",
#     "violated_rules": [
#         {"rule_text": "只有正式员工才能享受10天以上的休假", "explanation": "..."}
#     ]
# }
```

---

## 用例4：批量验证

### 业务场景
需要同时验证多个LLM生成的回答，利用并发提高效率。

### 时序图

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant VS as ValidationService
    participant Store as PolicyStore
    participant AA as AnswerAnalyzer
    participant VE as ValidationEngine
    participant Z3 as Z3Solver

    User->>API: POST /validate/batch<br/>{policy_id, answers: [...], options: {max_concurrency: 5}}
    API->>VS: batch_validate(BatchValidateRequest)
    
    rect rgb(240, 248, 255)
        Note over VS,Store: 步骤1: 加载策略数据 (一次性)
        VS->>Store: get_policy(policy_id)
        Store-->>VS: Policy
        VS->>Store: get_variables_by_policy(policy_id)
        Store-->>VS: List[StoredVariable]
        VS->>Store: get_rules_by_policy(policy_id)
        Store-->>VS: List[StoredRule]
    end
    
    Note over VS: 创建信号量<br/>Semaphore(max_concurrency=5)
    
    rect rgb(255, 248, 240)
        Note over VS,Z3: 步骤2: 并行验证
        par 并行处理 answer_1
            VS->>VS: _validate_single_answer(answer_1)
            VS->>AA: analyze(answer_1, variables)
            AA-->>VS: AnalysisResult_1
            VS->>VE: validate(...)
            VE->>Z3: check_sat(...)
            Z3-->>VE: SolverResult_1
            VE-->>VS: ValidationResult_1
        and 并行处理 answer_2
            VS->>VS: _validate_single_answer(answer_2)
            VS->>AA: analyze(answer_2, variables)
            AA-->>VS: AnalysisResult_2
            VS->>VE: validate(...)
            VE->>Z3: check_sat(...)
            Z3-->>VE: SolverResult_2
            VE-->>VS: ValidationResult_2
        and 并行处理 answer_N
            Note over VS: ... 更多并行验证<br/>受信号量限制
        end
    end
    
    rect rgb(240, 255, 240)
        Note over VS: 步骤3: 汇总结果
        VS->>VS: 统计 valid/invalid/unknown/failed
        VS->>VS: 计算总耗时
    end
    
    VS-->>API: BatchValidationResult<br/>{results: [...], summary: {...}}
    API-->>User: 200 OK
```

### 调用链详解

```python
# ValidationService.batch_validate() 内部流程
async def batch_validate(request: BatchValidateRequest) -> BatchValidationResult:
    # 1. 加载策略数据 (只加载一次，复用)
    variables, rules = await self._get_policy_data(request.policy_id)
    
    # 2. 创建信号量控制并发
    max_concurrency = request.options.max_concurrency or 5
    semaphore = asyncio.Semaphore(max_concurrency)
    
    async def validate_with_semaphore(index, answer):
        async with semaphore:  # 限制同时执行的任务数
            return await self._validate_single_answer(
                policy_id, answer, variables, rules, options, index
            )
    
    # 3. 创建并行任务
    tasks = [
        validate_with_semaphore(i, answer)
        for i, answer in enumerate(request.answers)
    ]
    
    # 4. 并行执行所有任务
    task_results = await asyncio.gather(*tasks)
    
    # 5. 汇总统计
    summary = BatchSummary(
        total=len(request.answers),
        valid=count(r.status == VALID),
        invalid=count(r.status == INVALID),
        unknown=count(other statuses),
        failed=count(execution errors),
        total_time_ms=elapsed_time
    )
    
    return BatchValidationResult(results=results, summary=summary)
```

### 业务示例

```python
# 批量验证多个回答
response = httpx.post(
    "http://localhost:8000/api/v1/validate/batch",
    json={
        "policy_id": policy_id,
        "answers": [
            "该员工是正式员工，可以享受15天的休假。",
            "该员工是临时员工，可以享受5天的休假。",
            "该员工是临时员工，可以享受20天的休假。",  # 违规
        ],
        "options": {
            "max_concurrency": 3,
            "timeout_ms": 30000
        }
    }
)
result = response.json()
# 返回:
# {
#     "summary": {"total": 3, "valid": 2, "invalid": 1, "total_time_ms": 150},
#     "results": [
#         {"status": "VALID", ...},
#         {"status": "VALID", ...},
#         {"status": "INVALID", "violated_rules": [...]}
#     ]
# }
```

---

## 用例5：测试用例管理与执行

### 业务场景
为策略创建测试用例，验证策略配置是否正确。

### 时序图 - 创建测试用例

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant TS as TestService
    participant TCS as TestCaseStore
    participant FS as 文件系统

    User->>API: POST /policies/{id}/tests<br/>{name, query, content, expected_status}
    API->>TS: create_test_case(...)
    
    TS->>TCS: create_test_case(policy_id, name, query, content, expected_status, ...)
    Note over TCS: 验证策略存在<br/>生成测试用例ID
    
    TCS->>FS: 写入 tests/{test_id}.json
    FS-->>TCS: 写入成功
    
    TCS-->>TS: TestCase
    TS-->>API: TestCase
    API-->>User: 201 Created
```

### 时序图 - 运行单个测试

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant TS as TestService
    participant TCS as TestCaseStore
    participant VS as ValidationService
    participant VE as ValidationEngine

    User->>API: POST /policies/{id}/tests/{test_id}/run
    API->>TS: run_test(test_case_id)
    
    rect rgb(240, 248, 255)
        Note over TS,TCS: 步骤1: 加载测试用例
        TS->>TCS: get_test_case(test_case_id)
        TCS-->>TS: TestCase<br/>{content, expected_status, ...}
    end
    
    rect rgb(255, 248, 240)
        Note over TS,VE: 步骤2: 执行验证
        TS->>VS: validate(ValidateRequest)
        Note over VS: 执行完整验证流程<br/>(参见用例3)
        VS-->>TS: ValidationResult<br/>{actual_status, ...}
    end
    
    rect rgb(240, 255, 240)
        Note over TS: 步骤3: 比较结果
        TS->>TS: passed = (expected_status == actual_status)
        
        alt 测试失败
            TS->>TS: _generate_diff_explanation()
            Note over TS: 生成差异说明<br/>分析可能原因
            TS->>TS: _generate_debug_info()
            Note over TS: 生成调试信息<br/>翻译详情、规则匹配
        end
    end
    
    TS-->>API: TestResult<br/>{passed, expected_status, actual_status, diff_explanation, debug_info}
    API-->>User: 200 OK
```

### 时序图 - 运行所有测试

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant TS as TestService
    participant TCS as TestCaseStore
    participant VS as ValidationService

    User->>API: POST /policies/{id}/tests/run
    API->>TS: run_all_tests(policy_id)
    
    TS->>TCS: get_test_cases_by_policy(policy_id)
    TCS-->>TS: List[TestCase]
    
    loop 每个测试用例
        TS->>TS: run_test(test_case.id)
        Note over TS: 执行单个测试<br/>(参见上图)
        TS->>TS: 记录结果 (passed/failed)
    end
    
    TS->>TS: 汇总测试结果
    Note over TS: passed_count, failed_count<br/>total_execution_time
    
    TS-->>API: TestSuiteResult<br/>{total_tests, passed, failed, results[], execution_time_ms}
    API-->>User: 200 OK
```

### 调用链详解

```python
# TestService.run_test() 内部流程
async def run_test(test_case_id: str) -> TestResult:
    # 1. 加载测试用例
    test_case = await self.test_case_store.get_test_case(test_case_id)
    
    # 2. 构建验证请求
    validate_request = ValidateRequest(
        policy_id=test_case.policy_id,
        answer=test_case.content,
        options=ValidationOptions(
            confidence_threshold=test_case.confidence_threshold,
            include_debug_info=True  # 测试总是包含调试信息
        )
    )
    
    # 3. 执行验证
    validation_result = await self.validation_service.validate(validate_request)
    
    # 4. 比较预期与实际
    passed = validation_result.status == test_case.expected_status
    
    # 5. 生成差异说明和调试信息 (如果失败)
    if not passed:
        diff_explanation = self._generate_diff_explanation(
            expected_status=test_case.expected_status,
            actual_status=validation_result.status,
            validation_explanation=validation_result.explanation
        )
        debug_info = self._generate_debug_info(validation_result, ...)
    
    return TestResult(
        test_case_id=test_case_id,
        passed=passed,
        expected_status=test_case.expected_status,
        actual_status=validation_result.status,
        diff_explanation=diff_explanation,
        debug_info=debug_info
    )
```

### 业务示例

```python
# 创建测试用例
test_case = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/tests",
    json={
        "name": "正式员工休假验证",
        "query": "正式员工可以休多少天假？",
        "content": "该员工是正式员工，可以享受15天的休假。",
        "expected_status": "VALID",
        "confidence_threshold": 0.8
    }
).json()

# 运行单个测试
result = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/tests/{test_case['id']}/run"
).json()
# 返回:
# {
#     "passed": true,
#     "expected_status": "VALID",
#     "actual_status": "VALID"
# }

# 运行所有测试
suite_result = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/tests/run"
).json()
# 返回:
# {
#     "total_tests": 5,
#     "passed": 4,
#     "failed": 1,
#     "execution_time_ms": 500,
#     "results": [...]
# }
```

---

## 用例6：文档更新

### 业务场景
策略规则发生变化，需要更新文档内容，系统自动重新提取规则和变量。

### 时序图

```mermaid
sequenceDiagram
    participant User as 用户/客户端
    participant API as REST API
    participant PS as PolicyService
    participant Store as PolicyStore
    participant DP as DocumentParser
    participant RE as RuleExtractor
    participant VE as VariableExtractor
    participant SC as SMTConverter

    User->>API: PUT /policies/{id}/documents/{doc_id}<br/>{content: "新内容"}
    API->>PS: update_document(policy_id, document_id, content)
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Policy (含文档列表)
    
    Note over PS: 查找目标文档<br/>获取filename
    
    rect rgb(255, 240, 240)
        Note over PS,Store: 步骤1: 清理旧数据
        PS->>Store: get_rules_by_document(document_id)
        Store-->>PS: List[StoredRule]
        loop 每个旧规则
            PS->>Store: delete_rule(rule.id)
        end
        
        PS->>Store: get_variables_by_document(document_id)
        Store-->>PS: List[StoredVariable]
        loop 每个旧变量
            PS->>Store: delete_variable(variable.id)
        end
    end
    
    rect rgb(240, 248, 255)
        Note over PS,DP: 步骤2: 解析新内容
        PS->>DP: parse(content, filename)
        DP-->>PS: ParsedDocument
    end
    
    PS->>Store: update_document(policy_id, document_id, content)
    
    rect rgb(240, 255, 240)
        Note over PS,SC: 步骤3: 提取并存储新规则/变量
        PS->>RE: extract_rules(parsed_doc)
        RE-->>PS: RuleExtractionResult
        
        PS->>VE: extract_variables(parsed_doc)
        VE-->>PS: VariableExtractionResult
        
        loop 每个新变量
            PS->>SC: convert_variable(variable)
            SC-->>PS: smt_code
            PS->>Store: store_variable(...)
        end
        
        loop 每个新规则
            PS->>SC: convert_rule(rule, variables)
            SC-->>PS: smt_code
            PS->>Store: store_rule(...)
        end
    end
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Updated Policy
    PS-->>API: Policy
    API-->>User: 200 OK
```

---

## 业务场景示例

### 完整业务流程示例

以下是一个完整的业务场景，展示从创建策略到验证回答的全流程：

```python
import httpx

# ============================================================================
# 场景：HR系统需要验证LLM生成的员工休假回答
# ============================================================================

# 步骤1: 创建策略
policy = httpx.post(
    "http://localhost:8000/api/v1/policies",
    json={
        "name": "员工休假政策",
        "description": "验证HR系统LLM回答是否符合公司休假规则"
    }
).json()
policy_id = policy["id"]
print(f"✅ 策略创建成功: {policy_id}")

# 步骤2: 添加规则文档
document_content = """
# 员工休假规则

## 基本规则
只有正式员工才能享受10天以上的休假。
如果员工工龄大于5年则可以额外获得5天休假。
所有员工每年必须至少休假5天。

## 变量定义
employee_type: 员工类型，枚举值包括：正式员工、临时员工、实习生
vacation_days: 休假天数，整数类型
years_of_service: 工龄年数，整数类型
"""

httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/documents",
    json={"content": document_content, "filename": "vacation_rules.md"}
)
print("✅ 规则文档添加成功")

# 步骤3: 创建测试用例
test_cases = [
    {
        "name": "正式员工15天休假",
        "query": "正式员工可以休多少天假？",
        "content": "该员工是正式员工，可以享受15天的休假。",
        "expected_status": "VALID"
    },
    {
        "name": "临时员工15天休假-应失败",
        "query": "临时员工可以休多少天假？",
        "content": "该员工是临时员工，可以享受15天的休假。",
        "expected_status": "INVALID"
    },
    {
        "name": "临时员工5天休假",
        "query": "临时员工可以休多少天假？",
        "content": "该员工是临时员工，可以享受5天的休假。",
        "expected_status": "VALID"
    }
]

for tc in test_cases:
    httpx.post(
        f"http://localhost:8000/api/v1/policies/{policy_id}/tests",
        json=tc
    )
print(f"✅ 创建了 {len(test_cases)} 个测试用例")

# 步骤4: 运行所有测试
suite_result = httpx.post(
    f"http://localhost:8000/api/v1/policies/{policy_id}/tests/run"
).json()
print(f"✅ 测试结果: {suite_result['passed']}/{suite_result['total_tests']} 通过")

# 步骤5: 验证实际LLM回答
llm_answers = [
    "根据公司政策，该正式员工可以享受15天的年假。",
    "该临时员工今年可以休8天假期。",  # 可能违规
    "作为实习生，您可以享受3天的休假。",
]

batch_result = httpx.post(
    "http://localhost:8000/api/v1/validate/batch",
    json={
        "policy_id": policy_id,
        "answers": llm_answers,
        "options": {"max_concurrency": 3}
    }
).json()

print("\n📊 验证结果汇总:")
print(f"   总数: {batch_result['summary']['total']}")
print(f"   有效: {batch_result['summary']['valid']}")
print(f"   无效: {batch_result['summary']['invalid']}")

for i, result in enumerate(batch_result['results']):
    status_icon = "✅" if result['status'] == "VALID" else "❌"
    print(f"\n{status_icon} 回答 {i+1}: {result['status']}")
    print(f"   说明: {result['explanation']}")
    if result.get('violated_rules'):
        for rule in result['violated_rules']:
            print(f"   ⚠️ 违规: {rule['rule_text']}")
```

### 数据流向总结

```
用户请求
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│                        REST API / Web UI                         │
│  接收请求 → 参数验证 → 调用服务 → 格式化响应                      │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│                         Service Layer                            │
│  PolicyService: 策略管理、文档处理协调                            │
│  ValidationService: 验证流程协调、并发控制                        │
│  TestService: 测试执行、结果比较                                  │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│                          Core Layer                              │
│  DocumentParser → RuleExtractor → VariableExtractor              │
│       ↓                                                          │
│  SMTConverter → AnswerAnalyzer → ValidationEngine → Z3Solver     │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│                        Storage Layer                             │
│  PolicyStore: 策略/文档/规则/变量 JSON持久化                      │
│  TestCaseStore: 测试用例 JSON持久化                               │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│                        File System                               │
│  data/policies/{id}/policy.json                                  │
│  data/policies/{id}/documents/{doc_id}.json                      │
│  data/policies/{id}/rules/{rule_id}.json                         │
│  data/policies/{id}/variables/{var_id}.json                      │
│  data/policies/{id}/tests/{test_id}.json                         │
│  data/policies/{id}/combined.smt2                                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 附录：验证状态说明

| 状态 | SMT结果 | 说明 | 业务含义 |
|------|---------|------|----------|
| VALID | SAT + 高置信度 | 回答与规则一致 | LLM回答正确，可以信任 |
| INVALID | UNSAT | 回答与规则矛盾 | LLM回答错误，需要修正 |
| SATISFIABLE | SAT + 低置信度 | 满足规则但置信度低 | 需要人工复核 |
| IMPOSSIBLE | 解析失败 | 前提或策略冲突 | 策略配置有问题 |
| TRANSLATION_AMBIGUOUS | UNKNOWN | 翻译模糊 | 需要更多上下文 |
| TOO_COMPLEX | UNKNOWN (超时) | 输入过于复杂 | 简化输入或增加超时 |
| NO_TRANSLATIONS | 无变量匹配 | 回答与策略无关 | 回答不在策略范围内 |
