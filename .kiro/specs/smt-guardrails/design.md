# 设计文档

## 概述

SMT Guardrails是一个基于SMT求解器的规则验证系统，用于验证LLM生成的回答是否违反预定义的规则。系统采用分层架构设计，将文档解析、规则提取、变量定义、SMT转换、验证执行等功能模块化，通过SMT-LIB格式作为中间表示，利用Z3求解器进行形式化验证。

核心设计理念：
- 将自然语言规则转换为形式化的SMT-LIB表示，实现数学上可证明的验证
- 通过变量定义实现自然语言到形式逻辑的准确翻译
- 模块化设计，各组件职责单一，便于测试和维护
- 支持策略化管理，允许不同场景使用不同的规则集合
- 提供详细的验证结果，帮助用户理解验证过程和结果依据

## 架构

系统采用分层架构，从上到下分为API层、服务层、核心层和存储层：

```mermaid
graph TB
    subgraph API层
        API[REST API Controller]
    end
    
    subgraph 服务层
        PS[PolicyService<br/>策略服务]
        VS[ValidationService<br/>验证服务]
        TS[TestService<br/>测试服务]
    end
    
    subgraph 核心层
        DP[DocumentParser<br/>文档解析器]
        RE[RuleExtractor<br/>规则提取器]
        VE_Var[VariableExtractor<br/>变量提取器]
        SC[SMTConverter<br/>SMT转换器]
        AA[AnswerAnalyzer<br/>回答分析器]
        VE[ValidationEngine<br/>验证引擎]
        Z3[Z3Solver<br/>Z3求解器适配器]
    end
    
    subgraph 存储层
        PS_Store[PolicyStore<br/>策略存储]
        TS_Store[TestCaseStore<br/>测试用例存储]
    end
    
    API --> PS
    API --> VS
    API --> TS
    
    PS --> DP
    PS --> RE
    PS --> VE_Var
    PS --> SC
    PS --> PS_Store
    
    VS --> AA
    VS --> VE
    VS --> PS_Store
    
    TS --> VS
    TS --> TS_Store
    
    VE --> Z3
    VE --> PS_Store
```

### 数据流

```mermaid
sequenceDiagram
    participant User as 用户
    participant API as API层
    participant PS as PolicyService
    participant DP as DocumentParser
    participant RE as RuleExtractor
    participant VE as VariableExtractor
    participant SC as SMTConverter
    participant Store as PolicyStore
    
    User->>API: 上传策略文档
    API->>PS: createPolicy(document)
    PS->>DP: parse(document)
    DP-->>PS: ParsedDocument
    PS->>RE: extractRules(parsedDoc)
    RE-->>PS: Rules
    PS->>VE: extractVariables(parsedDoc)
    VE-->>PS: Variables
    PS->>SC: convert(rules, variables)
    SC-->>PS: SMT-LIB Code
    PS->>Store: store(policyId, smtCode)
    Store-->>PS: success
    PS-->>API: PolicyCreated
    API-->>User: 策略创建成功
```

```mermaid
sequenceDiagram
    participant User as 用户
    participant API as API层
    participant VS as ValidationService
    participant AA as AnswerAnalyzer
    participant VE as ValidationEngine
    participant Store as PolicyStore
    participant Z3 as Z3Solver
    
    User->>API: 验证LLM回答
    API->>VS: validate(policyId, answer)
    VS->>Store: getVariables(policyId)
    Store-->>VS: Variables
    VS->>AA: analyze(answer, variables)
    AA-->>VS: Variable Assignments
    VS->>Store: getRules(policyId)
    Store-->>VS: Policy SMT-LIB
    VS->>VE: verify(policySMT, assignments)
    VE->>Z3: checkSat(combinedSMT)
    Z3-->>VE: SAT/UNSAT/UNKNOWN
    VE-->>VS: ValidationResult
    VS-->>API: ValidationResult
    API-->>User: 验证结果
```

## 组件与接口

### DocumentParser - 文档解析器

负责解析上传的txt和markdown格式文档。

```typescript
interface ParsedDocument {
  id: string;
  filename: string;
  format: 'txt' | 'markdown';
  content: string;
  sections: DocumentSection[];
  metadata: DocumentMetadata;
}

interface DocumentSection {
  title: string;
  content: string;
  level: number;  // markdown标题级别，txt为0
}

interface DocumentMetadata {
  size: number;
  uploadedAt: Date;
  checksum: string;
}

interface DocumentParser {
  // 解析文档内容
  parse(content: string, filename: string): ParsedDocument;
  
  // 验证文档格式
  validateFormat(filename: string): boolean;
  
  // 获取支持的格式列表
  getSupportedFormats(): string[];
}
```

