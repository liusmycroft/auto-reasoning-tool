# 实现计划: SMT Guardrails

## 概述

基于SMT求解器的规则验证系统，使用Python实现。系统将自然语言规则转换为SMT-LIB格式，通过Z3求解器进行形式化验证，检测LLM回答是否违反预定义规则。

## 任务

- [x] 1. 项目初始化和基础设施
  - [x] 1.1 创建项目目录结构和配置文件
    - 创建 `src/` 目录结构：`core/`, `services/`, `storage/`, `api/`
    - 创建 `pyproject.toml` 配置文件
    - 创建 `requirements.txt` 依赖文件（z3-solver, pydantic, fastapi等）
    - _需求: 1.1, 1.2_
  
  - [x] 1.2 定义核心数据模型
    - 使用Pydantic定义所有数据模型：Policy, Rule, Variable, ValidationResult等
    - 定义枚举类型：ValidationStatus, VariableType, FindingType等
    - _需求: 2.1, 2.2, 6.1_

- [x] 2. 文档解析模块
  - [x] 2.1 实现DocumentParser类
    - 实现 `parse()` 方法解析txt和markdown文档
    - 实现 `validate_format()` 方法验证文件格式
    - 实现markdown结构解析（标题、列表等）
    - _需求: 1.1, 1.2, 1.3, 1.4, 1.5_
  
  - [x] 2.2 编写DocumentParser属性测试
    - **Property 1: 文档解析保留内容**
    - **验证: 需求 1.1, 1.2, 1.5**
  
  - [x] 2.3 编写DocumentParser单元测试
    - 测试空文档、不支持格式等边界情况
    - _需求: 1.3, 1.4_

- [x] 3. 规则和变量提取模块
  - [x] 3.1 实现RuleExtractor类
    - 实现 `extract_rules()` 方法从文档提取规则
    - 实现条件性规则解析（条件和结论部分）
    - 实现数值约束解析（比较运算符和数值）
    - _需求: 2.1, 2.3, 2.4_
  
  - [x] 3.2 实现VariableExtractor类
    - 实现 `extract_variables()` 方法从文档提取变量定义
    - 支持BOOL、INT、NUMBER、ENUM四种变量类型
    - 实现枚举选项解析
    - 实现翻译提示解析
    - _需求: 2.2, 2.6, 2.7_
  
  - [x] 3.3 编写规则提取属性测试
    - **Property 3: 规则提取完整性**
    - **验证: 需求 2.1, 2.3**
  
  - [x] 3.4 编写变量提取属性测试
    - **Property 5: 变量提取完整性**
    - **Property 6: 变量类型正确性**
    - **验证: 需求 2.2**

- [x] 4. 检查点 - 确保所有测试通过
  - 确保所有测试通过，如有问题请询问用户。

- [x] 5. SMT转换模块
  - [x] 5.1 实现SMTConverter类
    - 实现 `convert_rule()` 方法将规则转换为SMT-LIB断言
    - 实现 `convert_variable()` 方法将变量转换为SMT-LIB声明
    - 实现 `convert_all()` 方法批量转换并生成完整SMT-LIB代码
    - 实现枚举类型的SMT-LIB声明生成
    - _需求: 3.1, 3.2, 3.3, 3.4, 3.5_
  
  - [x] 5.2 编写SMT转换属性测试
    - **Property 7: SMT-LIB语法正确性**
    - **验证: 需求 3.1, 3.3**

- [x] 6. Z3求解器适配器
  - [x] 6.1 实现Z3Solver类
    - 实现 `check_sat()` 方法调用Z3检查可满足性
    - 实现超时处理
    - 实现UNSAT核心提取
    - 实现模型提取
    - _需求: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_
  
  - [x] 6.2 编写Z3Solver单元测试
    - 测试SAT、UNSAT、UNKNOWN三种情况
    - 测试超时处理
    - _需求: 5.5, 5.6_

- [x] 7. 回答分析模块
  - [x] 7.1 实现AnswerAnalyzer类
    - 实现 `analyze()` 方法解析LLM回答
    - 实现变量匹配和赋值生成
    - 实现置信度计算
    - 实现 `convert_assignment()` 方法将赋值转换为SMT-LIB断言
    - _需求: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_
  
  - [x] 7.2 编写AnswerAnalyzer属性测试
    - **Property 10: 变量赋值置信度**
    - **验证: 需求 4.1, 4.2**

