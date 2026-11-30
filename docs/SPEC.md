# 拍卖撤单索引发布台 · 业务规格

拍卖行索引值班员提交撤拍和改版的拍品目录流。处理迟到撤拍、披露级别和双版本索引差异，校验覆盖损失和回退可用性后签发切换指令。

最终输出为可回滚的目录索引代际切换指令。决策状态以 `result.decision` 为准，`stages` 按计算顺序保留输入与结果摘要。

## 决策阶段

### `auction_ingress`

拍品事件在接收与生效均达水位时入代。对拍品、版本及公告内容稳定排序。

输入字段 `catalog_events`（rows）、`frozen_at`（int）。

可复算核对项 `visible_lot_events.1.state`、`deferred_lots`。

### `lot_tombstones`

最高版是唯一活跃版本，等版公告出现冲突必须隔离拍品。

输入字段 `visible_lot_events`（rows）。

可复算核对项 `tombstones`、`saleable_lots.0.lot`。

### `compliance_fields`

披露裁剪发生在索引前，标准词及同义词共同写入单拍品去重倒排。

输入字段 `saleable_lots`（rows）、`disclosure`（words）、`synonyms`（obj）。

可复算核对项 `lot_postings.长颈瓶`、`private_lot_count`。

### `generation_check`

覆核受保护拍品，剔除已撤拍后计算非预期漏检比例并显示新增拍品。

输入字段 `lot_postings`（obj）、`public_lots`（words）、`live_ids`（words）、`tombstones`（words）、`max_loss`（num）、`protected_lots`（words）。

可复算核对项 `index_diff.added`、`index_diff.loss`。

### `alias_switch`

汇总差异与回退标识，发布候选代际的文本指纹与停发原因。

输入字段 `lot_postings`（obj）、`index_diff`（obj）、`rollback_generation`（str）、`disputed_lots`（words）、`deferred_lots`（words）、`tombstones`（words）。

可复算核对项 `decision`、`events.0.lot`、`rollback`。

## 单据与核对

`rows` 是由对象组成的数组，`obj` 是键值对象，`words` 是字符串数组，`ints` 是整数数组。数值须有限。快照中的后续字段由前序模块派生。

单据时点使用业务输入约定的分钟或日序，具体单位见阶段规则。运行指纹以按键排序的 UTF-8 JSON 计算 SHA-256。相同单据与策略重跑生成同一指纹。

下游动作由 `result.handoff` 记录。业务状态与请求错误分别处理。字段缺失或无效返回 422。有效单据依据模块输出给出签发、冻结、转派或保留证据的结论。

## 在线执行与回退

签发的切换单（`result.handoff.change_set`）由在线别名承接，在线状态见 `sample_data/switchboard_state.json`。

执行前校验：单据已完成全部阶段、决定为签发、别名一致、回退代际在线可用、候选倒排与签发指纹一致。任一不满足则拒绝执行并保持当前索引。执行通过后候选代际上线，单据记录的撤拍拍品同步为在线屏蔽标记。

晚到的撤拍事件生效时，仅该拍品从在线检索屏蔽，其余可售拍品照常可查；屏蔽标记跨代际保留。

受保护拍品的公告更正后，按其当前可售状态复核：不再可售的按撤拍屏蔽；仍可售而候选代际漏检其应覆盖词项时，原切换单失效并自动回退到旧代际。回退后恢复旧版检索，已撤拍品不得重新出现。

执行与回退的入口为 `/api/switchboard/*`：单据结构无效返回 422，与在线状态冲突（未签发、重复执行、无生效中切换单等）返回 409。
