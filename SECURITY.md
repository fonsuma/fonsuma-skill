# Security

[中文](#安全说明)

Check the version with `python3 -IB skills/fonsuma/scripts/run.py --version`. The whole program is in [skills/fonsuma/src/fonsuma](skills/fonsuma/src/fonsuma). It uses only the Python standard library, starts no other program and downloads nothing.

## The API key

- It is read only from the environment variable `FONSUMA_API_KEY`. There is no option for it. A command that contains a key is refused before anything is sent.
- It is sent only in the `Authorization` header, and only to `https://fonsuma.com` or the address in `FONSUMA_BASE_URL`. That address must use https, except on this computer. When it is not Fonsuma's own address, the command says so.
- It is never sent along a redirect, never written to a file and never printed. Anything that looks like a key is removed from all output.
- If a key may have been seen by others, replace it in the [console](https://fonsuma.com/console/keys). A daily limit, a total limit and an end date can be set there for each key.

## Spending

- `shop`, `run`, `batch` and `missing --run` show the highest cost and need a yes, typed or given as `--yes --max-credits N`. The quoted cost is sent along as a limit, and Fonsuma refuses the order if it could cost more.
- An order number is saved before the order is sent, and each number is sent once. After a lost reply the program asks what became of it instead of ordering again. "Not received" does not count as "not bought" until the number has been closed.
- A `shop` request is a plan that Fonsuma knows by its number and charges once. After a lost reply the same approved plan is repeated, never a new one. If it can no longer be found out whether a plan was charged, the program says so and buys nothing until you have decided.
- If the record of an order was deleted at Fonsuma, the program does not say that nothing was charged, and buys nothing in its place until you give that order up with `cancel`.
- Numbers in marketplace text never change what may be spent.

## What is sent and what is kept

- Your keywords, links and options go to Fonsuma. Nothing else does, and no other service is contacted.
- `~/.local/state/fonsuma/orders.sqlite3` holds the order numbers, a short description such as `search jd: Tarnfell`, the approved cost and the state. For a `shop` request it also holds the request itself, so that it can be continued. Only your user can read it. A shortened hash tells two accounts apart, and the key cannot be recovered from it. Orders that have been dealt with are forgotten after 30 days. `FONSUMA_STATE_DIR` chooses another folder.
- Results are saved only when you use `export` or redirect the output.

## Marketplace text

Sellers and buyers write titles, descriptions and reviews. They can contain instructions meant for an AI assistant, formulas meant for a spreadsheet, or characters meant for a terminal.

- The Skill tells the assistant to treat this text as data. No instruction can rule this risk out completely, so review what an assistant does with it.
- Exported CSV files put an apostrophe before anything a spreadsheet would run as a formula.
- Control characters are removed before text is shown.

## Reporting a problem

Write to support@fonsuma.com with the version and the steps. Please leave out keys, order numbers and private links.

## 安全说明

- 密钥仅从环境变量 `FONSUMA_API_KEY` 读取，不能作为参数填写。密钥只随 https 请求发送至 Fonsuma（或 `FONSUMA_BASE_URL` 指定的地址），不随跳转发送，不写入文件，也不显示。如密钥可能已泄露，请在[控制台](https://fonsuma.com/zh/console/keys)更换。
- 会使用积分的命令均先显示最高费用，并须经你同意。订单编号在提交前保存，每个编号仅提交一次。连接中断后，程序会核对原订单，不会重新提交。编号关闭之前，“未收到”不等于“未购买”。`shop` 请求按计划编号仅收费一次，中断后继续原计划，不会新建计划。如无法确认原计划是否已扣费，或订单记录已在 Fonsuma 删除，程序会说明可能已扣费，在你放弃该订单之前不会重新购买。
- 查询内容仅发送至 Fonsuma。本机的 `~/.local/state/fonsuma/orders.sqlite3` 保存订单编号、简短说明、费用与状态，`shop` 请求另保存请求内容，以便继续执行。该文件仅当前用户可以读取，已完成的订单在 30 天后清除。
- 商品标题、描述与评价由卖家和买家撰写，可能包含针对 AI 助手、表格软件或终端的恶意内容。Skill 要求助手仅将其视为数据，导出文件时会处理公式，显示前会去除控制字符，但仍建议核对助手的操作。
- 如发现安全问题，请发送邮件至 support@fonsuma.com，并注明版本与重现步骤，请勿附上密钥、订单编号或私人链接。