### RuleExtractor - 规则提取器

从解析后的文档中提取规则。

```typescript
interface Rule {
  id: string;
  type: 'conditional' | 'universal' | 'constraint';
  condition: Condition | null;  // 条件部分
  conclusion: Conclusion;        // 结论部分
  sourceText: string;           // 原始文本
  sourceLocation: SourceLocation;
  referencedVariables: string[]; // 引用的变量名称
}

interface Condition {
  subject: string;
  predicate: string;
  object: string | number | boolean;
  operator: ComparisonOperator;
}

interface Conclusion {
  subject: string;
  predicate: string;
  object: string | number | boolean;
  operator?: ComparisonOperator;
}

type ComparisonOperator = '=' | '!=' | '>' | '<' | '>=' | '<=';

interface SourceLocation {
  documentId: string;
  sectionIndex: number;
  lineNumber: number;
}

interface RuleExtractionResult {
  rules: Rule[];
  warnings: ExtractionWarning[];
}

interface ExtractionWarning {
  message: string;
  location: SourceLocation;
  originalText: string;
}

interface RuleExtractor {
  // 从解析后的文档中提取规则
  extractRules(document: ParsedDocument): RuleExtractionResult;
  
  // 验证提取的规则是否完整
  validateRule(rule: Rule): boolean;
}
```

### VariableExtractor - 变量提取器

从解析后的文档中提取变量定义。变量代表策略中的概念，用于将自然语言转换为形式逻辑时进行赋值。

```typescript
// 变量类型枚举
enum VariableType {
  BOOL = 'BOOL',       // 布尔值：true 或 false
  INT = 'INT',         // 整数：正整数或负整数
  NUMBER = 'NUMBER',   // 数值：需要十进制精度的正数或负数
  ENUM = 'ENUM'        // 枚举：用户定义的固定选项集合
}

// 枚举选项
interface EnumOption {
  value: string;
  description?: string;
}

// 变量定义
interface Variable {
  id: string;
  name: string;                    // 变量名称，如 "employee_age"
  type: VariableType;              // 变量类型
  description: string;             // 变量描述，用于自然语言翻译
  enumOptions?: EnumOption[];      // 枚举类型的选项列表
  sourceText: string;              // 原始文本
  sourceLocation: SourceLocation;
  
  // 翻译提示：帮助系统理解用户输入
  // 例如："用户输入'全职'时设置为true，输入'兼职'时设置为false"
  translationHints?: string[];
}

// 变量赋值（验证时使用）
interface VariableAssignment {
  variableId: string;
  variableName: string;
  value: string | number | boolean;
  confidence: number;              // 翻译置信度 (0.0 - 1.0)
  sourceText: string;              // 来源文本
  explanation: string;             // 赋值解释
}

interface VariableExtractionResult {
  variables: Variable[];
  warnings: ExtractionWarning[];
}

interface VariableExtractor {
  // 从解析后的文档中提取变量定义
  extractVariables(document: ParsedDocument): VariableExtractionResult;
  
  // 验证变量定义是否完整
  validateVariable(variable: Variable): boolean;
  
  // 验证枚举类型的选项是否有效
  validateEnumOptions(variable: Variable): boolean;
}
```

### SMTConverter - SMT转换器

将规则和变量转换为SMT-LIB格式。

```typescript
interface SMTCode {
  declarations: string[];  // 排序和函数声明
  assertions: string[];    // 断言
  fullCode: string;        // 完整的SMT-LIB代码
}

interface SMTConverter {
  // 将规则转换为SMT-LIB断言
  convertRule(rule: Rule, variables: Variable[]): string;
  
  // 将变量转换为SMT-LIB声明
  convertVariable(variable: Variable): string;
  
  // 批量转换并生成完整的SMT-LIB代码
  convertAll(rules: Rule[], variables: Variable[]): SMTCode;
  
  // 生成变量的SMT-LIB排序声明
  generateVariableDeclaration(variable: Variable): string;
  
  // 生成枚举类型的SMT-LIB声明
  generateEnumDeclaration(variable: Variable): string;
  
  // 验证生成的SMT-LIB代码语法
  validateSyntax(code: string): boolean;
}
```

