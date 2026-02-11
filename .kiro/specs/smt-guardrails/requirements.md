# 需求文档

## 简介

SMT Guardrails是一个基于SMT求解器的规则验证系统，类似于AWS Bedrock Guardrails的自动推理检查功能。该系统允许用户创建自动推理策略（Automated Reasoning Policy），上传包含事实和规则的文档，然后验证LLM生成的回答是否违反这些规则。系统通过将自然语言规则转换为SMT-LIB格式，并使用Z3等SMT求解器进行形式化验证，从而提供数学上可证明的规则检查能力，有效防止LLM幻觉导致的错误信息。

## 术语表

- **SMT_Solver**: 可满足性模理论求解器，用于判断逻辑公式是否可满足的工具（如Z3）
- **SMT_LIB**: SMT求解器的标准输入语言格式
- **Reasoning_Policy**: 自动推理策略，包含一组规则和变量的集合，用于验证LLM回答
- **Policy_Document**: 策略文档，用户上传的包含规则和变量定义的源文档
- **Document_Parser**: 文档解析器，负责从上传的文档中提取内容
- **Rule_Extractor**: 规则提取器，负责从解析后的文档中识别和提取规则
- **Variable_Extractor**: 变量提取器，负责从解析后的文档中识别和提取变量定义
- **Variable**: 变量，代表策略中的概念，用于将自然语言转换为形式逻辑时进行赋值
- **Variable_Type**: 变量类型，包括BOOL（布尔）、INT（整数）、NUMBER（数值）、ENUM（枚举）
- **SMT_Converter**: SMT转换器，负责将提取的规则和变量转换为SMT-LIB格式
- **Answer_Analyzer**: 回答分析器，负责解析LLM回答并根据变量定义生成赋值
- **Variable_Assignment**: 变量赋值，将自然语言翻译为形式逻辑时对变量的赋值
- **Validation_Engine**: 验证引擎，负责调用SMT求解器并解释验证结果
- **PolicyStore**: 策略存储，存储策略的规则、变量和SMT-LIB表示
- **Validation_Result**: 验证结果，包含多种状态：VALID、INVALID、SATISFIABLE、IMPOSSIBLE、TRANSLATION_AMBIGUOUS、TOO_COMPLEX、NO_TRANSLATIONS
- **Test_Case**: 测试用例，用于验证策略是否正确配置的预定义问答对
- **Finding**: 调查发现，测试问题和答案中的事实声明，包含前提和声明两种类型
- **Confidence**: 置信度，翻译自然语言到形式逻辑时的确定程度（0.0到1.0）
- **Hallucination**: 幻觉，LLM生成的与规则矛盾或无法验证的内容

## 需求

### 需求1：文档上传与解析

**用户故事：** 作为系统管理员，我希望能够上传包含规则和事实的文档，以便系统能够学习和存储这些规则用于后续验证。

#### 验收标准

1.1 WHEN 用户上传txt格式的文档 THEN Document_Parser SHALL 成功解析文档内容并返回解析结果
1.2 WHEN 用户上传markdown格式的文档 THEN Document_Parser SHALL 成功解析文档内容并保留结构信息
1.3 WHEN 用户上传不支持的文件格式 THEN Document_Parser SHALL 返回明确的错误信息说明支持的格式
1.4 WHEN 文档内容为空 THEN Document_Parser SHALL 返回错误信息提示文档内容不能为空
1.5 WHEN 文档解析成功 THEN Document_Parser SHALL 返回包含原始内容和元数据的解析结果

### 需求2：规则与变量提取

**用户故事：** 作为系统管理员，我希望系统能够从上传的文档中自动提取规则和变量定义，以便将其转换为可验证的形式。

#### 验收标准

