# Fonsuma for AI assistants and the command line

[简体中文](README.zh-CN.md) · [Documentation](https://fonsuma.com/docs/skill/?utm_source=github&utm_medium=readme) · [Prices](https://fonsuma.com/pricing/?utm_source=github&utm_medium=readme)

Look up products, prices, reviews, shops and factories on Taobao and Tmall, JD, Douyin, Xiaohongshu, Pinduoduo, Xianyu and 1688. Add the Skill to Claude Code, Codex or another AI assistant, or use the `fonsuma` command in a terminal or a script. Both are the same program.

Every command that costs credits shows its highest cost first and runs only after you agree.

You need macOS or Linux, Python 3.9 or later, and a [Fonsuma account](https://fonsuma.com/?utm_source=github&utm_medium=readme).

## Install the Skill

```sh
npx skills add fonsuma/fonsuma-skill
```

Choose **Project** for this folder or **Global** for all projects, and select your assistant. Start a new chat afterwards. The command needs Node.js, the Skill itself does not.

### Install without npx

Send this to an assistant that can run commands on your computer.

> Install the Skill from https://github.com/fonsuma/fonsuma-skill. Copy the whole skills/fonsuma folder into your Skills folder and keep its name. If it already exists, stop and tell me. Then run its scripts/run.py with --version and show me the version.

Or install it from a copy of this repository. This is the Skills folder of Claude Code:

```sh
python3 install.py --skill ~/.claude/skills
```

## Install the command

```sh
git clone https://github.com/fonsuma/fonsuma-skill
cd fonsuma-skill
python3 install.py
fonsuma --version
```

This installs the command as `~/.local/bin/fonsuma`. If the last line is not found, add `~/.local/bin` to your `PATH`. `--prefix DIR` chooses another place. The installer downloads nothing.

To update, run `git pull` in this folder and then the same install line again.

## Set your key

Create a key in the [console](https://fonsuma.com/console/keys). Then run this line, paste the key and press Return. The key stays in this terminal and does not appear in the command history.

```sh
read -rs FONSUMA_API_KEY && export FONSUMA_API_KEY
```

The program reads the key only from this environment variable. An assistant has to be started from a terminal where it is set.

## First lookup with an assistant

Say what you want in a new chat. The assistant shows the cost and waits for your yes.

> Use the Fonsuma Skill. How many credits would it cost to search for Tarnfell on Taobao and Pinduoduo? Give me the quote and do not search yet.

## First lookup in a terminal

Say what you are looking for. The command shows which marketplaces suit the request and what it costs at most. Nothing is bought until you type `y`.

```sh
fonsuma shop "Tarnfell 保温杯"
```

- `--quote-only` stops after the quote, which is free.
- `--marketplaces jd,taobao` searches only those.
- `--mode quick` takes the two or three marketplaces that suit best. `--mode deep` also compares details and reviews of up to two products.

For a link, a shop or the reviews of a product, ask for the price first. This is free and needs no key. Then run the lookup.

```sh
fonsuma quote reviews "https://item.jd.com/100012043978.html"
fonsuma run reviews "https://item.jd.com/100012043978.html"
```

The result comes with a lookup number. With it you can read the result again or save it as a spreadsheet, both free.

```sh
fonsuma get lk_5b1e9c07d2f84a6e
fonsuma export lk_5b1e9c07d2f84a6e --output results.csv
```

Several lookups at once, one link per line in a text file:

```sh
fonsuma batch links.txt --action product
```

In a script nobody can type `y`, so state the most you agree to spend. `--json` prints one object for programs.

```sh
fonsuma shop "Tarnfell 保温杯" --marketplaces jd --json --yes --max-credits 20
```

`fonsuma --help` lists all commands. More about [lookups and fields](skills/fonsuma/references/lookups.md), [lists, orders and exit codes](skills/fonsuma/references/orders.md) and [what the results mean](skills/fonsuma/references/results.md).

## Continue after a lost connection

Run the same command again, or:

```sh
fonsuma resume
```

Both continue the original order, and neither pays twice. A `shop` request can be continued for 30 minutes after its quote. After that it buys nothing more, and `resume` shows what it has found, or that it never ran.

If Fonsuma has not confirmed an order and you do not want it any more, close it. After that it cannot be charged, even if it still arrives. If it was accepted in the meantime, the command says so instead. A `shop` request cannot be closed, but it ends by itself.

```sh
fonsuma find
fonsuma cancel fz-3f9c2a
```

`find` lists the orders on this computer. The first letters of an order number are enough.

## Uninstall

```sh
python3 install.py --uninstall
python3 install.py --uninstall --skill ~/.claude/skills
```

Use the `--prefix` or `--skill` that you installed with. The record of your orders stays in `~/.local/state/fonsuma`. Before you delete that folder, check with `fonsuma find` that no order is unconfirmed.

## More

| What you want to know | Where to look |
| --- | --- |
| How the key, your data and spending are protected | [Security](SECURITY.md) |
| What changed in each version | [Release notes](CHANGELOG.md) |
| How to report a problem or send a change | [Contributing](CONTRIBUTING.md) |
| An assistant that cannot run commands, such as one on the web | [Connect it through MCP](https://fonsuma.com/docs/assistants/?utm_source=github&utm_medium=readme) |

Questions: support@fonsuma.com

[MIT License](LICENSE)