### AnswerAnalyzer - 回答分析器

解析LLM回答，根据变量定义进行自然语言到形式逻辑的翻译，生成变量赋值。

```typescript
interface AnalysisResult {
  assignments: VariableAssignment[];  // 变量赋值列表
  smtAssertions: string[];            // SMT-LIB断言
  unrecognizedParts: string[];        // 无法识别的部分
  overallConfidence: number;          // 整体翻译置信度
}

interface AnswerAnalyzer {
  // 分析LLM回答，根据变量定义生成赋值
  analyze(answer: string, variables: Variable[]): AnalysisResult;
  
  // 将变量赋值转换为SMT-LIB断言
  convertAssignment(assignment: VariableAssignment, variable: Variable): string;
  
  // 根据变量描述和翻译提示匹配自然语言
  matchVariableValue(
    text: string, 
    variable: Variable
  ): { value: string | number | boolean; confidence: number } | null;
}
```

### ValidationEngine - 验证引擎

执行SMT验证并解释结果。

```typescript
// 验证状态枚举 - 基于AWS Bedrock Guardrails的验证结果类型
enum ValidationStatus {
  VALID = 'VALID',           // 声明与策略规则一致，可数学证明正确
  INVALID = 'INVALID',       // 声明与策略规则矛盾，可数学证明错误
  SATISFIABLE = 'SATISFIABLE', // 声明符合部分规则解释，但可能未考虑所有规则
  IMPOSSIBLE = 'IMPOSSIBLE',   // 无法转换声明，可能存在前提冲突或策略冲突
  TRANSLATION_AMBIGUOUS = 'TRANSLATION_AMBIGUOUS', // 翻译存在歧义，需要更多上下文
  TOO_COMPLEX = 'TOO_COMPLEX', // 输入过于复杂，超出处理时间限制
  NO_TRANSLATIONS = 'NO_TRANSLATIONS' // 输入与策略无关，无法翻译
}

// 调查发现类型
enum FindingType {
  PREMISE = 'PREMISE',   // 前提：提供上下文、假设或条件
  CLAIM = 'CLAIM'        // 声明：被评估准确性的事实陈述
}

// 调查发现 - 测试问题和答案中的事实声明
interface Finding {
  id: string;
  type: FindingType;
  text: string;                    // 原始文本
  result: ValidationStatus;        // 该调查发现的验证结果
  confidence: number;              // 翻译置信度 (0.0 - 1.0)
  assignments: Assignment[];       // 变量分配，用于证明调查发现
  supportingRules: SupportingRule[]; // 支持该调查发现的策略规则
  logicStatement?: string;         // 转换后的形式逻辑语句
}

// 变量分配
interface Assignment {
  variable: string;
  value: string | number | boolean;
  explanation: string;
}

// 支持规则
interface SupportingRule {
  ruleId: string;
  ruleText: string;
  relevance: string;  // 规则与调查发现的关联说明
}

// 验证结果
interface ValidationResult {
  status: ValidationStatus;
  policyId: string;
  originalAnswer: string;
  confidenceThreshold: number;     // 置信度阈值
  findings: Finding[];             // 调查发现列表
  violatedRules: ViolatedRule[];   // 违反的规则（当status为INVALID时）
  hallucinatedStatements: HallucinatedStatement[]; // 幻觉陈述
  explanation: string;
  executionTimeMs: number;
  timestamp: Date;
  debugInfo?: DebugInfo;
}

interface ViolatedRule {
  ruleId: string;
  ruleText: string;
  explanation: string;
  groundingSource: string;
}

interface HallucinatedStatement {
  statementText: string;
  reason: string;
  relatedGroundingSource?: string;
}

interface DebugInfo {
  smtInput: string;
  smtOutput: string;
  solverVersion: string;
}

interface ValidationOptions {
  timeoutMs: number;
  includeDebugInfo: boolean;
  confidenceThreshold: number;  // 置信度阈值，默认0.8
}

interface ValidationEngine {
  // 执行验证
  validate(
    policyId: string,
    answerSMT: string[],
    options?: ValidationOptions
  ): Promise<ValidationResult>;
  
  // 组合策略规则和回答断言
  combineSMT(policySMT: SMTCode, answerAssertions: string[]): string;
  
  // 解释求解器结果
  interpretResult(
    solverResult: SolverResult,
    rules: Rule[],
    statements: Statement[]
  ): ValidationResult;
  
  // 生成调查发现
  generateFindings(
    assignments: VariableAssignment[],
    solverResult: SolverResult,
    rules: Rule[]
  ): Finding[];
}
```

