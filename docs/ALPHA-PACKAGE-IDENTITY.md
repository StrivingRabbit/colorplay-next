# Alpha 实验线独立包名约定

## 目的

Alpha 与正式版共用 `com.emxxme.colorplaynext` 时无法在同一台手机共存，实车验收需要来回卸载/切换。自 `0.3.10-alpha.1` 起，Alpha 候选构建使用独立安装身份：

| 渠道 | applicationId | 说明 |
|---|---|---|
| 正式版（main） | `com.emxxme.colorplaynext` | 固定身份不变，覆盖安装已发布正式版 |
| Alpha 实验线 | `com.emxxme.colorplaynext.alpha` | 与正式版共存，独立 UID / 数据 / Shizuku 授权 / 通知设置 |

## 实现方式

- `app/build.gradle.kts` 读取 `-Phypercar.alphaPackage=true` 时才把 `applicationId` 切为 `com.emxxme.colorplaynext.alpha`；未传该参数仍是正式包名。
- `namespace` 与 JNI 保持 `io.github.hypercar`；源码中所有包名/组件/调用者身份判断均走 `BuildConfig.APPLICATION_ID`、`context.packageName` 或 `${applicationId}.shizuku` 清单占位符，无硬编码正式包名。
- `.github/workflows/alpha-upstream.yml`：构建时固定传 `-Phypercar.alphaPackage=true`，发布前用 `aapt2 dump badging` 校验包名/版本/安装编号，并在 Release 说明中写明包名。
- `tools/publish-alpha-candidate.py`、`tools/test_alpha_signing.py`、`tools/test_alpha_candidate.py` 同步校验 Alpha 独立包名；正式通道 `official-upstream-release.yml` 继续只接受 `com.emxxme.colorplaynext`。

## 使用与风险

1. 首次安装 Alpha 需单独授予 Shizuku、通知使用权、后台省电豁免、无障碍/系统悬浮窗等权限；它与正式版是两株独立的应用记录，不共享配对数据与设置。
2. 两版同时运行会竞争同一车机蓝牙/iAP2/Wi-Fi 连接，**同一时刻只应让其中一个处于连接状态**；共存的价值是保留稳定版作为回退，而不是双开同时投屏。
3. 与 main 的后续合并点：`app/build.gradle.kts`、`.github/workflows/alpha-upstream.yml`、`tools/publish-alpha-candidate.py`、三个 `tools/test_*.py`。这是 Alpha 专属差异，合并时需人工保留，不得整文件选边覆盖。
4. 版本编号：自 `0.3.10-alpha.2/310` 起，Alpha 与正式版统一采用 `versionCode = major×10000 + minor×100 + patch` 归一公式（显示版本与安装编号同步，不再使用旧 alpha 减值公式）；`tools/prepare-alpha-candidate.py` 同步校验。正式版后续发版需高于已发布 Alpha 编号。
5. 回滚方式：Alpha 分支去掉 `-Phypercar.alphaPackage=true` 即可恢复原包名；已安装的 `.alpha` 版本需手动卸载。