- [x] 8. 检查点 - 确保所有测试通过
  - 确保所有测试通过，如有问题请询问用户。

- [x] 9. 验证引擎模块
  - [x] 9.1 实现ValidationEngine类
    - 实现 `validate()` 方法执行验证
    - 实现 `combine_smt()` 方法组合策略规则和回答断言
    - 实现 `interpret_result()` 方法解释求解器结果
    - 实现 `generate_findings()` 方法生成调查发现
    - 实现7种验证状态的映射逻辑
    - _需求: 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4_
  
  - [x] 9.2 编写ValidationEngine属性测试
    - **Property 11: 求解器结果映射一致性**
    - **Property 12: 矛盾陈述检测**
    - **Property 13: 符合规则验证**
    - **验证: 需求 5.2, 5.3, 5.4, 6.2, 6.4**
  
  - [x] 9.3 编写ValidationEngine单元测试
    - 测试INVALID结果完整性
    - 测试验证结果元数据完整性
    - _需求: 6.5, 6.6, 6.7, 6.8, 6.9, 6.10_

- [x] 10. 存储层模块
  - [x] 10.1 实现PolicyStore类
    - 实现策略CRUD操作
    - 实现文档管理操作
    - 实现规则存储和查询
    - 实现变量存储和查询
    - 实现SMT-LIB代码管理
    - 实现JSON文件持久化
    - _需求: 7.1, 7.2, 7.3, 7.4, 7.5_
  
  - [x] 10.2 实现TestCaseStore类
    - 实现测试用例CRUD操作
    - _需求: 9.1_
  
  - [x] 10.3 编写PolicyStore属性测试
    - **Property 9: 知识库存储round-trip**
    - **Property 16: 知识库CRUD一致性**
    - **Property 17: 按文档来源查询正确性**
    - **验证: 需求 3.6, 7.1, 7.2, 7.3, 7.4, 7.5**

- [x] 11. 检查点 - 确保所有测试通过
  - 确保所有测试通过，如有问题请询问用户。

- [x] 12. 服务层模块
  - [x] 12.1 实现PolicyService类
    - 实现 `create_policy()` 方法
    - 实现 `add_document()` 方法（协调解析、提取、转换）
    - 实现 `update_document()` 方法
    - 实现 `delete_policy()` 方法
    - _需求: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7_
  
  - [x] 12.2 实现ValidationService类
    - 实现 `validate()` 方法
    - 实现 `batch_validate()` 方法
    - 实现并发控制
    - _需求: 10.1, 10.2, 10.3, 10.4_
  
  - [x] 12.3 实现TestService类
    - 实现 `create_test_case()` 方法
    - 实现 `run_test()` 方法
    - 实现 `run_all_tests()` 方法
    - _需求: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_
  
  - [x] 12.4 编写服务层属性测试
    - **Property 18: 策略标识符唯一性**
    - **Property 19: 策略文档关联**
    - **Property 20: 策略删除级联**
    - **验证: 需求 8.1, 8.2, 8.3, 8.4**

- [x] 13. 批量操作和测试执行
  - [x] 13.1 编写批量验证属性测试
    - **Property 23: 批量验证结果完整性**
    - **Property 24: 批量验证错误隔离**
    - **验证: 需求 10.1, 10.2, 10.4**
  
  - [x] 13.2 编写测试执行属性测试
    - **Property 21: 测试用例执行一致性**
    - **Property 22: 批量测试结果完整性**
    - **验证: 需求 9.1, 9.2, 9.3**

- [x] 14. API层模块
  - [x] 14.1 实现REST API控制器
    - 使用FastAPI实现策略管理API
    - 实现验证API
    - 实现测试管理API
    - 实现错误处理中间件
    - _需求: 所有API相关需求_
  
  - [x] 14.2 编写API集成测试
    - 测试端到端流程
    - 测试错误处理
    - _需求: 所有需求_

- [x] 15. 最终检查点 - 确保所有测试通过
  - 确保所有测试通过，如有问题请询问用户。

## 备注

- 标记 `*` 的任务为可选任务，可跳过以加快MVP开发
- 每个任务引用具体需求以保证可追溯性
- 检查点确保增量验证
- 属性测试验证通用正确性属性
- 单元测试验证特定示例和边界情况
- 使用 `pytest` 作为测试框架
- 使用 `hypothesis` 作为属性测试库