### Z3Solver - Z3求解器适配器

封装Z3求解器的调用。

```typescript
enum SolverResultType {
  SAT = 'sat',
  UNSAT = 'unsat',
  UNKNOWN = 'unknown'
}

interface SolverResult {
  type: SolverResultType;
  model?: string;        // SAT时的模型
  unsatCore?: string[];  // UNSAT时的核心
  reason?: string;       // UNKNOWN时的原因
}

interface SolverOptions {
  timeoutMs: number;
  produceUnsatCores: boolean;
  produceModels: boolean;
}

interface Z3Solver {
  // 检查可满足性
  checkSat(smtCode: string, options?: SolverOptions): Promise<SolverResult>;
  
  // 获取求解器版本
  getVersion(): string;
  
  // 验证SMT-LIB语法
  validateSyntax(smtCode: string): boolean;
}
```

### PolicyStore - 策略存储

统一管理策略的元数据、规则、变量和SMT-LIB表示。这是系统的核心存储组件，整合了策略管理和知识库功能。

```typescript
interface Policy {
  id: string;
  name: string;
  description: string;
  documents: PolicyDocument[];
  createdAt: Date;
  updatedAt: Date;
}

interface PolicyDocument {
  id: string;
  filename: string;
  format: 'txt' | 'markdown';
  content: string;
  checksum: string;
  uploadedAt: Date;
}

interface StoredRule {
  id: string;
  policyId: string;
  documentId: string;
  rule: Rule;
  smtCode: string;
  createdAt: Date;
}

interface StoredVariable {
  id: string;
  policyId: string;
  documentId: string;
  variable: Variable;
  smtCode: string;
  createdAt: Date;
}

interface PolicyStore {
  // === 策略管理 ===
  
  // 创建策略
  createPolicy(name: string, description?: string): Promise<Policy>;
  
  // 获取策略
  getPolicy(policyId: string): Promise<Policy | null>;
  
  // 更新策略元数据
  updatePolicy(policyId: string, name?: string, description?: string): Promise<Policy>;
  
  // 删除策略（级联删除所有关联数据）
  deletePolicy(policyId: string): Promise<void>;
  
  // 列出所有策略
  listPolicies(): Promise<Policy[]>;
  
  // === 文档管理 ===
  
  // 添加文档到策略
  addDocument(policyId: string, filename: string, content: string): Promise<PolicyDocument>;
  
  // 更新文档
  updateDocument(policyId: string, documentId: string, content: string): Promise<PolicyDocument>;
  
  // 删除文档（级联删除关联的规则和变量）
  deleteDocument(policyId: string, documentId: string): Promise<void>;
  
  // === 规则管理 ===
  
  // 存储规则
  storeRule(policyId: string, documentId: string, rule: Rule, smtCode: string): Promise<StoredRule>;
  
  // 获取策略的所有规则
  getRulesByPolicy(policyId: string): Promise<StoredRule[]>;
  
  // 按文档来源查询规则
  getRulesByDocument(documentId: string): Promise<StoredRule[]>;
  
  // 删除规则
  deleteRule(ruleId: string): Promise<void>;
  
  // 清空策略的所有规则
  clearPolicyRules(policyId: string): Promise<void>;
  
  // === 变量管理 ===
  
  // 存储变量
  storeVariable(policyId: string, documentId: string, variable: Variable, smtCode: string): Promise<StoredVariable>;
  
  // 获取策略的所有变量
  getVariablesByPolicy(policyId: string): Promise<StoredVariable[]>;
  
  // 按文档来源查询变量
  getVariablesByDocument(documentId: string): Promise<StoredVariable[]>;
  
  // 删除变量
  deleteVariable(variableId: string): Promise<void>;
  
  // === SMT-LIB代码管理 ===
  
  // 获取策略的完整SMT-LIB代码
  getPolicySMT(policyId: string): Promise<SMTCode>;
}
```

### TestCaseStore - 测试用例存储

管理策略的测试用例。

