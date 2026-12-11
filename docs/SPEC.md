# 数据和读板协议

## 复检和训练

数据包是包含 `generation`、`features`、`shards` 的 JSON 对象。每片有 `key` 和 `rows`。记录有 `event`、`generation`、`state`、`label`、`weight`、`tags`。`train` 是全量实检记录，`tags` 只列当时实检为有的迹象。`witness` 行保留可核对的复核记录。补位行 `pad` 的标签是 `null`、权重是零、迹象为空。训练只取指定代次的 `train`。同一个事件重发只有在规范值相同时有效，异值冲突需退回供给方。一个包内允许部分复检站没有任一类有效行。

`fit` 的模型数据包含 `generation`、规范排序的 `features`、`class_mass` 和 `conditional`。两个类别名为 `hold`、`release`。类质量是相应训练事件的整单权重之和。条件比率用约分字符串传输。单台复检统计可通过 `station-statistics` 取得。`intake` 供签收人核对事件级指纹和重发数量。

## 班次读板

老式 `paper` 载体只有 `seam` 检查位。新式 `qr` 载体能承载所装卡的完整迹象检查。`reader-plan` 给出班次模式、检查位和签封指纹。一次扫描传 `shift`、`cart`、`mode`、`observed`、`present`。属于观察范围又没出现在 `present` 的迹象表示已查无。扫描数据超过读板观察范围或匹配模式下缺了声明检查位时将拒收。读板遇到另一载体转 `review-cart`，原票仍在货架上可交人工。

`seal` 用于旧值班流程。`seal-reviewed` 还读取 `witnesses`，每行含 `cart`、`observed`、`present`、`expected` 及可选 `weight`，用完整独立复检单验卡。班次一经签封便固定，换班用新 `shift`。

## 去向和错误

已接收件的回执带 `cart`、`shift`、`card_fingerprint`、`action` 和 `belt`。成功计算比率时还会给出 `odds` 和各检查项的比率 `factors`。`release` 到 `restock-belt`，`hold` 到 `quarantine-lane`，`review` 到 `review-cart`。相同票可重试并读回首次回执，冲突的车号重发要交值班员核对。`floor-report` 给出该班回执计数，`receipts` 分页显示去向，`read` 读取指定车号。

CLI 业务参数以 UTF-8 JSON 对象从文件或 stdin 传入。HTTP 对应数据路由用 `POST /api/<动作>`，请求头声明 `application/json`。`/routes` 提供操作列表。传输错误使用 400、411、413 或 415，未知资源与冲突分别为 404 和 409。无效业务输入为 422。
