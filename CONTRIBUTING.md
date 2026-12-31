# Contributing · 参与开发

[English](#english) · [中文](#中文)

## English

When you report a problem, include the version (`python3 -IB skills/fonsuma/scripts/run.py --version`), your system, what you asked or ran, and what you saw. Leave out keys, order numbers and private links. Report security issues as described in [Security](SECURITY.md).

When you send a change:

1. **Edit `skills/fonsuma/`.** It holds the only copy of the program. The command and the Skill are both installed from it.
2. **Leave `spec.json`, `references/lookups.md` and the marked part of `references/results.md` alone.** They are written from the list on the website, so a change there would be lost. Tell us what is wrong instead.
3. **Run every test.** `python3 tests/run.py` stays offline and needs no key or other packages. The oldest supported version is Python 3.9.
4. **Change one thing per pull request.** Explain how to reproduce the problem and how you checked the fix.

## 中文

反馈问题时，请注明版本（`python3 -IB skills/fonsuma/scripts/run.py --version`）、系统、所发送的内容或运行的命令，以及看到的结果。请勿附上密钥、订单编号或私人链接。安全问题请按[安全说明](SECURITY.md)报告。

提交修改时：

1. **仅修改 `skills/fonsuma/`。** 程序只有这一份，命令与 Skill 均由此安装。
2. **请勿修改 `spec.json`、`references/lookups.md` 以及 `references/results.md` 中标记的部分。** 这些内容由网站的清单生成，修改会被覆盖。如有错误，请告知我们。
3. **运行全部测试。** `python3 tests/run.py` 无需联网、密钥或其他软件包。最低支持 Python 3.9。
4. **每个 PR 仅修改一件事**，并说明如何重现问题、如何验证修改。