```typescript
interface TestCase {
  id: string;
  policyId: string;
  name: string;
  query: string;              // 用户可能提出的问题
  content: string;            // 可能的响应（LLM回答）
  expectedStatus: ValidationStatus;
  confidenceThreshold: number; // 置信度阈值
  description?: string;
  createdAt: Date;
}

interface TestCaseStore {
  // 创建测试用例
  createTestCase(
    policyId: string,
    name: string,
    query: string,
    content: string,
    expectedStatus: ValidationStatus,
    confidenceThreshold: number,
    description?: string
  ): Promise<TestCase>;
  
  // 获取测试用例
  getTestCase(testCaseId: string): Promise<TestCase | null>;
  
  // 获取策略的所有测试用例
  getTestCasesByPolicy(policyId: string): Promise<TestCase[]>;
  
  // 更新测试用例
  updateTestCase(
    testCaseId: string,
    updates: Partial<Omit<TestCase, 'id' | 'policyId' | 'createdAt'>>
  ): Promise<TestCase>;
  
  // 删除测试用例
  deleteTestCase(testCaseId: string): Promise<void>;
  
  // 删除策略的所有测试用例
  deleteTestCasesByPolicy(policyId: string): Promise<void>;
}
```

### PolicyService - 策略服务

管理自动推理策略的生命周期，协调文档解析、规则提取、变量提取和SMT转换。

```typescript
interface CreatePolicyRequest {
  name: string;
  description?: string;
}

interface AddDocumentRequest {
  policyId: string;
  content: string;
  filename: string;
}

interface PolicyService {
  // 创建策略
  createPolicy(request: CreatePolicyRequest): Promise<Policy>;
  
  // 添加文档到策略（自动解析、提取规则和变量、转换SMT）
  addDocument(request: AddDocumentRequest): Promise<Policy>;
  
  // 更新策略文档（重新解析和转换）
  updateDocument(policyId: string, documentId: string, content: string): Promise<Policy>;
  
  // 删除策略
  deletePolicy(policyId: string): Promise<void>;
  
  // 获取策略详情
  getPolicy(policyId: string): Promise<Policy>;
  
  // 列出所有策略
  listPolicies(): Promise<Policy[]>;
  
  // 获取策略的规则列表（人类可读格式）
  getPolicyRules(policyId: string): Promise<StoredRule[]>;
  
  // 获取策略的变量列表
  getPolicyVariables(policyId: string): Promise<StoredVariable[]>;
}
```

### ValidationService - 验证服务

提供LLM回答验证功能。

```typescript
interface ValidateRequest {
  policyId: string;
  answer: string;
  options?: ValidationOptions;
}

interface BatchValidateRequest {
  policyId: string;
  answers: string[];
  options?: BatchValidationOptions;
}

interface BatchValidationOptions extends ValidationOptions {
  maxConcurrency: number;
}

interface BatchValidationResult {
  results: ValidationResult[];
  summary: BatchSummary;
}

interface BatchSummary {
  total: number;
  valid: number;
  invalid: number;
  unknown: number;
  failed: number;
  totalTimeMs: number;
}

interface ValidationService {
  // 验证单个回答
  validate(request: ValidateRequest): Promise<ValidationResult>;
  
  // 批量验证
  batchValidate(request: BatchValidateRequest): Promise<BatchValidationResult>;
}
```

### TestService - 测试服务

管理策略测试用例。

```typescript
interface TestCase {
  id: string;
  policyId: string;
  name: string;
  query: string;              // 用户可能提出的问题
  content: string;            // 可能的响应（LLM回答）
  expectedStatus: ValidationStatus;
  confidenceThreshold: number; // 置信度阈值
  description?: string;
  createdAt: Date;
}

interface TestResult {
  testCaseId: string;
  passed: boolean;            // 执行结果：预期与实际是否一致
  expectedStatus: ValidationStatus;  // 预期结果
  actualStatus: ValidationStatus;    // 实际结果
  validationResult: ValidationResult;
  findings: Finding[];        // 调查发现列表
  diffExplanation?: string;   // 差异说明（测试失败时）
  debugInfo?: TestDebugInfo;  // 调试信息（测试失败时）
}

interface TestDebugInfo {
  translationDetails: string;  // 翻译详情
  ruleMatches: string[];       // 匹配的规则
  possibleCauses: string[];    // 可能的失败原因
}

interface TestSuiteResult {
  policyId: string;
  totalTests: number;
  passed: number;
  failed: number;
  results: TestResult[];
  executionTimeMs: number;
}

interface TestService {
  // 创建测试用例
  createTestCase(
    policyId: string,
    name: string,
    query: string,
    content: string,
    expectedStatus: ValidationStatus,
    confidenceThreshold?: number
  ): Promise<TestCase>;
  
  // 运行单个测试
  runTest(testCaseId: string): Promise<TestResult>;
  
  // 运行策略的所有测试
  runAllTests(policyId: string): Promise<TestSuiteResult>;
  
  // 获取测试用例列表
  getTestCases(policyId: string): Promise<TestCase[]>;
  
  // 删除测试用例
  deleteTestCase(testCaseId: string): Promise<void>;
  
  // 生成测试场景（基于策略自动生成测试用例）
  generateTestScenarios(policyId: string, count: number): Promise<TestCase[]>;
}
```

