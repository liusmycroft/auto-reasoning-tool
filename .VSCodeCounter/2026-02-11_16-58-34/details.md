# Details

Date : 2026-02-11 16:58:34

Directory /Users/lius/Desktop/code/auto-reasoning-tool

Total : 50 files,  19248 codes, 1382 comments, 4554 blanks, all 25184 lines

[Summary](results.md) / Details / [Diff Summary](diff.md) / [Diff Details](diff-details.md)

## Files
| filename | language | code | comment | blank | total |
| :--- | :--- | ---: | ---: | ---: | ---: |
| [.kiro/specs/smt-guardrails/design.md](/.kiro/specs/smt-guardrails/design.md) | Markdown | 894 | 0 | 281 | 1,175 |
| [.kiro/specs/smt-guardrails/requirements.md](/.kiro/specs/smt-guardrails/requirements.md) | Markdown | 116 | 0 | 46 | 162 |
| [.kiro/specs/smt-guardrails/tasks.md](/.kiro/specs/smt-guardrails/tasks.md) | Markdown | 168 | 0 | 39 | 207 |
| [ARCHITECTURE.md](/ARCHITECTURE.md) | Markdown | 307 | 0 | 79 | 386 |
| [README.md](/README.md) | Markdown | 141 | 0 | 41 | 182 |
| [SEQUENCE_DIAGRAMS.md](/SEQUENCE_DIAGRAMS.md) | Markdown | 906 | 0 | 186 | 1,092 |
| [data/policies/007c6049-831a-4a1f-93ac-594484f7788e/policy.json](/data/policies/007c6049-831a-4a1f-93ac-594484f7788e/policy.json) | JSON | 8 | 0 | 0 | 8 |
| [requirements.txt](/requirements.txt) | pip requirements | 11 | 2 | 2 | 15 |
| [src/__init__.py](/src/__init__.py) | Python | 5 | 1 | 2 | 8 |
| [src/api/__init__.py](/src/api/__init__.py) | Python | 18 | 1 | 3 | 22 |
| [src/api/main.py](/src/api/main.py) | Python | 207 | 24 | 52 | 283 |
| [src/api/routes.py](/src/api/routes.py) | Python | 607 | 26 | 118 | 751 |
| [src/core/__init__.py](/src/core/__init__.py) | Python | 124 | 29 | 3 | 156 |
| [src/core/answer_analyzer.py](/src/core/answer_analyzer.py) | Python | 475 | 57 | 118 | 650 |
| [src/core/document_parser.py](/src/core/document_parser.py) | Python | 178 | 13 | 52 | 243 |
| [src/core/logging_config.py](/src/core/logging_config.py) | Python | 297 | 19 | 70 | 386 |
| [src/core/models.py](/src/core/models.py) | Python | 301 | 36 | 166 | 503 |
| [src/core/rule_extractor.py](/src/core/rule_extractor.py) | Python | 425 | 37 | 80 | 542 |
| [src/core/smt_converter.py](/src/core/smt_converter.py) | Python | 334 | 36 | 81 | 451 |
| [src/core/validation_engine.py](/src/core/validation_engine.py) | Python | 538 | 42 | 108 | 688 |
| [src/core/variable_extractor.py](/src/core/variable_extractor.py) | Python | 386 | 57 | 86 | 529 |
| [src/core/z3_solver.py](/src/core/z3_solver.py) | Python | 195 | 14 | 51 | 260 |
| [src/services/__init__.py](/src/services/__init__.py) | Python | 17 | 1 | 3 | 21 |
| [src/services/policy_service.py](/src/services/policy_service.py) | Python | 301 | 22 | 76 | 399 |
| [src/services/test_service.py](/src/services/test_service.py) | Python | 383 | 17 | 73 | 473 |
| [src/services/validation_service.py](/src/services/validation_service.py) | Python | 348 | 37 | 76 | 461 |
| [src/storage/__init__.py](/src/storage/__init__.py) | Python | 8 | 1 | 3 | 12 |
| [src/storage/policy_store.py](/src/storage/policy_store.py) | Python | 547 | 52 | 162 | 761 |
| [src/storage/test_case_store.py](/src/storage/test_case_store.py) | Python | 217 | 7 | 60 | 284 |
| [src/webui/__init__.py](/src/webui/__init__.py) | Python | 8 | 1 | 3 | 12 |
| [src/webui/app.py](/src/webui/app.py) | Python | 485 | 30 | 89 | 604 |
| [tests/__init__.py](/tests/__init__.py) | Python | 0 | 1 | 1 | 2 |
| [tests/test_answer_analyzer_properties.py](/tests/test_answer_analyzer_properties.py) | Python | 278 | 15 | 67 | 360 |
| [tests/test_api_integration.py](/tests/test_api_integration.py) | Python | 1,064 | 143 | 197 | 1,404 |
| [tests/test_document_parser_properties.py](/tests/test_document_parser_properties.py) | Python | 315 | 33 | 75 | 423 |
| [tests/test_document_parser_unit.py](/tests/test_document_parser_unit.py) | Python | 260 | 7 | 95 | 362 |
| [tests/test_policy_service_properties.py](/tests/test_policy_service_properties.py) | Python | 633 | 84 | 142 | 859 |
| [tests/test_policy_service_unit.py](/tests/test_policy_service_unit.py) | Python | 361 | 45 | 122 | 528 |
| [tests/test_policy_store_properties.py](/tests/test_policy_store_properties.py) | Python | 1,039 | 114 | 251 | 1,404 |
| [tests/test_policy_store_unit.py](/tests/test_policy_store_unit.py) | Python | 572 | 25 | 145 | 742 |
| [tests/test_rule_extractor_properties.py](/tests/test_rule_extractor_properties.py) | Python | 475 | 37 | 108 | 620 |
| [tests/test_smt_converter_properties.py](/tests/test_smt_converter_properties.py) | Python | 582 | 48 | 134 | 764 |
| [tests/test_test_case_store_unit.py](/tests/test_test_case_store_unit.py) | Python | 333 | 10 | 68 | 411 |
| [tests/test_test_service_properties.py](/tests/test_test_service_properties.py) | Python | 762 | 87 | 143 | 992 |
| [tests/test_test_service_unit.py](/tests/test_test_service_unit.py) | Python | 531 | 25 | 108 | 664 |
| [tests/test_validation_engine_properties.py](/tests/test_validation_engine_properties.py) | Python | 652 | 20 | 121 | 793 |
| [tests/test_validation_engine_unit.py](/tests/test_validation_engine_unit.py) | Python | 666 | 11 | 145 | 822 |
| [tests/test_validation_service_properties.py](/tests/test_validation_service_properties.py) | Python | 536 | 62 | 110 | 708 |
| [tests/test_variable_extractor_properties.py](/tests/test_variable_extractor_properties.py) | Python | 705 | 41 | 157 | 903 |
| [tests/test_z3_solver_unit.py](/tests/test_z3_solver_unit.py) | Python | 529 | 12 | 156 | 697 |

[Summary](results.md) / Details / [Diff Summary](diff.md) / [Diff Details](diff-details.md)