# 合同要素提取台

本地命名实体识别模型根据历史标注数据判断合同关键字段，展示判断依据，并将低置信度提取交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `document` | 合同登记 | 文件名称、文件编号、签署日期 |
| 字段定义 | `fielddef` | 字段定义 | 字段名称、字段类型、提取规则 |
| 标注样本 | `sample` | 标注样本 | 样本编号、文本片段、标注字段 |
| 语料版本 | `corpus` | 语料版本 | 版本编号、样本数量、字段覆盖 |
| 模型管理 | `model` | 模型管理 | 模型名称、训练语料、精确率 |
| 置信阈值 | `threshold` | 置信阈值 | 阈值名称、适用模型、最低得分 |
| 提取结果 | `extract` | 提取结果 | 合同编号、字段名称、提取值 |
| 提取依据 | `evidence` | 提取依据 | 合同编号、字段名称、原文片段 |
| 人工复核 | `review` | 人工复核 | 提取编号、纠正确认、复核人员 |
| 合同来源 | `source` | 合同来源 | 来源名称、所属部门、上传方式 |
| 验证案例 | `verify` | 验证案例 | 案例编号、测试文本、期望字段 |
| 混淆分析 | `confusion` | 混淆分析 | 预测字段、实际字段、混淆次数 |
| 覆盖评估 | `eval_coverage` | 覆盖评估 | 字段名称、样本数、评估日期 |
| 提取批次 | `batch` | 提取批次 | 批次编号、合同列表、字段集合 |
| 模型发布 | `release` | 模型发布 | 发布编号、模型版本、审核人员 |
| 提取报告 | `report` | 提取报告 | 报告日期、合同数量、字段覆盖 |
| 纠错记录 | `correct` | 纠错记录 | 提取编号、错误值、正确值 |
| 审核交接 | `handover` | 审核交接 | 当前批次、接班人员、移交说明 |
| 关键词库 | `keyword` | 关键词库 | 关键词、关联字段、触发权重 |
| 模式规则 | `pattern` | 模式规则 | 规则名称、正则模式、目标字段 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。
