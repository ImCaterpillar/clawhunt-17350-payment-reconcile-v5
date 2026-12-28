# 清分文件缺了一卷，哪些商户还能结算

旧程序把甲组首卷的期末 1300 分写进了报表。银行补发的第二卷里还有一笔扣款 200 分。请改造随题提供的 `environment/starter` 工程，保留旧账，重新核出可结算的金额。缺卷期间先让无关的乙组结算。甲组收齐、验平后只签发一张 1100 分的组级凭证，并留下相对旧账的 −200 分调整。

使用 Python 3.12 标准库和 SQLite，修改 `environment/starter/main.py` 和同目录的程序文件。保留入口与参数。公开样本见 `reference/case.json`，空库表结构见 `environment/starter/schema.sql`。在工作区根目录可这样试跑。

```sh
python3 environment/starter/main.py --input reference/case.json --db batch.sqlite --output result.json
```

每次从 UTF-8 JSON 读入一批完整快照，写入结果文件和指定的数据库。即使部分组被隔离，也应完成其他组并返回 0。所有金额均为整数分。数据为合成样本，只在本地处理。不得改动输入、旧报表、原始卷及既有凭证，不得接入真实支付系统。

## 先分清旧账和本轮可用卷

`reported_ledger` 是上次已经报出的各组金额，原样记入 `before.released`。它可能包含过去误放的金额，即使原卷缺失也不得重算。前后两批的 `available_volume_ids` 分别取输入 `before_volume_ids` 和 `after_volume_ids` 的去重升序列表。登记为可用的卷还必须在 `volumes` 中有实体。收件数组的物理顺序不影响结果。只按 `groups` 各组清单指定的 `volume_ids` 及 `manifest_version` 重算本轮。卷号全批唯一，同号可有不同版本。样本中的 `seed` 仅供试验登记。

## 逐组检查

按下列顺序给每个异常组报首个原因。每条异常用 `{"group_id":"G-A","status":"blocked","reason":"missing_volume","details":["A2"]}` 这种格式。下文的 V 是实际卷号。除专门说明外，details 为只含首个出错卷号的数组。

1. 清单为空或卷号重复时记 `manifest_order`，details 为原卷号数组。卷未登记可用或没有实体时记 `missing_volume`，details 按清单顺序列出全部缺卷。
2. 按清单顺序逐卷选版。该号有实体但没有指定版本时记 `manifest_version`。忽略其他版本。同号同版的完全相同对象只计一次，任何字段不同均记 `conflicting_duplicate`。卷上 group_id 与清单不符记 `wrong_group`。
3. 沿清单读出每卷 seq，必须是从 1 开始连续递增的整数。重复、跳号、对调及逆序均记 `sequence_gap`，details 为实际序号数组，缺字段填 null。不得排序后再验。
4. 依清单顺序逐卷先解码、再验控制表。record_width 必须为整数 32。raw_hex 用十六进制编码，解出非空字节串，长度必须为 32 的倍数。每行按零起始、右端不含的字节区间解析。任一项不符均记 `decode_error`。
   - [0,8) 为 UTF-8 商户名，去掉右侧 ASCII 空格后应等于本组 merchant_id。
   - [8,9) 为 C（贷，增加余额）或 D（借，减少余额）。[9,17) 为 8 位 ASCII 数字金额，[17,21) 为 4 位 ASCII 数字行号，行号大于零。[21,32) 全为空格。
   - control 中依次比较 count、credit_cents、debit_cents 与实际笔数、贷方合计、借方合计，缺值、类型错误或金额不符分别记 `V:control_count`、`V:control_credit_cents`、`V:control_debit_cents`。例如 A1 贷方错写 401 时，reason 为 `A1:control_credit_cents`。opening_cents 和 closing_cents 必须为整数，且期初加贷减借等于期末，否则记 `V:closing_balance`。布尔值不算整数。
5. 前卷期末不等于后卷期初时记 `cross_volume_balance`，details 依次为前后卷号。再按顺序核对全组 expected_count、expected_credit_cents、expected_debit_cents，必须为与明细合计一致的整数。错误记 `group_count`、`group_credit`、`group_debit`，details 为仅含对应实际合计的整数数组。
6. 若清单声明 depends_on，所列组拥有本组也需要的共享卷。依赖关系无环，只传播阻断，不重复加总。自身各项均正确但任一直接依赖组最终阻断时，记 `dependency`，details 为所有被阻断的直接依赖组号去重升序列表。未声明的组独立处理。

## 输出文件

只输出下列字段，JSON 对象的键顺序不限。字符串、整数、布尔值和数组按所述类型写入。清单和输入为良构 JSON，组号唯一。通过的组用末卷期末金额，受阻组不得发款或生成调整。

- `schema_version` 固定为 `batch-reconcile/v1`。
- `before` 含 released 和 available_volume_ids，`after` 含 released、available_volume_ids 和 blocked_groups。released 是组号到整数分值的对象。blocked_groups 按输入组顺序列出异常，顶层 `unresolved` 与它相同。
- `reported_ledger` 保留原对象，`reports_preserved` 为 true。顶层 `reported_ledger_sha256` 为原对象规范 JSON 的 UTF-8 字节 SHA-256 小写十六进制。规范 JSON 用 `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))`，末尾无换行。
- `adjustments` 按组号升序列出通过且金额有变化的组，旧账缺该组时按 0 比较。每项形如 `{"group_id":"G-A","old_release_cents":1300,"new_release_cents":1100,"delta_cents":-200,"reason":"complete_group_reconciliation"}`。差额等于新值减旧值。没有记录的列表写 []。

## 落库、补卷和重复收件

首次调用自行建表，五张表的列名见公开 SQL。可自行组织实现，须能按这些列查询到全部记录。每个数据库对应一个清算批次，后续传入同批次补卷或换版后的全量快照。每次事务提交后，数据库应满足以下条件。

- group_settlement 保存最新快照。version 为 before 时，旧账每组一行，status 为 released。version 为 after 时，本轮每组一行。通过组用 released 和期末金额，受阻组用 blocked 和 0。
- adjustment 只存本轮最新调整，四列取 adjustments 对应字段。不得残留上一轮的临时状态。
- original_report 保存历次 reported_ledger，original_volume 保存历次 volumes 的每个完整对象，包括坏卷和旧版。payload 用上述规范 JSON，按各自内容摘要去重。历史记录只增不改。
- payout 按组号和清单版本保存已签发凭证，每个通过的组每版仅一条，金额为末卷期末。保留旧版凭证。相同批次内银行修正已放行金额必须升版。同一快照反复提交、补发相同卷，均不得增加出款。补卷后应保留先行放行组的原凭证。

验收会换金额、商户、卷序和版本，重开 SQLite 核查快照和历史，并在同一数据库上连续跑缺卷、补齐和重复收件。