2.1 WHEN 文档包含条件性规则（如"只有正式员工才能享受10天以上的休假"）THEN Rule_Extractor SHALL 识别并提取该规则的条件和结论部分
2.2 WHEN 文档包含变量定义（如"employee_type: 员工类型，枚举值包括正式员工、临时员工"）THEN Variable_Extractor SHALL 识别并提取该变量的名称、类型和描述
2.3 WHEN 文档包含多条规则和变量 THEN 系统 SHALL 提取所有规则和变量并保持其独立性
2.4 WHEN 规则包含数值约束（如"10天以上"）THEN Rule_Extractor SHALL 正确解析数值和比较运算符
2.5 WHEN 文档中存在无法识别的内容 THEN 系统 SHALL 记录警告信息但继续处理其他可识别内容
2.6 THE Variable_Extractor SHALL 支持BOOL、INT、NUMBER和ENUM四种变量类型
2.7 WHEN 变量为ENUM类型 THEN Variable_Extractor SHALL 提取所有枚举选项

### 需求3：SMT-LIB格式转换

**用户故事：** 作为系统开发者，我希望提取的规则和变量能够被转换为SMT-LIB格式，以便使用SMT求解器进行形式化验证。

#### 验收标准

3.1 WHEN 规则被成功提取 THEN SMT_Converter SHALL 将规则转换为有效的SMT-LIB断言
3.2 WHEN 变量被成功提取 THEN SMT_Converter SHALL 将变量转换为有效的SMT-LIB声明
3.3 WHEN 转换完成 THEN SMT_Converter SHALL 生成语法正确的SMT-LIB代码
3.4 THE SMT_Converter SHALL 为每个变量类型生成对应的SMT-LIB排序声明
3.5 THE SMT_Converter SHALL 为ENUM类型变量生成对应的枚举声明
3.6 WHEN SMT-LIB代码生成后 THEN SMT_Converter SHALL 将其存储到PolicyStore中

### 需求4：LLM回答分析与变量赋值

**用户故事：** 作为API用户，我希望能够提交LLM的回答进行验证，以便检查回答是否违反已定义的规则。

#### 验收标准

4.1 WHEN 用户提交LLM回答进行验证 THEN Answer_Analyzer SHALL 解析回答中的陈述并根据变量定义进行赋值
4.2 WHEN 回答包含可验证的陈述 THEN Answer_Analyzer SHALL 将陈述转换为变量赋值
4.3 WHEN 回答内容为空 THEN Answer_Analyzer SHALL 返回错误信息提示回答内容不能为空
4.4 WHEN 回答中包含与已定义变量相关的陈述 THEN Answer_Analyzer SHALL 正确匹配变量并生成赋值
4.5 WHEN 回答中包含数值信息 THEN Answer_Analyzer SHALL 正确解析并赋值给对应的INT或NUMBER类型变量
4.6 THE Answer_Analyzer SHALL 为每个变量赋值提供置信度分数（0.0到1.0）

### 需求5：SMT求解器验证

**用户故事：** 作为API用户，我希望系统能够使用SMT求解器验证LLM回答是否违反规则，以便获得可靠的验证结果。

#### 验收标准

5.1 WHEN 验证请求被提交 THEN Validation_Engine SHALL 组合Knowledge_Base中的规则与回答的SMT-LIB表示
5.2 WHEN SMT求解器返回UNSAT THEN Validation_Engine SHALL 返回INVALID状态表示存在规则违反
5.3 WHEN SMT求解器返回SAT THEN Validation_Engine SHALL 返回VALID状态表示符合规则
5.4 WHEN SMT求解器返回UNKNOWN THEN Validation_Engine SHALL 返回UNKNOWN状态表示无法判断
5.5 IF SMT求解器执行超时 THEN Validation_Engine SHALL 返回UNKNOWN状态并附带超时说明
5.6 IF SMT求解器执行出错 THEN Validation_Engine SHALL 返回错误信息并记录详细日志

### 需求6：验证结果与幻觉检测

**用户故事：** 作为API用户，我希望获得清晰的验证结果并能检测LLM回答中的幻觉内容，以便了解回答是否符合规则以及具体的违规信息。

#### 验收标准

