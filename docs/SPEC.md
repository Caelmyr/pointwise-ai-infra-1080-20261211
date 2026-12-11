# 数据和读板协议

## 复检和训练

数据包是包含 `generation`、`features`、`shards` 的 JSON 对象。每片有 `key` 和 `rows`。记录有 `event`、`generation`、`state`、`label`、`weight`、`tags`。`train` 是全量实检记录，`tags` 只列当时实检为有的迹象；训练记录来自完整复检，未列出的迹象在该记录中视为已查无。`witness` 行保留可核对的复核记录。补位行 `pad` 的标签是 `null`、权重是零、迹象为空。训练只取指定代次的 `train`，且先按事件身份去重：同一事件的整单权重只统计一次，合法重发（规范值完全相同）不重复计数，同 ID 异值冲突需退回供给方；`witness` 与 `pad` 始终与训练隔离。一个包内允许部分复检站没有任一类有效行。

`fit` 先在到件层把全部复检站规范去重，再对整批事件做一次加一平滑，因此整包、拆片、换片顺序或合法重复传送都不会改变任何精确值。模型数据包含 `generation`、规范排序的 `features`、`class_mass` 和 `conditional`。两个类别名为 `hold`、`release`。类质量是相应训练事件的整单权重之和。每个类别的条件命中率为该类迹象命中权重加一除以该类总权重加二，条件比率用约分字符串传输。单台复检统计可通过 `station-statistics` 取得。`intake` 供签收人核对事件级指纹和重发数量。

## 班次读板

老式 `paper` 载体只有 `seam` 检查位。新式 `qr` 载体能承载所装卡的完整迹象检查。`reader-plan` 给出班次模式、检查位和签封指纹。一次扫描传 `shift`、`cart`、`mode`、`observed`、`present`。`observed` 描述确实检查了哪些迹象，`present` 描述其中查出的迹象；属于观察范围又没出现在 `present` 的迹象表示已查无。扫描数据超过读板观察范围或匹配模式下缺了声明检查位时将拒收。读板遇到另一载体转 `review-cart`（`reason` 为 `carrier-unavailable`），原票仍在货架上可交人工。

离线初始赔率是加一后的两类质量之比 `(hold+1)/(release+1)`。计算分流时，已查有的迹象乘命中似然之比 `P(迹象|hold)/P(迹象|release)`，已查无的迹象乘未命中似然之比 `(1-P(迹象|hold))/(1-P(迹象|release))`，未检查的项目不乘任何因子，系统不会替没有检查的票补造读数。赔率恰好等于 2 进 `quarantine-lane`，恰好等于 2/3 进 `restock-belt`，两者之间进 `review-cart`。判定与回执共用同一份精确结果（同一精确赔率和因子），重复扫码读回首次回执，同一票不能被派第二次；车号冲突的重发返回 409 交值班员核对。每条回执带 `mode`（票据载体）和 `reader_mode`（实际读板载体），现场可直接看出自动分流与转人工的原因。

`seal` 用于旧值班流程。`seal-reviewed` 还读取 `witnesses`，每行含 `cart`、`observed`、`present`、`expected` 及可选 `weight`，用完整独立复检单验卡。班次一经签封便固定，换班用新 `shift`。

## 开班封卡

`open-shift` 是开班的正常入口，接收 `shift`（本班编号）、`model`（训练批拟合结果）、`quality`（独立全项质检单）和 `pending`（开班实际待处理票据，每行含 `cart`、`mode`、`observed`、`present`）。调用方无需选择载体：程序对 `paper` 和 `qr` 两套候选卡分别模拟全部待处理票，保留自动动作最多的一套；数量打平时选 `qr`，优先保住全项证据的隔离路径。选择依据（两套卡各自的自动/人工车号、保住的现场动作和转人工清单）、采用的读板和本班质检结论随班次落盘，重启后可用 `shift-opening` 按班号查询；只读预演动作为 `plan-opening`，不占用班次。

质检单必须能独立重放：每行观察完整且预期去向与模型判定全部吻合，至少含一张已确认 `hold` 和一张已确认 `release`，两张质检车号都不能出现在本班待处理名单中。任一条件不满足时整个开班被拒绝（422），不写入任何封卡或开班记录，即质检失败不占用班次。`open-shift` 签封的班次与旧流程签封的班次一样可直接走 `scan`、`read`、`receipts` 和 `floor-report`；旧 `seal`、`seal-reviewed` 值班入口保留供维护。

## 去向和错误

已接收件的回执带 `cart`、`shift`、`card_fingerprint`、`action` 和 `belt`。成功计算比率时还会给出 `odds` 和各检查项的比率 `factors`。`release` 到 `restock-belt`，`hold` 到 `quarantine-lane`，`review` 到 `review-cart`。相同票可重试并读回首次回执，冲突的车号重发要交值班员核对。`floor-report` 给出该班回执计数，`receipts` 分页显示去向，`read` 读取指定车号。

CLI 业务参数以 UTF-8 JSON 对象从文件或 stdin 传入。HTTP 对应数据路由用 `POST /api/<动作>`，请求头声明 `application/json`。`/routes` 提供操作列表。传输错误使用 400、411、413 或 415，未知资源与冲突分别为 404 和 409。无效业务输入为 422。
