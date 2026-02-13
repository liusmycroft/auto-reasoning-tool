# SMT Guardrails 系统架构文档

本文档描述了 SMT Guardrails 系统的组件交互和时序流程。

## 系统概述

SMT Guardrails 是一个基于 SMT 求解器的规则验证系统，用于验证 LLM 生成的回答是否符合预定义的策略规则。

## 系统架构图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Web UI / REST API                               │
│                           (FastAPI + Vue.js)                                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Service Layer                                   │
│  ┌─────────────────┐  ┌──────────────────────┐  ┌─────────────────────┐    │
│  │  PolicyService  │  │  ValidationService   │  │    TestService      │    │
│  └─────────────────┘  └──────────────────────┘  └─────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                               Core Layer                                     │
│  ┌────────────────┐  ┌───────────────┐  ┌──────────────────┐               │
│  │ DocumentParser │  │ RuleExtractor │  │ VariableExtractor│               │
│  └────────────────┘  └───────────────┘  └──────────────────┘               │
│  ┌────────────────┐  ┌───────────────┐  ┌──────────────────┐               │
│  │  SMTConverter  │  │AnswerAnalyzer │  │ ValidationEngine │               │
│  └────────────────┘  └───────────────┘  └──────────────────┘               │
│  ┌────────────────┐                                                         │
│  │   Z3Solver     │                                                         │
│  └────────────────┘                                                         │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                             Storage Layer                                    │
│  ┌─────────────────────┐        ┌─────────────────────┐                     │
│  │    PolicyStore      │        │   TestCaseStore     │                     │
│  └─────────────────────┘        └─────────────────────┘                     │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
                            ┌─────────────────┐
                            │   File System   │
                            │  (JSON Files)   │
                            └─────────────────┘
```

## 时序交互图

### 1. 创建策略并添加文档流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant PS as PolicyService
    participant DP as DocumentParser
    participant RE as RuleExtractor
    participant VE as VariableExtractor
    participant SC as SMTConverter
    participant Store as PolicyStore

    Client->>API: POST /policies (name, description)
    API->>PS: create_policy(request)
    PS->>Store: create_policy(name, description)
    Store-->>PS: Policy
    PS-->>API: Policy
    API-->>Client: 201 Created (Policy)

    Client->>API: POST /policies/{id}/documents (content, filename)
    API->>PS: add_document(request)
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Policy
    
    PS->>DP: parse(content, filename)
    DP-->>PS: ParsedDocument
    
    PS->>Store: add_document(policy_id, filename, content)
    Store-->>PS: PolicyDocument
    
    PS->>RE: extract_rules(parsed_doc)
    RE-->>PS: RuleExtractionResult
    
    PS->>VE: extract_variables(parsed_doc)
    VE-->>PS: VariableExtractionResult
    
    loop 每个变量
        PS->>SC: convert_variable(variable)
        SC-->>PS: smt_code
        PS->>Store: store_variable(policy_id, doc_id, variable, smt_code)
    end
    
    loop 每个规则
        PS->>SC: convert_rule(rule, variables)
        SC-->>PS: smt_code
        PS->>Store: store_rule(policy_id, doc_id, rule, smt_code)
    end
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Updated Policy
    PS-->>API: Policy
    API-->>Client: 201 Created (Policy with documents)
```

### 2. 单个回答验证流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant VS as ValidationService
    participant Store as PolicyStore
    participant AA as AnswerAnalyzer
    participant VE as ValidationEngine
    participant Z3 as Z3Solver

    Client->>API: POST /validate (policy_id, answer)
    API->>VS: validate(request)
    
    VS->>Store: get_policy(policy_id)
    Store-->>VS: Policy
    
    VS->>Store: get_variables_by_policy(policy_id)
    Store-->>VS: List[StoredVariable]
    
    VS->>Store: get_rules_by_policy(policy_id)
    Store-->>VS: List[StoredRule]
    
    VS->>Store: get_policy_smt(policy_id)
    Store-->>VS: SMTCode
    
    VS->>AA: analyze(answer, variables)
    Note over AA: 解析回答文本<br/>匹配变量定义<br/>生成变量赋值<br/>计算置信度
    AA-->>VS: AnalysisResult (assignments, smt_assertions)
    
    VS->>VE: validate(policy_id, policy_smt, rules, analysis_result, answer, options)
    
    VE->>VE: combine_smt(policy_smt, answer_assertions)
    Note over VE: 合并策略SMT代码<br/>和回答断言
    
    VE->>Z3: check_sat(combined_smt, options)
    Note over Z3: 调用Z3求解器<br/>检查可满足性
    Z3-->>VE: SolverResult (SAT/UNSAT/UNKNOWN)
    
    VE->>VE: interpret_result(solver_result, rules, assignments, confidence)
    Note over VE: 映射求解器结果到验证状态<br/>识别违规规则<br/>检测幻觉陈述
    
    VE->>VE: generate_findings(assignments, solver_result, rules, status)
    Note over VE: 生成验证发现
    
    VE-->>VS: ValidationResult
    VS-->>API: ValidationResult
    API-->>Client: 200 OK (ValidationResult)
