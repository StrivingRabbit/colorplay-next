package io.github.hypercar

// 已导入 HyperCar 底座的单一来源；仅在合并、测试确认新底座后更新，不随 APK 升号。
object UpstreamBase {
    const val VERSION = "0.1.0.691"
    const val CODE = 10787
    const val COMMIT = "02b52ad3739263a907fd4f1e707859cfb6c828ac"
    const val REPO = "https://github.com/fw867/hypercar"

    // Source merged from upstream 691 with local fork customizations preserved; in-car acceptance is tracked separately.
    const val VALIDATION = "Alpha：上游691整体合并待完整构建验证，未实车验收"
}