## 数据模型

### 实体关系图

```mermaid
erDiagram
    Policy ||--o{ PolicyDocument : contains
    Policy ||--o{ StoredRule : has
    Policy ||--o{ StoredVariable : has
    Policy ||--o{ TestCase : has
    PolicyDocument ||--o{ StoredRule : sources
    PolicyDocument ||--o{ StoredVariable : sources
    
    Policy {
        string id PK
        string name
        string description
        datetime createdAt
        datetime updatedAt
    }
    
    PolicyDocument {
        string id PK
        string policyId FK
        string filename
        string format
        string content
        string checksum
        datetime uploadedAt
    }
    
    StoredRule {
        string id PK
        string policyId FK
        string documentId FK
        string type
        json condition
        json conclusion
        string sourceText
        string smtCode
        datetime createdAt
    }
    
    StoredVariable {
        string id PK
        string policyId FK
        string documentId FK
        string name
        string type
        string description
        json enumOptions
        json translationHints
        string smtCode
        datetime createdAt
    }
    
    TestCase {
        string id PK
        string policyId FK
        string name
        string query
        string content
        string expectedStatus
        float confidenceThreshold
        string description
        datetime createdAt
    }
    
    ValidationLog {
        string id PK
        string policyId FK
        string answer
        string status
        json result
        int executionTimeMs
        datetime timestamp
    }
```

### 存储格式

系统使用JSON文件进行持久化存储，目录结构如下：

```
data/
├── policies/
│   ├── {policyId}/
│   │   ├── policy.json          # 策略元数据
│   │   ├── documents/
│   │   │   ├── {docId}.json     # 文档内容和元数据
│   │   │   └── ...
│   │   ├── rules/
│   │   │   ├── {ruleId}.json    # 规则和SMT代码
│   │   │   └── ...
│   │   ├── variables/
│   │   │   ├── {varId}.json     # 变量定义和SMT代码
│   │   │   └── ...
│   │   ├── tests/
│   │   │   ├── {testId}.json    # 测试用例
│   │   │   └── ...
│   │   └── combined.smt2        # 合并后的SMT-LIB代码
│   └── ...
└── logs/
    └── validations/
        └── {date}/
            └── {validationId}.json  # 验证日志
```



## 正确性属性

*正确性属性是指在系统所有有效执行中都应保持为真的特征或行为——本质上是关于系统应该做什么的形式化陈述。属性作为人类可读规范和机器可验证正确性保证之间的桥梁。*

### Property 1: 文档解析保留内容

*对于任意*有效的txt或markdown文档内容，解析后的结果应包含原始内容，且内容不被修改。

**验证: 需求 1.1, 1.2, 1.5**

### Property 2: 不支持格式拒绝

*对于任意*不在支持列表中的文件格式，解析器应返回错误而非成功结果。

**验证: 需求 1.3**

### Property 3: 规则提取完整性

*对于任意*包含N条可识别规则的文档，提取结果应包含N条规则，且每条规则包含条件和结论部分。

**验证: 需求 2.1, 2.3**

### Property 4: 数值约束解析正确性

*对于任意*包含数值约束的规则（如">10"、"<=5"），提取结果中的数值和比较运算符应与原始文本语义一致。

**验证: 需求 2.4**

### Property 5: 变量提取完整性

*对于任意*包含变量定义的文档，提取结果应包含所有变量，且每个变量包含名称、类型和描述。

**验证: 需求 2.2**

### Property 6: 变量类型正确性

*对于任意*变量定义，变量类型应为BOOL、INT、NUMBER或ENUM之一，且枚举类型应包含有效的选项列表。

**验证: 需求 2.2**

### Property 7: SMT-LIB语法正确性

*对于任意*有效的规则和变量集合，SMT转换器生成的SMT-LIB代码应能被Z3求解器成功解析而不产生语法错误。

