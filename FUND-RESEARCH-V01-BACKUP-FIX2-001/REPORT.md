# FUND-RESEARCH-V01 最终备份完整性修复报告（stage3-fix2-before）

日期：2027-01-02
范围：仅修复 `backups/stage3-fix2-before` 备份完整性；未修改统一判断代码，未改变 003 补丁，未调用真实 API，未部署，未清理云端旧版，未启动 022459，费用 ¥0。

## 1. 目标文件恢复

- 文件：`backups/stage3-fix2-before/docs/stage3-fix-code-full.md`
- 修复前：137 行摘要化改写版，SHA256 `1733ff04f6ff9a172d0e80a722fbc394f2a5bec524cfe4eec41f891dc9686b8e`，与原始 MANIFEST 不一致。
- 恢复来源：正式 `docs/stage3-fix-code-full.md` 逐字原文复制。
- 恢复后：1603 行，SHA256 `0112e001f887937f300ddc9b68e0c5a191bd2bee8b4324c75e79958430280680`。
- 与原始 MANIFEST（`backups/stage3-fix2-before/MANIFEST.sha256`，自身 SHA256 `ebc1d0e02a6028c44e1325cee2c9506ab677a416ae28226615f94e5c1a2baefe`）中该文件条目逐字一致。

## 2. 整包校验发现与附带恢复（如实披露）

首次整包校验时，除目标文件哈希不符外，另有 13 个 MANIFEST 列明文件在该备份目录中缺失（prompts/ 6、references/ 3、schemas/ 3、runs/.gitkeep 1）。为使整包校验可通过，从同目录族备份中按哈希逐字找回并恢复，来源如下，每份恢复文件 SHA256 均与本备份原始 MANIFEST 条目完全一致，非伪造、非改写：

- 自 `backups/stage3-fix5-before`：prompts/audit.md、prompts/bear.md、prompts/bull.md、prompts/rebuttal.md、references/china-fund-notes.md、references/data-sources.md、references/evidence-gaps.md、schemas/decision.schema.json、schemas/evidence.schema.json、schemas/state.schema.json、runs/.gitkeep（共 11 份）。
- 自 `backups/stage3-fix4-before`：prompts/chair.md（`a766352d…f117`）、prompts/risk.md（`28150aa5…a61`）——fix5 中这两份已是后续版本、哈希不同，故取 fix4 中与 fix2 MANIFEST 一致的版本。

## 3. 完整校验结果

在 `backups/stage3-fix2-before` 执行 `sha256sum -c MANIFEST.sha256`：

- MANIFEST 共 33 项，**33/33 全部 OK**，exit=0，无 FAILED、无缺失警告。
- 完整校验输出见同目录 `verification.log`。

## 4. 003 补丁未受影响

- 正式目录 `MANIFEST-UNIFIED-003.sha256` 复验 **55/55 OK**，统一判断代码与 003 补丁未作任何修改。

## 5. 状态

备份完整性修复完成，等待最终部署授权。未部署云端，未清理旧版。