```

### 3. 批量验证流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant VS as ValidationService
    participant Store as PolicyStore
    participant AA as AnswerAnalyzer
    participant VE as ValidationEngine
    participant Z3 as Z3Solver

    Client->>API: POST /validate/batch (policy_id, answers[])
    API->>VS: batch_validate(request)
    
    VS->>Store: get_policy(policy_id)
    Store-->>VS: Policy
    
    VS->>Store: get_variables_by_policy(policy_id)
    Store-->>VS: List[StoredVariable]
    
    VS->>Store: get_rules_by_policy(policy_id)
    Store-->>VS: List[StoredRule]
    
    Note over VS: 创建信号量控制并发<br/>max_concurrency
    
    par 并行处理每个回答
        VS->>VS: _validate_single_answer(answer_1)
        VS->>AA: analyze(answer_1, variables)
        AA-->>VS: AnalysisResult
        VS->>VE: validate(...)
        VE->>Z3: check_sat(...)
        Z3-->>VE: SolverResult
        VE-->>VS: ValidationResult_1
    and
        VS->>VS: _validate_single_answer(answer_2)
        VS->>AA: analyze(answer_2, variables)
        AA-->>VS: AnalysisResult
        VS->>VE: validate(...)
        VE->>Z3: check_sat(...)
        Z3-->>VE: SolverResult
        VE-->>VS: ValidationResult_2
    and
        VS->>VS: _validate_single_answer(answer_N)
        Note over VS: ... 更多并行验证
    end
    
    VS->>VS: 汇总结果统计
    Note over VS: 计算 valid/invalid/unknown/failed 数量<br/>计算总耗时
    
    VS-->>API: BatchValidationResult (results[], summary)
    API-->>Client: 200 OK (BatchValidationResult)
```

### 4. 测试用例执行流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant TS as TestService
    participant TCS as TestCaseStore
    participant VS as ValidationService
    participant VE as ValidationEngine

    Client->>API: POST /policies/{id}/tests/{test_id}/run
    API->>TS: run_test(test_case_id)
    
    TS->>TCS: get_test_case(test_case_id)
    TCS-->>TS: TestCase
    
    TS->>VS: validate(ValidateRequest)
    Note over VS: 执行完整验证流程<br/>(参见验证流程图)
    VS-->>TS: ValidationResult
    
    TS->>TS: 比较 expected_status vs actual_status
    
    alt 测试通过
        TS->>TS: passed = true
    else 测试失败
        TS->>TS: passed = false
        TS->>TS: _generate_diff_explanation()
        Note over TS: 生成差异说明<br/>分析可能原因
        TS->>TS: _generate_debug_info()
        Note over TS: 生成调试信息<br/>翻译详情、规则匹配
    end
    
    TS-->>API: TestResult
    API-->>Client: 200 OK (TestResult)
```

### 5. 运行所有测试流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant TS as TestService
    participant TCS as TestCaseStore
    participant VS as ValidationService

    Client->>API: POST /policies/{id}/tests/run
    API->>TS: run_all_tests(policy_id)
    
    TS->>TCS: get_test_cases_by_policy(policy_id)
    TCS-->>TS: List[TestCase]
    
    loop 每个测试用例
        TS->>TS: run_test(test_case.id)
        Note over TS: 执行单个测试<br/>(参见测试执行流程)
        TS->>TS: 记录结果 (passed/failed)
    end
    
    TS->>TS: 汇总测试结果
    Note over TS: 计算 passed/failed 数量<br/>计算总执行时间
    
    TS-->>API: TestSuiteResult
    API-->>Client: 200 OK (TestSuiteResult)
```

### 6. 文档更新流程

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant API as REST API
    participant PS as PolicyService
    participant Store as PolicyStore
    participant DP as DocumentParser
    participant RE as RuleExtractor
    participant VE as VariableExtractor
    participant SC as SMTConverter

    Client->>API: PUT /policies/{id}/documents/{doc_id} (content)
    API->>PS: update_document(policy_id, document_id, content)
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Policy
    
    PS->>DP: parse(content, filename)
    DP-->>PS: ParsedDocument
    
    Note over PS: 删除旧的规则和变量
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
    
    PS->>Store: update_document(policy_id, document_id, content)
    
    Note over PS: 提取并存储新的规则和变量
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
    
    PS->>Store: get_policy(policy_id)
    Store-->>PS: Updated Policy
    PS-->>API: Policy
    API-->>Client: 200 OK (Policy)
```

## 组件职责说明

### API 层
- **REST API (FastAPI)**: 提供 RESTful HTTP 接口
- **Web UI (Vue.js)**: 提供可视化交互界面，使用 Vue.js 单页应用

### 服务层
- **PolicyService**: 策略管理，协调文档解析、规则提取、变量提取和 SMT 转换
- **ValidationService**: 验证服务，支持单个和批量验证，并发控制
- **TestService**: 测试管理，执行测试用例，生成测试报告

### 核心层
- **DocumentParser**: 解析 txt 和 markdown 文档
- **RuleExtractor**: 从文档中提取规则（条件规则、通用规则、约束规则）
- **VariableExtractor**: 从文档中提取变量定义（BOOL、INT、NUMBER、ENUM）
- **SMTConverter**: 将规则和变量转换为 SMT-LIB 格式
- **AnswerAnalyzer**: 分析 LLM 回答，匹配变量，生成赋值
- **ValidationEngine**: 组合 SMT 代码，调用求解器，解释结果
- **Z3Solver**: Z3 SMT 求解器适配器

### 存储层
- **PolicyStore**: 策略、文档、规则、变量的持久化存储
- **TestCaseStore**: 测试用例的持久化存储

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

## 数据流向

1. **策略创建**: Client → API → PolicyService → PolicyStore → File System
2. **文档添加**: Client → API → PolicyService → DocumentParser → RuleExtractor/VariableExtractor → SMTConverter → PolicyStore
3. **验证请求**: Client → API → ValidationService → AnswerAnalyzer → ValidationEngine → Z3Solver → ValidationResult
4. **测试执行**: Client → API → TestService → ValidationService → TestResult