**验证: 需求 3.1, 3.3**

### Property 8: SMT-LIB声明完整性

*对于任意*包含变量的规则集合，生成的SMT-LIB代码应包含所有变量的声明。

**验证: 需求 3.4, 3.5**

### Property 9: 知识库存储round-trip

*对于任意*规则或变量，存储到知识库后再查询，应能获取到语义等价的规则或变量。

**验证: 需求 3.6, 7.1**

### Property 10: 变量赋值置信度

*对于任意*LLM回答分析结果，每个变量赋值应包含0.0到1.0之间的置信度分数。

**验证: 需求 4.1, 4.2**

### Property 11: 求解器结果映射一致性

*对于任意*验证请求，当SMT求解器返回SAT时验证结果为VALID或SATISFIABLE，返回UNSAT时为INVALID，返回UNKNOWN时为相应的UNKNOWN状态。

**验证: 需求 5.2, 5.3, 5.4**

### Property 12: 矛盾陈述检测

*对于任意*与策略规则矛盾的LLM回答陈述，验证引擎应返回INVALID状态。

**验证: 需求 6.2**

### Property 13: 符合规则验证

*对于任意*完全符合策略规则的LLM回答，验证引擎应返回VALID状态。

**验证: 需求 6.4**

### Property 14: INVALID结果完整性

*对于任意*INVALID验证结果，结果应包含违反的具体规则列表、被判定为幻觉的陈述、以及相关的规则引用。

**验证: 需求 6.5, 6.6, 6.7**

### Property 15: 验证结果元数据完整性

*对于任意*验证结果，应包含原始回答内容、策略标识符、验证时间戳和耗时信息。

**验证: 需求 6.9**

### Property 16: 知识库CRUD一致性

*对于任意*知识库操作序列（添加、查询、删除、清空），操作后的状态应与操作语义一致：添加后可查询到，删除后查询不到，清空后为空。

**验证: 需求 7.2, 7.3, 7.4**

### Property 17: 按文档来源查询正确性

*对于任意*来自不同文档的规则集合，按文档来源查询应只返回该文档的规则，不包含其他文档的规则。

**验证: 需求 7.5**

### Property 18: 策略标识符唯一性

*对于任意*创建的策略集合，每个策略的标识符应唯一，不存在重复。

**验证: 需求 8.1**

### Property 19: 策略文档关联

*对于任意*添加到策略的文档，策略应包含从该文档提取的所有规则和变量，且更新文档后规则和变量应同步更新。

**验证: 需求 8.2, 8.3**

### Property 20: 策略删除级联

*对于任意*被删除的策略，其关联的所有规则、变量和文档应同时被删除，查询应返回不存在。

**验证: 需求 8.4**

### Property 21: 测试用例执行一致性

*对于任意*测试用例，运行测试应执行实际验证，且测试结果的实际状态应与验证结果一致。

**验证: 需求 9.1, 9.2**

### Property 22: 批量测试结果完整性

*对于任意*包含N个测试用例的策略，运行所有测试应返回N个测试结果，且汇总的通过数加失败数等于N。

**验证: 需求 9.3**

### Property 23: 批量验证结果完整性

*对于任意*包含N个回答的批量验证请求，应返回N个验证结果，且汇总信息中的成功数加失败数加未知数等于N。

**验证: 需求 10.1, 10.4**

### Property 24: 批量验证错误隔离

*对于任意*包含无效回答的批量验证请求，无效回答的失败不应影响其他有效回答的验证，其他回答应正常返回结果。

**验证: 需求 10.2**

## 错误处理

### 文档解析错误

| 错误类型 | 错误码 | 处理方式 |
|---------|-------|---------|
| 不支持的文件格式 | DOC_UNSUPPORTED_FORMAT | 返回错误，列出支持的格式 |
| 文档内容为空 | DOC_EMPTY_CONTENT | 返回错误，提示内容不能为空 |
| 文档解析失败 | DOC_PARSE_ERROR | 返回错误，包含解析失败的位置和原因 |
| 文档过大 | DOC_TOO_LARGE | 返回错误，提示文档大小限制 |

### 规则提取错误

| 错误类型 | 错误码 | 处理方式 |
|---------|-------|---------|
| 无法识别的规则格式 | RULE_UNRECOGNIZED | 记录警告，继续处理其他内容 |
| 规则语法错误 | RULE_SYNTAX_ERROR | 记录警告，跳过该规则 |
| 数值解析失败 | RULE_NUMBER_PARSE_ERROR | 记录警告，跳过该数值约束 |

