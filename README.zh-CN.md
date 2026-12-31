# Fonsuma Skill 与命令行工具

[English](README.md) · [文档](https://fonsuma.com/zh/docs/skill/?utm_source=github&utm_medium=readme) · [价格](https://fonsuma.com/zh/pricing/?utm_source=github&utm_medium=readme)

查询淘宝和天猫、京东、抖音、小红书、拼多多、闲鱼与 1688 的商品、价格、评价、店铺和工厂。可为 Claude Code、Codex 等 AI 助手添加 Skill，也可在终端或脚本中使用 `fonsuma` 命令，两者为同一程序。

会使用积分的命令均先显示最高费用，经你同意后才执行。

使用前需准备：macOS 或 Linux、Python 3.9 或更高版本，以及 [Fonsuma 账号](https://fonsuma.com/zh/?utm_source=github&utm_medium=readme)。

## 安装 Skill

```sh
npx skills add fonsuma/fonsuma-skill
```

仅在当前文件夹使用请选择 **Project**，所有项目均使用请选择 **Global**，再选择你的助手。安装后请新建对话。该命令需要 Node.js，Skill 本身不需要。

### 没有 npx 时

将以下内容发送给可在你的电脑上运行命令的助手。

> 请从 https://github.com/fonsuma/fonsuma-skill 安装 Skill：将完整的 skills/fonsuma 文件夹复制到你的 Skill 文件夹，并保留文件夹名。如已存在同名文件夹，请停下并告诉我。安装后运行其中的 scripts/run.py --version，并告诉我版本号。

也可在本仓库的文件夹中安装。以 Claude Code 的 Skill 文件夹为例：

```sh
python3 install.py --skill ~/.claude/skills
```

## 安装命令行工具

```sh
git clone https://github.com/fonsuma/fonsuma-skill
cd fonsuma-skill
python3 install.py
fonsuma --version
```

命令将安装至 `~/.local/bin/fonsuma`。如最后一行提示找不到命令，请将 `~/.local/bin` 加入 `PATH`。如需安装至其他位置，请使用 `--prefix DIR`。安装程序不下载任何内容。

更新时，在该文件夹中运行 `git pull`，再运行同一条安装命令即可。

## 设置密钥

在[控制台](https://fonsuma.com/zh/console/keys)创建密钥，然后运行以下命令，粘贴密钥并按回车。密钥仅保留在当前终端，不会出现在命令历史中。

```sh
read -rs FONSUMA_API_KEY && export FONSUMA_API_KEY
```

程序仅从该环境变量读取密钥。使用 AI 助手时，请在已设置密钥的终端中启动助手。

## 使用助手查询

新建对话，说明需求。助手会先报价，经你同意后再查询。

> 请使用 Fonsuma Skill。在淘宝和拼多多搜索“Tarnfell”需要多少积分？只报价，先不要查询。

## 在终端中查询

填写需要的商品。命令会显示适合该需求的平台与最高费用，输入 `y` 后才开始查询。

```sh
fonsuma shop "Tarnfell 保温杯" --lang zh
```

- 添加 `--quote-only` 仅显示报价，不收费。
- 添加 `--marketplaces jd,taobao` 仅搜索指定的平台。
- `--mode quick` 搜索最合适的 2 至 3 个平台，`--mode deep` 另外对比最多 2 件商品的详情与评价。

如需查询链接、店铺或商品评价，请先查看费用，再执行查询。查看费用免费，且无需密钥。

```sh
fonsuma quote reviews "https://item.jd.com/100012043978.html" --lang zh
fonsuma run reviews "https://item.jd.com/100012043978.html" --lang zh
```

结果附有查询编号。可凭编号再次查看结果，或导出为表格，均不收费。

```sh
fonsuma get lk_5b1e9c07d2f84a6e --lang zh
fonsuma export lk_5b1e9c07d2f84a6e --output results.csv
```

如需一次查询多项，请在文本文件中每行填写一个链接：

```sh
fonsuma batch links.txt --action product --lang zh
```

在脚本中无法输入 `y`，须注明同意使用的积分上限。添加 `--json` 可输出供程序读取的结果。

```sh
fonsuma shop "Tarnfell 保温杯" --marketplaces jd --json --yes --max-credits 20
```

运行 `fonsuma --help --lang zh` 可查看全部命令。更多说明（英文）：[查询类型与字段](skills/fonsuma/references/lookups.md)、[列表、订单与退出码](skills/fonsuma/references/orders.md)、[结果的含义](skills/fonsuma/references/results.md)。

## 连接中断后继续

再次运行同一命令，或运行：

```sh
fonsuma resume --lang zh
```

两种方式都会继续原订单，不会重复扣费。`shop` 请求可在报价后 30 分钟内继续。此后不会再购买，运行 `resume` 可查看已获取的结果，或确认该请求从未执行。

如 Fonsuma 尚未确认订单，且你不再需要该订单，可将其关闭。关闭后，即使订单之后送达，也不会扣费。如订单在此期间已受理，命令会予以说明。`shop` 请求无法关闭，到期后自动失效。

```sh
fonsuma find --lang zh
fonsuma cancel fz-3f9c2a --lang zh
```

`find` 列出本机的订单。填写订单编号的前几位即可。

## 卸载

```sh
python3 install.py --uninstall
python3 install.py --uninstall --skill ~/.claude/skills
```

请使用与安装时相同的 `--prefix` 或 `--skill`。订单记录保留在 `~/.local/state/fonsuma`。删除该文件夹前，请运行 `fonsuma find`，确认没有未确认的订单。

## 更多

| 如需了解 | 请查看 |
| --- | --- |
| 密钥、数据与费用如何得到保护 | [安全说明](SECURITY.md) |
| 各版本的变化 | [更新记录](CHANGELOG.md) |
| 如何反馈问题或提交修改 | [参与开发](CONTRIBUTING.md) |
| 无法运行命令的助手，如网页版助手 | [通过 MCP 接入](https://fonsuma.com/zh/docs/assistants/?utm_source=github&utm_medium=readme) |

联系我们：support@fonsuma.com

[MIT 许可证](LICENSE)