6.1 WHEN 验证完成 THEN Validation_Engine SHALL 返回包含状态码和详细信息的Validation_Result
6.2 WHEN LLM回答包含与Grounding_Source矛盾的陈述 THEN Validation_Engine SHALL 标记为幻觉并返回INVALID
6.3 WHEN LLM回答包含无法从Grounding_Source推导的断言 THEN Validation_Engine SHALL 返回UNKNOWN并说明原因
6.4 WHEN LLM回答完全基于Grounding_Source中的事实 THEN Validation_Engine SHALL 返回VALID
6.5 WHEN 验证结果为INVALID THEN Validation_Result SHALL 包含违反的具体规则列表和解释说明
6.6 WHEN 验证结果为INVALID THEN Validation_Result SHALL 标识出具体哪些陈述被判定为幻觉
6.7 WHEN 检测到幻觉 THEN Validation_Result SHALL 提供相关的Grounding_Source引用作为对比
6.8 WHEN 验证结果为UNKNOWN THEN Validation_Result SHALL 说明无法判断的具体原因
6.9 THE Validation_Result SHALL 包含被验证的原始回答内容、使用的策略标识符、验证时间戳和耗时信息
6.10 WHEN 用户请求详细模式 THEN Validation_Result SHALL 包含SMT求解器的原始输出

### 需求7：策略存储管理

**用户故事：** 作为系统管理员，我希望能够管理已存储的规则和变量，以便维护和更新策略。

#### 验收标准

7.1 WHEN 新规则被添加到PolicyStore THEN PolicyStore SHALL 持久化存储该规则的SMT-LIB表示
7.2 WHEN 用户请求查看已存储的规则 THEN PolicyStore SHALL 返回所有规则的列表
7.3 WHEN 用户请求删除特定规则 THEN PolicyStore SHALL 移除该规则并更新存储
7.4 WHEN 用户请求清空策略规则 THEN PolicyStore SHALL 删除所有已存储的规则和变量
7.5 THE PolicyStore SHALL 支持按文档来源查询规则

### 需求8：自动推理策略管理

**用户故事：** 作为系统管理员，我希望能够创建和管理自动推理策略，以便组织和复用不同场景的规则集合。

#### 验收标准

8.1 WHEN 用户创建新的Reasoning_Policy THEN 系统 SHALL 生成唯一的策略标识符并初始化空策略
8.2 WHEN 用户为策略添加Policy_Document THEN 系统 SHALL 解析文档并将规则添加到该策略
8.3 WHEN 用户更新策略中的文档 THEN 系统 SHALL 重新解析并更新对应的规则
8.4 WHEN 用户删除策略 THEN 系统 SHALL 移除策略及其所有关联的规则和文档
8.5 THE Reasoning_Policy SHALL 支持设置策略名称和描述信息
8.6 THE Reasoning_Policy SHALL 记录创建时间和最后更新时间
8.7 WHEN 用户列出所有策略 THEN 系统 SHALL 返回策略列表及其基本信息

### 需求9：策略测试与验证

**用户故事：** 作为系统管理员，我希望能够测试自动推理策略是否正确配置，以便在正式使用前验证策略的有效性。

#### 验收标准

9.1 WHEN 用户为策略创建Test_Case THEN 系统 SHALL 存储测试用例的输入问题和预期回答
9.2 WHEN 用户运行单个测试用例 THEN 系统 SHALL 执行验证并返回测试结果
9.3 WHEN 用户运行策略的所有测试用例 THEN 系统 SHALL 批量执行并返回汇总结果
9.4 WHEN 测试结果与预期不符 THEN 系统 SHALL 提供详细的差异说明和可能的原因
9.5 THE Test_Case SHALL 支持设置预期的验证结果（VALID/INVALID/UNKNOWN）
9.6 WHEN 测试失败 THEN 系统 SHALL 提供调试信息帮助用户定位问题

### 需求10：批量验证支持

**用户故事：** 作为API用户，我希望能够批量验证多个LLM回答，以便提高验证效率。

#### 验收标准

10.1 WHEN 用户提交多个回答进行批量验证 THEN 系统 SHALL 并行处理并返回所有结果
10.2 WHEN 批量验证中某个回答验证失败 THEN 系统 SHALL 继续处理其他回答并在结果中标记失败项
10.3 THE 批量验证 SHALL 支持设置最大并发数限制
10.4 THE 批量验证结果 SHALL 包含成功数、失败数和总耗时的汇总信息