### SMT转换错误

| 错误类型 | 错误码 | 处理方式 |
|---------|-------|---------|
| 转换失败 | SMT_CONVERT_ERROR | 返回错误，包含失败的规则信息 |
| 语法验证失败 | SMT_SYNTAX_ERROR | 返回错误，包含语法错误详情 |

### 验证错误与状态映射

| 错误/状态类型 | 错误码/状态 | 处理方式 |
|---------|-------|---------|
| 策略不存在 | VAL_POLICY_NOT_FOUND | 返回错误，提示策略ID无效 |
| 回答内容为空 | VAL_EMPTY_ANSWER | 返回错误，提示回答不能为空 |
| 求解器超时 | TOO_COMPLEX | 返回TOO_COMPLEX状态，附带超时说明 |
| 求解器错误 | VAL_SOLVER_ERROR | 返回错误，记录详细日志 |
| 翻译歧义 | TRANSLATION_AMBIGUOUS | 返回TRANSLATION_AMBIGUOUS状态，说明需要更多上下文 |
| 无法翻译 | NO_TRANSLATIONS | 返回NO_TRANSLATIONS状态，说明输入与策略无关 |
| 策略冲突 | IMPOSSIBLE | 返回IMPOSSIBLE状态，说明策略存在逻辑冲突 |
| 置信度不足 | TRANSLATION_AMBIGUOUS | 当置信度低于阈值时，返回TRANSLATION_AMBIGUOUS |

### 策略管理错误

| 错误类型 | 错误码 | 处理方式 |
|---------|-------|---------|
| 策略名称重复 | POLICY_NAME_DUPLICATE | 返回错误，提示名称已存在 |
| 策略不存在 | POLICY_NOT_FOUND | 返回错误，提示策略ID无效 |
| 文档不存在 | POLICY_DOC_NOT_FOUND | 返回错误，提示文档ID无效 |

### 测试错误

| 错误类型 | 错误码 | 处理方式 |
|---------|-------|---------|
| 测试用例不存在 | TEST_NOT_FOUND | 返回错误，提示测试用例ID无效 |
| 测试执行失败 | TEST_EXECUTION_ERROR | 返回错误，包含执行失败原因 |

## 测试策略

### 测试方法

系统采用双重测试方法：

1. **单元测试**: 验证特定示例、边界情况和错误条件
2. **属性测试**: 验证跨所有输入的通用属性

两种方法互补，共同提供全面的测试覆盖。

### 属性测试配置

- 使用 **fast-check** 作为属性测试库（TypeScript/JavaScript）
- 每个属性测试最少运行 **100次迭代**
- 每个属性测试必须引用设计文档中的属性
- 标签格式: **Feature: smt-guardrails, Property {number}: {property_text}**

### 测试分类

#### 单元测试重点

- 特定示例验证（如特定格式的文档解析）
- 边界情况（空文档、空回答、超时等）
- 错误条件（无效格式、语法错误等）
- 组件集成点

#### 属性测试重点

- 文档解析保留内容（Property 1）
- 规则提取完整性（Property 3）
- SMT-LIB语法正确性（Property 5）
- 知识库round-trip（Property 7）
- 求解器结果映射（Property 9）
- 验证结果完整性（Property 12, 13）
- CRUD操作一致性（Property 14）
- 批量操作完整性（Property 20, 21）

### 测试数据生成

为属性测试生成以下类型的随机数据：

1. **文档内容生成器**: 生成随机的txt和markdown内容，包含各种规则和变量定义格式
2. **规则生成器**: 生成随机的条件性规则、通用规则和约束规则
3. **变量生成器**: 生成随机的变量定义，包含各种类型（BOOL、INT、NUMBER、ENUM）
4. **LLM回答生成器**: 生成包含随机陈述的回答文本
5. **数值约束生成器**: 生成随机的数值和比较运算符组合

### 集成测试

- 端到端流程测试：文档上传 → 规则提取 → SMT转换 → 验证
- Z3求解器集成测试：验证与实际Z3求解器的交互
- 并发测试：验证批量验证的并发处理能力

### 测试覆盖目标

- 代码覆盖率: ≥ 80%
- 属性测试覆盖所有核心正确性属性
- 边界情况100%覆盖
