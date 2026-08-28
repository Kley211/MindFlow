# ADR-009：采用 OCR Provider 抽象并使用 Umi-OCR

- **ADR编号**：ADR-009
- **标题**：扫描 PDF 使用 Umi-OCR，业务层通过 OCR Provider 访问
- **状态**：已接受

## 背景

扫描版 408 教材是核心资料类型。MVP 不使用商业 OCR API，但 OCR 实现未来可能更换，业务代码不能直接依赖 Umi-OCR。

## 候选方案

1. `OCRService → OCRProvider → UmiOCRProvider`
2. 业务服务直接调用 Umi-OCR
3. 使用商业 OCR API 或云视觉服务

## 最终决策

采用 `OCRService`、`OCRProvider` 接口和 `UmiOCRProvider` 适配器。PDF 先判断是否有可提取文本；扫描页进入 Umi-OCR，结果按页面保存并记录失败页。

## 决策原因

- 满足本地部署和成本约束。
- 保留 OCR 替换能力。
- 页面级结果直接支持引用页码和失败进度统计。

## 放弃其他方案原因

- 业务直接调用 Umi-OCR 会造成强耦合，难以测试和替换。
- 商业 OCR API 需要网络、凭据和持续成本，不符合 MVP 默认方案。

## 风险

- Umi-OCR 识别公式、表格和模糊页面可能不稳定。
- 外部进程调用、版本和 Windows 环境集成需要专门测试。

## 未来迁移方案

新增其他 `OCRProvider`（云 API、本地视觉模型等），通过同一页面级输出协议接入，不修改文档、索引和 RAG 业务层。
