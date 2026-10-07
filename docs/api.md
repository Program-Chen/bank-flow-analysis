# API 示例

## 健康检查

`GET /api/health`

响应：

```json
{
  "status": "ok",
  "service": "bank-flow-analysis",
  "offline": true
}
```

## 创建项目

`POST /api/projects`

请求：

```json
{
  "project_name": "江城建筑资金核查",
  "project_code": "JC-2026-001",
  "description": "工程款往来核查",
  "investigation_start_date": "2024-01-01",
  "investigation_end_date": "2024-12-31"
}
```

响应：

```json
{
  "id": "uuid",
  "project_name": "江城建筑资金核查",
  "project_code": "JC-2026-001",
  "status": "active"
}
```

## 导入文件

`POST /api/projects/{project_id}/files`

表单字段：

- `file`: 原始文件

响应：

```json
{
  "id": "uuid",
  "project_id": "uuid",
  "original_filename": "流水.xlsx",
  "file_type": "xlsx",
  "file_sha256": "hash",
  "import_status": "registered",
  "duplicate": false
}
```

## 通用统计分析

- `GET /api/projects/{project_id}/analysis/statistics/catalog`：字段完整率。
- `GET /api/projects/{project_id}/analysis/statistics/fields`：任意标准字段分类统计。
- `GET /api/projects/{project_id}/analysis/statistics/time`：日、月、年、星期和工作日统计。
- `GET /api/projects/{project_id}/analysis/statistics/drilldown`：统计结果下钻流水。
- `GET /api/projects/{project_id}/analysis/statistics/export`：按当前范围导出 Excel。

统计接口统一支持：

```json
{
  "scope_type": "project | person | account",
  "scope_id": "人员ID或账号",
  "start_date": "2024-01-01",
  "end_date": "2024-12-31",
  "direction": "income | expense"
}
```

## 分析工作区

- `GET/POST /api/projects/{project_id}/analysis/workspace/filters`：读取或保存常用筛选。
- `DELETE /api/projects/{project_id}/analysis/workspace/filters/{filter_id}`：删除筛选方案。
- `GET/POST /api/projects/{project_id}/analysis/workspace/snapshots`：读取或保存分析快照。
